# FILE: tradepanel/orchestrator.py
import tkinter as tk
import logging
import logging.handlers
import os
import threading
import json  # ADDED for loading config
import sys   # ADDED to get python executable path if needed

from tradepanel import constants
from tradepanel.ui.main_window import PivotApp, PivotAppState
from tradepanel.trade_engine import TradeManager, ActionEngine
from tradepanel.api import APIClient
from tradepanel.snapshots import DataSnapshots
from tradepanel.patterns import PatternAnalyzer

# Helper function for logging setup to keep main() clean
def setup_logging(is_headless: bool = False) -> str:
    """Sets up programmatic logging for the application instance."""
    pid = os.getpid()
    log_directory = os.path.join(os.path.expanduser("~"), "eds", "algo_viewer", "logs") # More robust user-independent path
    log_filename = os.path.join(log_directory, f"tradepanel-{'headless-' if is_headless else ''}{pid}.log")

    if not os.path.exists(log_directory):
        try:
            os.makedirs(log_directory)
        except OSError:
            log_filename = f"tradepanel-{pid}.log"
            print(f"Warning: Could not create log directory. Logging to current directory: {log_filename}")

    # Configure the root logger
    app_logger = logging.getLogger()
    app_logger.setLevel(logging.INFO)
    # Remove any existing handlers to avoid duplicates on re-runs in interactive sessions
    for handler in app_logger.handlers[:]:
        app_logger.removeHandler(handler)

    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # File handler with daily rotation
    file_handler = logging.handlers.TimedRotatingFileHandler(log_filename, when="midnight", interval=1, backupCount=7)
    file_handler.setFormatter(formatter)
    app_logger.addHandler(file_handler)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    app_logger.addHandler(console_handler)

    return log_filename

def main() -> None:
    """Main entry point for the TradePanel UI application."""
    log_filename = setup_logging()
    module_logger = logging.getLogger(__name__)
    module_logger.info(f"Starting TradePanel v:{constants.VERSION} (PID: {os.getpid()}, Log: {log_filename})")

    # --- MODIFICATION: Check for config file override ---
    config_override_path = os.environ.get('TRADE_PANEL_CONFIG_OVERRIDE')
    override_config = {}
    if config_override_path and os.path.exists(config_override_path):
        module_logger.info(f"Config override found, loading from: {config_override_path}")
        try:
            with open(config_override_path, 'r') as f:
                override_config = json.load(f)
            module_logger.info("Successfully loaded config from override file.")
        except Exception as e:
            module_logger.error(f"Failed to load or parse config override file: {e}", exc_info=True)
            # Decide whether to exit or continue with defaults. We'll continue for now.
    # --- END MODIFICATION ---

    is_simulation_mode = os.getenv('TRADEPANEL_SIM_MODE', 'false').lower() in ('true', '1', 't', 'yes', 'on')
    module_logger.info(f"TRADEPANEL_SIM_MODE: {os.getenv('TRADEPANEL_SIM_MODE')}, Parsed as: {is_simulation_mode}")

    root = tk.Tk()
    app_state = PivotAppState()

    # --- MODIFICATION: Apply loaded config to the state variables ---
    if override_config:
        # This requires a new method in PivotAppState to apply these settings
        app_state.apply_config_from_dict(override_config)
        module_logger.info("Applied settings from config override file to UI state.")
    # --- END MODIFICATION ---

    if is_simulation_mode:
        app_state.simulation_mode_display_text.set(" - SIMULATION")
        module_logger.info("Running in SIMULATION mode.")
    else:
        app_state.simulation_mode_display_text.set(" - LIVE")
        module_logger.info("Running in LIVE mode.")

    api_client = APIClient(is_simulation_mode)
    
    # DataSnapshots might not need api_client at init if it's passed to methods later
    data_snapshots = DataSnapshots() 
    pattern_analyzer = PatternAnalyzer(threshold_config={})
    action_engine = ActionEngine(app_state)

    trade_manager = TradeManager(
        app_state=app_state,
        api_client=api_client,
        data_snapshots=data_snapshots,
        pattern_analyzer=pattern_analyzer,
        action_engine=action_engine,
        is_simulation_mode=is_simulation_mode,
        # ui_proxy will be set by PivotApp
    )

    app = PivotApp(root=root, state=app_state, manager=trade_manager)
    # The line `self.manager.ui_proxy = self` inside PivotApp.__init__ handles this link

    trade_manager.start_background_tasks()

    def on_closing():
        """Handles the window close event."""
        module_logger.info("Window close detected. Shutting down.")
        trade_manager.stop_background_tasks()
        root.destroy()
        logging.shutdown()
        print(f"TradePanel (PID: {os.getpid()}) application finished. Log saved to: {log_filename}")

    root.protocol("WM_DELETE_WINDOW", on_closing)

    try:
        module_logger.info("Starting Tkinter main event loop.")
        app.run() # This calls root.mainloop()
    except KeyboardInterrupt:
        module_logger.info("KeyboardInterrupt received. Shutting down.")
        on_closing() # Call the same shutdown handler

if __name__ == '__main__':
    main()