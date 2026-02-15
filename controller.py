import tkinter as tk
from tkinter import ttk, messagebox
import logging
import sys
import subprocess
import itertools
from typing import Dict, Any, Optional, List
import requests
import pandas as pd
from threading import Thread
import socket
import time

from tradepanel_01.ui.widgets import ControlPanel, SummaryDashboard
from tradepanel_01.ui.main_window import LaunchInstanceDialog, InstanceFrame, PivotAppState, InstanceCallbacks
from tradepanel_01 import constants

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def get_free_port(start=5000, end=5100):
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No free port found.")

class ControllerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("TradePanel Controller")
        self.root.geometry("1300x750")
        self.managed_instances: Dict[str, Dict[str, Any]] = {}
        self.active_view_id: Optional[str] = None
        self.instance_counter = itertools.count(1)
        self.api_client = requests.Session()
        self.auto_refresh_job_id: Optional[str] = None
        self.health_check_job_id: Optional[str] = None
        self.summary_dashboard_frame: Optional[SummaryDashboard] = None
        s = ttk.Style()
        s.configure('Healthy.TButton', foreground='black')
        s.configure('Unhealthy.TButton', foreground='red', font=('TkDefaultFont', 9, 'bold'))
        logger.info("ControllerApp initialized.")
        self._setup_ui()

    def _setup_ui(self):
        self.control_panel = ControlPanel(self.root, self._on_launch_new_instance, self._show_summary_dashboard)
        self.control_panel.pack(side=tk.TOP, fill=tk.X, pady=(0, 2), padx=5)
        self.stage_frame = ttk.Frame(self.root, relief=tk.SUNKEN, borderwidth=1)
        self.stage_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 5))
        self.summary_dashboard_frame = SummaryDashboard(self.stage_frame, self._switch_view_to_instance)
        self.root.protocol("WM_DELETE_WINDOW", self._on_app_close)
        self._show_summary_dashboard()

    def _on_launch_new_instance(self):
        all_products = ['EUR', 'GBP', 'AUD', 'USD', 'JPY']
        all_strategies = ["None"] + sorted(list(constants.STRATEGY_FILES.keys()))
        LaunchInstanceDialog(self.root, {'simulation': True}, all_products, all_strategies, self._launch_instance)

    def _launch_instance(self, config: Dict[str, Any]):
        python_executable = sys.executable
        command = [python_executable, "-m", "tradepanel_01.main"]
        mode = config.get("mode", "GUI").lower()
        command.append(f"--mode={mode}")
        if config.get("product"): command.append(f"--product={config['product']}")
        if config.get("strategy") and config["strategy"] != "None": command.append(f"--strategy={config['strategy']}")
        if config.get("simulation", True): command.append("--simulation")
        else:
            if not messagebox.askyesno("Confirm LIVE Launch", "Launch a LIVE instance?"): return
        api_port = get_free_port(5000, 5100)
        command.append(f"--api-port={api_port}")
        try:
            process = subprocess.Popen(command)
        except Exception as e:
            messagebox.showerror("Launch Error", f"Could not launch: {e}")
            return
        # Health check for up to 10 seconds
        healthy = False
        for _ in range(20):
            try:
                r = requests.get(f"http://localhost:{api_port}/health", timeout=0.5)
                if r.status_code == 200:
                    healthy = True
                    break
            except Exception:
                time.sleep(0.5)
        if not healthy:
            process.terminate()
            messagebox.showerror("Instance Launch Failed", f"API server not started on port {api_port}. UI not added.")
            return
        instance_id = f"instance_{next(self.instance_counter)}"
        button_text = f"{config.get('product', 'N/A')} | {config.get('strategy', 'None')}"
        button = self.control_panel.add_instance_button(
            instance_id, button_text,
            lambda: self._switch_view_to_instance(instance_id),
            lambda: self._on_close_instance(instance_id)
        )
        self.managed_instances[instance_id] = {
            "id": instance_id, "process": process, "config": config,
            "api_port": api_port, "button": button, "ui_frame": None,
            "last_health_status": "unknown"
        }
        self._switch_view_to_instance(instance_id)

    def _switch_view_to_instance(self, instance_id: str):
        if instance_id not in self.managed_instances or self.active_view_id == instance_id: return
        self._clear_stage()
        self.active_view_id = instance_id
        instance_data = self.managed_instances[instance_id]

        if instance_data.get("ui_frame") is None:
            dummy_app_state = PivotAppState()
            dummy_callbacks = InstanceCallbacks(*(lambda *a, **k: None for _ in range(15)))
            frame = InstanceFrame(self.stage_frame, dummy_app_state, dummy_callbacks)
            instance_data["ui_frame"] = frame

            # Recursively find and disable all interactive widgets.
            def disable_all_children(parent):
                for child in parent.winfo_children():
                    widget_class = child.winfo_class()
                    if widget_class in ('TButton', 'TCombobox', 'TEntry', 'TCheckbutton', 'TMenubutton'):
                        try:
                            child.config(state=tk.DISABLED)
                        except tk.TclError:
                            pass
                    disable_all_children(child)
            disable_all_children(frame)
        instance_data["ui_frame"].pack(fill=tk.BOTH, expand=True)
        self._update_active_view()

    def _update_active_view(self):
        if self.active_view_id == 'dashboard': self._update_summary_dashboard(); return
        if not self.active_view_id: return
        instance_data = self.managed_instances.get(self.active_view_id)
        if not instance_data or not instance_data.get("ui_frame"): return
        api_url = f"http://localhost:{instance_data['api_port']}/data/all"
        ui_frame: InstanceFrame = instance_data["ui_frame"]
        def fetch_and_update_instance():
            try:
                response = self.api_client.get(api_url, timeout=2)
                response.raise_for_status()
                all_data = response.json()
                # If instance is still loading data, don't update the UI. Just wait for the next refresh.
                if all_data.get("status") == "initializing":
                    logger.info(f"Instance {self.active_view_id} is still initializing...")
                    return 
                stats_data = all_data.get('stats_display', {})
                for block in stats_data.get("blocks", []):
                    block["open_df"] = pd.DataFrame(block.get("open_df", []))
                    block["closed_df"] = pd.DataFrame(block.get("closed_df", []))
                self.root.after(0, ui_frame.update_stats_display, stats_data)
                self.root.after(0, ui_frame.update_product_trade_panel, all_data.get('trade_panel', {}))
            except requests.exceptions.RequestException as e:
                logger.error(f"API Error fetching data for {self.active_view_id}: {e}")
            except Exception as e:
                logger.error(f"Error processing UI data for {self.active_view_id}: {e}", exc_info=True)
        Thread(target=fetch_and_update_instance, daemon=True).start()


    def _update_summary_dashboard(self):
        def fetch_all_and_update():
            all_trades: List[Dict[str, Any]] = []
            threads: List[Thread] = []
            def fetch_trades(inst_id, inst_data):
                api_url = f"http://localhost:{inst_data['api_port']}/trades"
                try:
                    response = self.api_client.get(api_url, timeout=1)
                    if response.status_code == 200:
                        trades = response.json()
                        for trade in trades: trade['instance_id'] = inst_id
                        all_trades.extend(trades)
                except requests.exceptions.RequestException: pass
            for inst_id, inst_data in list(self.managed_instances.items()):
                t = Thread(target=fetch_trades, args=(inst_id, inst_data), daemon=True)
                threads.append(t); t.start()
            for t in threads: t.join()
            self.root.after(0, self.summary_dashboard_frame.update_data, all_trades)
        Thread(target=fetch_all_and_update, daemon=True).start()



    def _run_health_checks(self):
        def check_instance(inst_id, inst_data):
            api_url = f"http://localhost:{inst_data['api_port']}/health"
            try:
                response = self.api_client.get(api_url, timeout=0.5)
                new_status = 'healthy' if response.status_code == 200 else 'unhealthy'
            except requests.exceptions.RequestException:
                new_status = 'unhealthy'
            if new_status != inst_data.get('last_health_status'):
                inst_data['last_health_status'] = new_status
                button_style = 'Healthy.TButton' if new_status == 'healthy' else 'Unhealthy.TButton'
                self.root.after(0, inst_data['button'].config, {'style': button_style})
        for inst_id, inst_data in self.managed_instances.items():
            Thread(target=check_instance, args=(inst_id, inst_data), daemon=True).start()

    def _start_auto_refresh_loop(self):
        if self.auto_refresh_job_id: self.root.after_cancel(self.auto_refresh_job_id)
        self._update_active_view()
        self.auto_refresh_job_id = self.root.after(5000, self._start_auto_refresh_loop)

    def _start_health_check_loop(self):
        if self.health_check_job_id: self.root.after_cancel(self.health_check_job_id)
        self._run_health_checks()
        self.health_check_job_id = self.root.after(10000, self._start_health_check_loop)

    def _on_close_instance(self, instance_id: str):
        if instance_id not in self.managed_instances: return
        if not messagebox.askyesno("Confirm Shutdown", "Shut down this instance?"): return
        instance_data = self.managed_instances[instance_id]
        instance_data['process'].terminate()
        try: instance_data['process'].wait(timeout=2)
        except subprocess.TimeoutExpired: instance_data['process'].kill()
        if instance_data['ui_frame']: instance_data['ui_frame'].destroy()
        self.control_panel.remove_instance_button(instance_data['button'])
        if self.active_view_id == instance_id: self._show_summary_dashboard()
        del self.managed_instances[instance_id]

    def _show_summary_dashboard(self):
        if self.active_view_id == 'dashboard': return
        self._clear_stage()
        self.active_view_id = 'dashboard'
        self.summary_dashboard_frame.pack(fill=tk.BOTH, expand=True)
        self._update_summary_dashboard()

    def _clear_stage(self):
        if self.summary_dashboard_frame: self.summary_dashboard_frame.pack_forget()
        for instance in self.managed_instances.values():
            if instance.get('ui_frame'): instance['ui_frame'].pack_forget()
        self.active_view_id = None
    
    def _on_app_close(self):
        if self.auto_refresh_job_id: self.root.after_cancel(self.auto_refresh_job_id)
        if self.health_check_job_id: self.root.after_cancel(self.health_check_job_id)
        for instance_id in list(self.managed_instances.keys()):
            self.managed_instances[instance_id]['process'].kill()
        self.root.destroy()
        
    def run(self):
        self._start_auto_refresh_loop()
        self._start_health_check_loop()
        self.root.mainloop()

if __name__ == "__main__":
    logger.info("Starting TradePanel Controller application...")
    root = tk.Tk()
    app = ControllerApp(root)
    app.run()
    logger.info("TradePanel Controller application has been closed.")
