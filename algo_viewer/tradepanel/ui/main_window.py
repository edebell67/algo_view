# 2025-06-29: Dynamic window title update
# FILE: tradepanel/ui/main_window.py
import tkinter as tk
from tkinter import ttk, messagebox, font as tkFont
import pandas as pd
from datetime import datetime
import logging
from typing import Optional, List, Dict, Any, Callable
from dataclasses import dataclass, field
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import sys
import subprocess
import tksheet # 2025-07-06: Added for the new history grid
import queue # 2025-07-24: Added for threading
import threading # 2025-07-24: Added for threading

from tradepanel import constants, utils, api
from tradepanel.models import TradeData, SnapshotDataItem, ForexPriceInfo, TradeHistoryLogEntry
from tradepanel.trade_engine import TradeManager
from tradepanel.strategies.base import _STRATEGY_DEFINITIONS, StrategyRegistry, UIProxyInterface
from tradepanel.agents import AgentManager
from .widgets import DrillDownWindow, BlockDisplayWidget
# 2025-07-23: Added for transcript feature
from tradepanel.floating_log import FloatingLogWindow, UILogHandler

# 2025-07-24: TradeWorker class for background processing
class TradeWorker(threading.Thread):
    def __init__(self, trade_manager: TradeManager, input_queue: queue.Queue, output_queue: queue.Queue):
        super().__init__(daemon=True) # Daemon thread exits when main program exits
        self.trade_manager = trade_manager
        self.input_queue = input_queue
        self.output_queue = output_queue
        self.trade_manager.set_worker_queues(input_queue, output_queue)
        self.logger = logging.getLogger(f"{__name__}.TradeWorker")
        self.logger.info("TradeWorker initialized.")

    def run(self):
        self.logger.info("TradeWorker started running.")
        while True:
            try:
                # Blocking call, waits for a task
                task = self.input_queue.get()
                if task is None: # Sentinel to stop the thread
                    self.logger.info("TradeWorker received stop signal. Exiting.")
                    break

                task_type = task.get("type")
                config = task.get("config")
                fetch_new_data = task.get("fetch_new_data", True)

                if task_type == "refresh_data":
                    self.logger.debug("TradeWorker: Processing refresh_data task.")
                    # Pass a callback to refresh_data_core that puts a signal into the output queue
                    self.trade_manager.refresh_data_core(config, fetch_new_data, lambda: self.output_queue.put("refresh_complete"))
                else:
                    self.logger.warning(f"TradeWorker: Unknown task type received: {task_type}")
            except Exception as e:
                self.logger.error(f"TradeWorker: Error processing task: {e}", exc_info=True)
            finally:
                self.input_queue.task_done()

# Get the logger specific to this module
logger = logging.getLogger(__name__)

# 2025-07-01: Extended LaunchInstanceDialog with advanced options
class LaunchInstanceDialog(tk.Toplevel):
    """A dialog for configuring and launching a new application instance."""
    def __init__(self, parent, current_config: Dict[str, Any], all_products: List[str], all_strategies: List[str], callback: Callable[[Dict[str, Any]], None]):
        super().__init__(parent)
        self.transient(parent)
        self.title("Launch New Instance")
        self.callback = callback

        # --- Basic Config ---
        self.selected_product = tk.StringVar(value=current_config.get('product', ''))
        self.selected_strategy = tk.StringVar(value=current_config.get('strategy', 'None'))
        self.selected_mode = tk.StringVar(value="GUI")
        self.stop_loss = tk.StringVar(value=current_config.get('stop_loss', ''))
        self.profit_target = tk.StringVar(value=current_config.get('profit_target', ''))
        self.is_simulation = tk.BooleanVar(value=current_config.get('simulation', True))

        # --- Advanced Config ---
        self.auto_responder = tk.BooleanVar(value=True)
        self.csv_rule = tk.StringVar(value="gen on pos alt_net")
        self.apply_at_signal_level = tk.BooleanVar(value=True)

        frame = ttk.Frame(self, padding="15")
        frame.pack(expand=True, fill=tk.BOTH)

        # --- Basic Controls ---
        ttk.Label(frame, text="Product:").grid(row=0, column=0, sticky="w", pady=5)
        product_combo = ttk.Combobox(frame, textvariable=self.selected_product, values=all_products, state="readonly")
        product_combo.grid(row=0, column=1, sticky="ew", padx=5)

        ttk.Label(frame, text="Strategy:").grid(row=1, column=0, sticky="w", pady=5)
        strategy_combo = ttk.Combobox(frame, textvariable=self.selected_strategy, values=all_strategies, state="readonly")
        strategy_combo.grid(row=1, column=1, sticky="ew", padx=5)

        ttk.Label(frame, text="Mode:").grid(row=2, column=0, sticky="w", pady=5)
        mode_combo = ttk.Combobox(frame, textvariable=self.selected_mode, values=["GUI", "Headless"], state="readonly")
        mode_combo.grid(row=2, column=1, sticky="ew", padx=5)
        
        ttk.Label(frame, text="Stop Loss:").grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(frame, textvariable=self.stop_loss).grid(row=3, column=1, sticky="ew", padx=5)

        ttk.Label(frame, text="Profit Target:").grid(row=4, column=0, sticky="w", pady=5)
        ttk.Entry(frame, textvariable=self.profit_target).grid(row=4, column=1, sticky="ew", padx=5)

        sim_check = ttk.Checkbutton(frame, text="Run in Simulation Mode", variable=self.is_simulation)
        sim_check.grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))

        # --- Advanced Controls ---
        adv_frame = ttk.LabelFrame(frame, text="Advanced Options", padding=10)
        adv_frame.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 0))

        ttk.Checkbutton(adv_frame, text="Auto Responder", variable=self.auto_responder).pack(anchor="w")
        
        csv_frame = ttk.Frame(adv_frame)
        csv_frame.pack(fill=tk.X, pady=(5,0))
        ttk.Label(csv_frame, text="CSV Rule:").pack(side=tk.LEFT)
        csv_rules=["no csv","gen csv","gen on positive net_return","gen on pos alt_net"]
        ttk.Combobox(csv_frame, textvariable=self.csv_rule, values=csv_rules, state="readonly", width=20).pack(side=tk.LEFT, padx=5)
        
        ttk.Checkbutton(adv_frame, text="Apply CSV Rule @ Signal Level", variable=self.apply_at_signal_level).pack(anchor="w", pady=(5,0))

        frame.grid_columnconfigure(1, weight=1)

        # --- Launch/Cancel Buttons ---
        button_frame = ttk.Frame(self, padding=(0, 10, 0, 0))
        button_frame.pack(fill=tk.X)
        
        ttk.Button(button_frame, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=15)
        ttk.Button(button_frame, text="Launch", command=self._on_launch).pack(side=tk.RIGHT)

        self.grab_set()
        self.wait_window()

    def _on_launch(self):
        # 2025-07-01: Collect advanced options for launch
        launch_config = {
            "product": self.selected_product.get(), "strategy": self.selected_strategy.get(),
            "mode": self.selected_mode.get(), "stop_loss": self.stop_loss.get(),
            "profit_target": self.profit_target.get(),
            "simulation": self.is_simulation.get(),
            "auto_responder": self.auto_responder.get(),
            "csv_rule": self.csv_rule.get(),
            "apply_csv_rule_at_signal_level": self.apply_at_signal_level.get()
        }
        self.callback(launch_config)
        self.destroy()

@dataclass
class PivotAppState:
    is_paused_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    pause_mode_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value='no_pause'))
    pause_auto_close_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    
    refresh_rate: tk.IntVar = field(default_factory=lambda: tk.IntVar(value=constants.DEFAULT_REFRESH_RATE_SECONDS))
    selected_product: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=constants.DEFAULT_SELECTED_PRODUCT))
    selected_model: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="All"))
    selected_time_column: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="created"))
    selected_return_type: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="net_return"))
    selected_tradeable: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="All"))
    selected_linked: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="All"))
    pa_selected_target_profit: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="All"))
    pa_selected_target_loss: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="All"))
    block_size: tk.IntVar = field(default_factory=lambda: tk.IntVar(value=constants.DEFAULT_UI_BLOCK_SIZE_MINUTES))
    num_blocks: tk.IntVar = field(default_factory=lambda: tk.IntVar(value=constants.DEFAULT_UI_NUM_BLOCKS))
    product_trade_quantity_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_MAX_GBP_TRADE_QTY)))
    product_trade_commission_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_GBP_COMMISSION)))
    product_max_total_quantity_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_MAX_GBP_TRADE_QTY)))
    auto_responder_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    buy_response_limit_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="75"))
    sell_response_limit_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="75"))
    silent_prompts_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    flip_trade_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    reverse_trade_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    stop_loss_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_STOP_LOSS)))
    profit_target_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_PROFIT_TARGET)))
    protection_value_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_PROTECTION_PERCENTAGE)))
    # --- Thresholds for S05 and S06 ---
    s05_closed_trade_threshold_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_S05_CLOSED_TRADE_THRESHOLD)))
    s06_min_diff_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_S06_MIN_DIFF)))
    # --- Threshold for S07 (and now S08) ---
    s07_pos_trade_threshold_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_S07_UI_THRESHOLD)))
    # 2025-06-27: Added for S09
    s09_lookback_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_S09_LOOKBACK)))
    s061_open_trade_range_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_S061_OPEN_TRADE_RANGE)))
    
    csv_gen_rule_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="no csv"))
    apply_csv_rule_at_signal_level_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    use_trailing_stop_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    trade_at_avg_price_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    avg_tradeable_range_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_AVG_TRADEABLE_RANGE)))
    selected_strategy_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="None"))
    trade_restriction_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="All Trades"))
    simulation_mode_display_text: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=" - LIVE"))
    send_csv_to_test_folder_var: tk.BooleanVar = field(default_factory=lambda: tk.BooleanVar(value=True))
    selected_agent_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="None"))
    # 2025-07-04: Replaced apply_directional_bias_var with a mode selector
    directional_bias_mode_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value='No Directional Bias'))
    bias_display_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="Active Bias: None"))
    bias_threshold_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="25"))
    max_bias_threshold_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="99999.0"))  # Upper bound for bias range # 2025-07-29: Changed default to 99999.0

    # 2025-07-03: Added for Strategy00BS additional trade logic
    max_added_trade_qty_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_MAX_ADDED_TRADE_QTY)))
    additional_trade_condition_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="None"))
    # 2025-07-09: Added missing state variable for the S00BS 'Net Return > X' condition threshold
    add_trade_threshold_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_ADD_TRADE_THRESHOLD)))
    max_added_trades_count_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=str(constants.DEFAULT_MAX_ADDED_TRADES_COUNT)))

    # 2025-07-01: Added for Auto-Launch Trigger
    auto_launch_enabled_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    auto_launch_condition_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="net_return > X"))
    auto_launch_threshold_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="100"))

    # 2025-07-03: Added for daily target feature
    daily_target_pnl_type_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="net_return"))
    daily_target_status_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=""))

    # 2025-07-14: Added for Strategy11
    #s11_filter_datetime_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    # 2025-07-14: Added for Strategy11
    # initialise blank; only filled when user clicks “Update”
    s11_filter_datetime_var: tk.StringVar = field(
        default_factory=lambda: tk.StringVar(value="")
    )
    # 2025-07-19: Added for S08R range type UI selection
    s08r_range_type_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value=constants.DEFAULT_S08R_RANGE_TYPE))
    # 2025-07-28: Added for S00BS "Close All at Target" feature
    s00bs_close_all_at_target_var: tk.BooleanVar = field(default_factory=tk.BooleanVar)
    # 2025-07-28: Added for directional bias source selection
    bias_source_var: tk.StringVar = field(default_factory=lambda: tk.StringVar(value="Open Trades"))

    def get_current_config_dict(self) -> Dict[str, Any]:
        pause_mode = self.pause_mode_var.get()
        is_paused = (pause_mode == 'manual_pause')
        
        backend_pause_mode = pause_mode
        if pause_mode in ('no_pause', 'manual_pause'):
            backend_pause_mode = 'manual' 

        return {
            "is_paused_var": is_paused, "pause_mode_var": backend_pause_mode, "pause_auto_close_var": self.pause_auto_close_var.get(),
            "refresh_rate": self.refresh_rate.get(), "selected_product": self.selected_product.get(), "selected_model": self.selected_model.get(),
            "selected_time_column": self.selected_time_column.get(), "selected_return_type": self.selected_return_type.get(),
            "selected_tradeable": self.selected_tradeable.get(), "selected_linked": self.selected_linked.get(),
            "pa_selected_target_profit": self.pa_selected_target_profit.get(), "pa_selected_target_loss": self.pa_selected_target_loss.get(),
            "block_size": self.block_size.get(), "num_blocks": self.num_blocks.get(), "product_trade_quantity_var": self.product_trade_quantity_var.get(),
            "product_trade_commission_var": self.product_trade_commission_var.get(), "product_max_total_quantity_var": self.product_max_total_quantity_var.get(),
            "auto_responder_var": self.auto_responder_var.get(), "buy_response_limit_var": self.buy_response_limit_var.get(),
            "sell_response_limit_var": self.sell_response_limit_var.get(), "silent_prompts_var": self.silent_prompts_var.get(),
            "flip_trade_csv_active": self.flip_trade_var.get(), "reverse_trade_active": self.reverse_trade_var.get(),
            "stop_loss_var": self.stop_loss_var.get(), "profit_target_var": self.profit_target_var.get(),
            "protection_value_var": self.protection_value_var.get(), "s05_closed_trade_threshold_var": self.s05_closed_trade_threshold_var.get(),
            "s06_min_diff_var": self.s06_min_diff_var.get(),
            "s07_pos_trade_threshold_var": self.s07_pos_trade_threshold_var.get(),
            "csv_gen_rule_var": self.csv_gen_rule_var.get(), "apply_csv_rule_at_signal_level": self.apply_csv_rule_at_signal_level_var.get(),
            "use_trailing_stop_var": self.use_trailing_stop_var.get(), "trade_at_avg_price_var": self.trade_at_avg_price_var.get(),
            "avg_tradeable_range_var": self.avg_tradeable_range_var.get(), "selected_strategy_var": self.selected_strategy_var.get(),
            "trade_restriction_var": self.trade_restriction_var.get(), "send_csv_to_test_folder_var": self.send_csv_to_test_folder_var.get(),
            "selected_agent": self.selected_agent_var.get(),
            # 2025-07-04: Replaced apply_directional_bias_var with a mode selector
            "directional_bias_mode": self.directional_bias_mode_var.get(),
            # 2025-07-01: Added for Auto-Launch Trigger
            "auto_launch_enabled": self.auto_launch_enabled_var.get(),
            "auto_launch_condition": self.auto_launch_condition_var.get(),
            "auto_launch_threshold": self.auto_launch_threshold_var.get(),
            # 2025-07-03: Added for Strategy00BS additional trade logic
            "max_added_trade_qty": self.max_added_trade_qty_var.get(),
            "additional_trade_condition": self.additional_trade_condition_var.get(),
            "add_trade_threshold": self.add_trade_threshold_var.get(),
            "max_added_trades_count": self.max_added_trades_count_var.get(),
            # 2025-07-03: Added for daily target feature
            "daily_target_pnl_type": self.daily_target_pnl_type_var.get(),
            # 2025-07-19: Added for S08R range type UI selection
            "s08r_range_type": self.s08r_range_type_var.get(),
            # 2025-07-28: Added for S00BS "Close All at Target" feature
            "s00bs_close_all_at_target": self.s00bs_close_all_at_target_var.get()
            # 2025-07-14: Added for Strategy11
            #"s11_filter_datetime": self.s11_filter_datetime_var.get()
        }
''

class PivotApp(UIProxyInterface):
    # 2025-07-23: Updated constructor for transcript handler
    def __init__(self, root: tk.Tk, state: PivotAppState, manager: TradeManager, transcript_handler: UILogHandler):
        self.root = root
        self.app_state = state
        self.manager = manager
        self.transcript_handler = transcript_handler
        self.transcript_window: Optional[FloatingLogWindow] = None
        self.manager.ui_proxy = self
        # 2025-07-01: Set the auto-launch callback
        self.manager.auto_launch_callback = self._launch_new_instance

        # 2025-07-24: Setup for threading
        self.worker_input_queue = queue.Queue()
        self.worker_output_queue = queue.Queue()
        self.trade_worker = TradeWorker(self.manager, self.worker_input_queue, self.worker_output_queue)
        self.trade_worker.start()

        # Initialize logger for this class
        self.logger = logger # Assign the module logger to self.logger

        self._update_window_title()
        self.root.geometry("1250x640")
        
        self.agent_manager = AgentManager(self)
        if hasattr(self.manager, 'agent_manager'):
             self.manager.agent_manager = self.agent_manager

        self.product_dropdown: Optional[ttk.Combobox] = None
        self.model_dropdown: Optional[ttk.Combobox] = None
        self.linked_dropdown: Optional[ttk.Combobox] = None
        self.target_profit_dropdown: Optional[ttk.Combobox] = None
        self.target_loss_dropdown: Optional[ttk.Combobox] = None
        # --- New: Threshold entry for S08 ---
        self.s08_entry_threshold_entry: Optional[ttk.Entry] = None
        # --- End New ---
        self.blocks_container_canvas: Optional[tk.Canvas] = None
        self.blocks_scrollable_frame: Optional[ttk.Frame] = None
        self._block_display_widgets: List[BlockDisplayWidget] = []
        self.product_panel_title_label: Optional[ttk.Label] = None
        self.product_ask_price_label: Optional[ttk.Label] = None
        self.product_bid_price_label: Optional[ttk.Label] = None
        self.active_product_trades_title_label: Optional[ttk.Label] = None
        self.product_active_trades_display_area: Optional[ttk.Frame] = None
        self.total_product_panel_pnl_title_label: Optional[ttk.Label] = None
        self.product_total_closed_pnl_label: Optional[ttk.Label] = None
        self.product_total_closed_alt_pnl_label: Optional[ttk.Label] = None
        self.product_trade_history_title_label: Optional[ttk.Label] = None
        self.product_trade_history_sheet: Optional[tksheet.Sheet] = None # 2025-07-06: Replaced tk.Text with tksheet.Sheet
        self.product_buy_button: Optional[ttk.Button] = None
        self.product_sell_button: Optional[ttk.Button] = None
        self.history_graph_win: Optional[tk.Toplevel] = None
        self.history_graph_fig: Optional[plt.Figure] = None
        self.history_graph_ax_left: Optional[plt.Axes] = None
        self.history_graph_ax_right: Optional[plt.Axes] = None
        self.history_graph_canvas: Optional[FigureCanvasTkAgg] = None
        self.history_graph_open_win: Optional[tk.Toplevel] = None
        self.history_graph_open_fig: Optional[plt.Figure] = None
        self.history_graph_open_ax_left: Optional[plt.Axes] = None
        self.history_graph_open_ax_right: Optional[plt.Axes] = None
        self.history_graph_open_canvas: Optional[FigureCanvasTkAgg] = None
        self.history_win: Optional[tk.Toplevel] = None
        self.history_tree: Optional[ttk.Treeview] = None
        self.daily_net_return_win: Optional[tk.Toplevel] = None
        self.daily_net_return_fig: Optional[plt.Figure] = None
        self.daily_net_return_ax: Optional[plt.Axes] = None
        self.daily_net_return_canvas: Optional[FigureCanvasTkAgg] = None
        self.pos_buy_sell_count_win: Optional[tk.Toplevel] = None
        self._pos_buy_sell_count_after_id: Optional[str] = None
        self._last_known_products: List[str] = []
        self._last_known_models: List[str] = []
        self._last_known_linked_vals: List[str] = []
        self._last_known_target_profits: List[str] = []
        self._last_known_target_losses: List[str] = []
        self.total_open_pnl_label: Optional[ttk.Label] = None
        self.total_open_alt_pnl_label: Optional[ttk.Label] = None
        self.pause_mode_combo: Optional[ttk.Combobox] = None
        self.auto_close_checkbutton: Optional[ttk.Checkbutton] = None
        self.product_c_summary_frame: Optional[ttk.Frame] = None

        # 2025-07-03: Added for daily target feature
        self.daily_target_status_label: Optional[ttk.Label] = None

        # 2025-07-03: Added for Strategy00BS additional trade logic
        # 2025-07-03: Added for Strategy00BS additional trade logic
        self.s00bs_additional_trade_frame: Optional[ttk.Frame] = None
        # 2025-07-14: Added for Strategy11
        self.s11_datetime_filter_frame: Optional[ttk.Frame] = None
        
        self._setup_ui()
        self._load_initial_dropdown_values()

        # 2025-07-27: Perform an initial, synchronous refresh to populate the UI at startup.
        # This prevents the UI from appearing empty while waiting for the first async refresh.
        self.logger.info("Performing initial synchronous data refresh to populate UI at startup...")
        initial_config = self.app_state.get_current_config_dict()

        # 2025-07-27: Fetch initial forex prices synchronously.
        self.manager.initial_forex_price_fetch(initial_config.get('selected_product', ''))

        # Call the core data processing logic directly. fetch_new_data is False because
        # _load_initial_dropdown_values() just fetched the data.
        self.manager.refresh_data_core(config=initial_config, fetch_new_data=False)
        # Directly call the UI update methods to render the processed data.
        self._update_ui_after_refresh()
        self.logger.info("Initial UI population complete.")

        self._start_ui_auto_refresh()

    def _update_window_title(self) -> None:
        #Updates the main window title based on the selected strategy.
        strat_name = self.app_state.selected_strategy_var.get()
        title_name = strat_name if strat_name and strat_name != "None" else "TradePanel"
        
        mode_text = self.app_state.simulation_mode_display_text.get()
        session_id_short = self.manager.session_guid[:8]
        
        self.root.title(f"{title_name} (v:{constants.VERSION}) - {session_id_short}{mode_text}")

    # This tiny add-on stops the crash the engine just reported
    def update_trade_display(self):
        #Refresh the panels after a trade opens or closes.
        self.update_stats_display()          # numbers on the left
        self.update_product_trade_panel()    # table on the right



    def request_user_confirmation(self, title: str, message: str) -> bool:
        logger.info(f"Requesting user confirmation. Title: '{title}'")
        return messagebox.askyesno(title, message, parent=self.root)

    def get_current_config_as_dict(self) -> Dict[str, Any]:
        return self.app_state.get_current_config_dict()

    def set_config_value(self, config_key: str, value: Any) -> None:
        #Allows an agent to programmatically set a UI config value.
        if hasattr(self.app_state, config_key):
            try:
                var = getattr(self.app_state, config_key)
                # Check if the value is different before setting to avoid unnecessary updates/tracers
                if var.get() != value:
                    var.set(value)
                    logger.debug(f"Agent set UI config '{config_key}' to '{value}'")
                    # If setting a strategy or agent, may need to trigger a refresh or update UI
                    if config_key == 'selected_strategy_var':
                        self.trigger_manual_refresh(fetch_new=False)
                    if config_key == 'selected_agent_var':
                        self.agent_manager.set_active_agent(value)
                        # No direct refresh needed, agent eval happens in TradeManager
                
            except Exception as e:
                logger.error(f"Agent failed to set UI config '{config_key}' to '{value}': {e}")
        else:
            logger.warning(f"Agent tried to set unknown UI config key: {config_key}")
    
        
    def _update_pause_combo_display(self, *args):
        #Ensures the pause mode combobox display text matches the internal state.#
        if not self.pause_mode_combo: return
        
        mode_map = {
            "no_pause": "No Pause",
            "manual_pause": "Manual Pause",
            "buy_criteria": "Buy Criteria Pause",
            "sell_criteria": "Sell Criteria Pause"
        }
        
        current_internal_value = self.app_state.pause_mode_var.get()
        display_value = mode_map.get(current_internal_value)
        
        if display_value and self.pause_mode_combo.get() != display_value:
            self.pause_mode_combo.set(display_value)

    def _on_pause_mode_change(self, *args):
        if not self.auto_close_checkbutton: return
        mode = self.app_state.pause_mode_var.get()
        if mode in ['buy_criteria', 'sell_criteria']:
            self.auto_close_checkbutton.config(state=tk.NORMAL)
        else:
            self.auto_close_checkbutton.config(state=tk.DISABLED)
            self.app_state.pause_auto_close_var.set(False)
        # Trigger a UI refresh to re-evaluate trade buttons if pause state changes
        self.update_product_trade_panel() 
    
    def _on_strategy_change(self, event=None):
        #Handles actions when the strategy combobox selection changes.
        self._update_window_title()
        selected_strat_name = self.app_state.selected_strategy_var.get()
        self.logger.info(f"Strategy changed to: {selected_strat_name}")

    
        # 2025-07-03: Show/hide additional trade controls for Strategy00BS
        if self.s00bs_additional_trade_frame:
            if selected_strat_name == "Strategy 00BS":
                self.s00bs_additional_trade_frame.pack(fill=tk.X, pady=1)
                # 2025-07-28: Show/hide the "Close All at Target" checkbox
                if hasattr(self, 's00bs_close_all_at_target_checkbox'):
                    self.s00bs_close_all_at_target_checkbox.pack(side=tk.LEFT, padx=(10, 0))
            else:
                self.s00bs_additional_trade_frame.pack_forget()
                # 2025-07-28: Hide the "Close All at Target" checkbox
                if hasattr(self, 's00bs_close_all_at_target_checkbox'):
                    self.s00bs_close_all_at_target_checkbox.pack_forget()

        # 2025-07-14: Show/hide datetime filter for Strategy11
        if self.s11_datetime_filter_frame:
            if selected_strat_name in ("Strategy 11", "Strategy 11P"):
                self.s11_datetime_filter_frame.pack(fill=tk.X, pady=1)
            else:
                self.s11_datetime_filter_frame.pack_forget()

        
        # Potentially show/hide strategy-specific parameters here.
        # For now, just triggering a refresh is sufficient.
        self.trigger_manual_refresh(fetch_new=False)
    
    def _on_agent_change(self, event=None):
        """Handles actions when the agent combobox selection changes."""
        selected_agent_name = self.app_state.selected_agent_var.get()
        self.logger.info(f"Agent changed to: {selected_agent_name}")
        # The TradeManager's agent manager will pick this up on the next refresh cycle.
        # Explicitly setting it might be redundant if the config dict is always passed,
        # but good for ensuring immediate awareness if agent logic is tied to UI.
        if hasattr(self.manager, 'agent_manager'):
             self.manager.agent_manager.set_active_agent(selected_agent_name)
        # Triggering a refresh ensures the agent's evaluation cycle runs soon.
        self.trigger_manual_refresh(fetch_new=False)

    def _update_bias_restriction(self) -> None:
        """Applies trade restriction based on the selected directional bias mode."""
        # 2025-07-09: Corrected UnboundLocalError by defining trade counts before use.
        bias_mode = self.app_state.directional_bias_mode_var.get()

        if bias_mode == 'No Directional Bias':
            self.app_state.trade_restriction_var.set("All Trades")
            self.app_state.bias_display_var.set("Active Bias: None")
            return

        if not self._block_display_widgets:
            return

        block_0 = self._block_display_widgets[0]
        
        # 2025-07-28: Use selected bias source for trade counts
        bias_source = self.app_state.bias_source_var.get()
        if bias_source == "Open Trades":
            buy_trades = block_0.buy_open_total_trades
            sell_trades = block_0.sell_open_total_trades
        elif bias_source == "Closed Positive":
            buy_trades = block_0.buy_closed_positive_trades
            sell_trades = block_0.sell_closed_positive_trades
        else:
            # Default to Open Trades if an unknown source is selected
            buy_trades = block_0.buy_open_total_trades
            sell_trades = block_0.sell_open_total_trades
            self.logger.warning(f"Unknown bias source '{bias_source}'. Defaulting to 'Open Trades'.")

        # 2025-07-29: Universal early exit if no open trades, as bias is meaningless without them.
        # This check applies regardless of the selected bias_source.
        if block_0.buy_open_total_trades == 0 and block_0.sell_open_total_trades == 0:
            self.app_state.trade_restriction_var.set("All Trades")
            self.app_state.bias_display_var.set("Active Bias: None")
            return

        try:
            threshold_pct = float(self.app_state.bias_threshold_var.get())
        except (ValueError, TypeError):
            threshold_pct = 25.0  # default lower threshold %

        try:
            max_threshold_pct = float(self.app_state.max_bias_threshold_var.get())
        except (ValueError, TypeError):
            max_threshold_pct = 99999.0  # 2025-07-29: Updated default upper threshold %

        # Ensure upper threshold is above lower threshold by at least 1 percent
        if max_threshold_pct <= threshold_pct:
            max_threshold_pct = threshold_pct + 1.0

        multiplier = 1 + (threshold_pct / 100.0)
        max_multiplier = 1 + (max_threshold_pct / 100.0)

        # LONG bias when buy/sell ratio between multiplier and max_multiplier
        is_long_bias = False
        if sell_trades == 0:
            if buy_trades > 0:
                is_long_bias = True # Extreme long bias when sell_trades is zero and buy_trades is positive
        else: # sell_trades > 0, so we can calculate ratio
            ratio = buy_trades / sell_trades
            is_long_bias = (ratio > multiplier) and (ratio < max_multiplier)

        # SHORT bias when sell/buy ratio between multiplier and max_multiplier
        is_short_bias = False
        if buy_trades == 0:
            if sell_trades > 0:
                is_short_bias = True # Extreme short bias when buy_trades is zero and sell_trades is positive
        else: # buy_trades > 0, so we can calculate ratio
            ratio = sell_trades / buy_trades
            is_short_bias = (ratio > multiplier) and (ratio < max_multiplier)


        if bias_mode == 'Negative Directional Bias':
            if is_long_bias:
                self.app_state.trade_restriction_var.set("Sell Only")
                self.app_state.bias_display_var.set("Active Bias: Long (Negative)")
            elif is_short_bias:
                self.app_state.trade_restriction_var.set("Buy Only")
                self.app_state.bias_display_var.set("Active Bias: Short (Negative)")
            else:
                self.app_state.trade_restriction_var.set("All Trades")
                self.app_state.bias_display_var.set("Active Bias: None")
        
        elif bias_mode == 'Positive Directional Bias':
            if is_long_bias:
                self.app_state.trade_restriction_var.set("Buy Only")
                self.app_state.bias_display_var.set("Active Bias: Long (Positive)")
            elif is_short_bias:
                self.app_state.trade_restriction_var.set("Sell Only")
                self.app_state.bias_display_var.set("Active Bias: Short (Positive)")
            else:
                self.app_state.trade_restriction_var.set("All Trades")
                self.app_state.bias_display_var.set("Active Bias: None")

    def _setup_product_trade_panel(self, parent_frame: ttk.Frame) -> None:
        parent_frame.columnconfigure(0, weight=1)
        
        title_font = ("Arial", 11, "bold")
        self.product_panel_title_label = ttk.Label(parent_frame, text="Trade Panel", font=title_font)
        self.product_panel_title_label.grid(row=0, column=0, columnspan=2, pady=(0, 5), sticky="w")
        
        price_and_button_frame = ttk.Frame(parent_frame)
        price_and_button_frame.grid(row=1, column=0, columnspan=2, pady=(0, 5), sticky="ew")
        
        ttk.Label(price_and_button_frame, text="Ask:").pack(side=tk.LEFT)
        self.product_ask_price_label = ttk.Label(price_and_button_frame, text="N/A", font=("Arial", 10, "bold"), foreground="red")
        self.product_ask_price_label.pack(side=tk.LEFT, padx=(2, 5))
        self.product_buy_button = ttk.Button(price_and_button_frame, text="BUY", command=self.execute_manual_buy_trade)
        self.product_buy_button.pack(side=tk.LEFT, padx=(0, 15))

        ttk.Label(price_and_button_frame, text="Bid:").pack(side=tk.LEFT)
        self.product_bid_price_label = ttk.Label(price_and_button_frame, text="N/A", font=("Arial", 10, "bold"), foreground="green")
        self.product_bid_price_label.pack(side=tk.LEFT, padx=(2, 5))
        self.product_sell_button = ttk.Button(price_and_button_frame, text="SELL", command=self.execute_manual_sell_trade)
        self.product_sell_button.pack(side=tk.LEFT)

        trade_entry_frame = ttk.Frame(parent_frame)
        trade_entry_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ttk.Label(trade_entry_frame, text="Qty:").pack(side=tk.LEFT)
        ttk.Entry(trade_entry_frame, textvariable=self.app_state.product_trade_quantity_var, width=8).pack(side=tk.LEFT, padx=5)
        ttk.Label(trade_entry_frame, text="Comm:").pack(side=tk.LEFT)
        ttk.Entry(trade_entry_frame, textvariable=self.app_state.product_trade_commission_var, width=8).pack(side=tk.LEFT, padx=5)
        ttk.Label(trade_entry_frame, text="Max Qty:").pack(side=tk.LEFT)
        ttk.Entry(trade_entry_frame, textvariable=self.app_state.product_max_total_quantity_var, width=8).pack(side=tk.LEFT, padx=5)
        
        active_trades_frame = ttk.LabelFrame(parent_frame, text="Active Trades")
        active_trades_frame.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=(0, 5))
        self.active_product_trades_title_label = active_trades_frame.cget("labelwidget")
        active_trades_frame.rowconfigure(1, weight=1)
        active_trades_frame.columnconfigure(0, weight=1)
        
        total_open_pnl_frame = ttk.Frame(active_trades_frame)
        total_open_pnl_frame.grid(row=0, column=0, columnspan=2, sticky='ew', padx=2, pady=2)
        ttk.Label(total_open_pnl_frame, text="Total Open P/L:", font=("Arial", 8, "bold")).pack(side=tk.LEFT)
        self.total_open_pnl_label = ttk.Label(total_open_pnl_frame, text="0.00", font=("Arial", 8, "bold"))
        self.total_open_pnl_label.pack(side=tk.LEFT, padx=2)
        self.total_open_alt_pnl_label = ttk.Label(total_open_pnl_frame, text="(0.00)", font=("Arial", 8))
        self.total_open_alt_pnl_label.pack(side=tk.LEFT, padx=2)

        active_canvas = tk.Canvas(active_trades_frame, borderwidth=0, highlightthickness=0, height=1)
        active_scrollbar = ttk.Scrollbar(active_trades_frame, orient="vertical", command=active_canvas.yview)
        self.product_active_trades_display_area = ttk.Frame(active_canvas)
        self.product_active_trades_display_area.bind("<Configure>", lambda e: active_canvas.configure(scrollregion=active_canvas.bbox("all")))
        active_canvas.create_window((0, 0), window=self.product_active_trades_display_area, anchor="nw")
        active_canvas.configure(yscrollcommand=active_scrollbar.set)
        active_canvas.grid(row=1, column=0, sticky="nsew")
        active_scrollbar.grid(row=1, column=1, sticky="ns")
        
        pnl_frame = ttk.Frame(parent_frame)
        pnl_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(5, 5))
        self.total_product_panel_pnl_title_label = ttk.Label(pnl_frame, text="Total Panel Closed P/L:", font=("Arial", 9, "bold"))
        self.total_product_panel_pnl_title_label.pack(side=tk.LEFT)
        self.product_total_closed_pnl_label = ttk.Label(pnl_frame, text="0.00", font=("Arial", 9, "bold"), foreground="green")
        self.product_total_closed_pnl_label.pack(side=tk.LEFT, padx=5)
        self.product_total_closed_alt_pnl_label = ttk.Label(pnl_frame, text="(0.00)", font=("Arial", 9))
        self.product_total_closed_alt_pnl_label.pack(side=tk.LEFT, padx=5)
        
        self.product_c_summary_frame = ttk.Frame(pnl_frame)
        self.product_c_summary_frame.pack(side=tk.LEFT, padx=10)

        # 2025-07-06: Added history summary button
        button_frame = ttk.Frame(pnl_frame)
        button_frame.pack(side=tk.RIGHT, padx=5)
        ttk.Button(button_frame, text="Summary", command=self._show_trade_history_summary, width=8).pack(side=tk.LEFT)
        ttk.Button(button_frame, text="XL", command=self.export_history, width=4).pack(side=tk.LEFT, padx=(5,0))

        history_frame = ttk.LabelFrame(parent_frame, text="Trade History")
        history_frame.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=(5, 0))
        self.product_trade_history_title_label = history_frame.cget("labelwidget")
        history_frame.rowconfigure(0, weight=1)
        history_frame.columnconfigure(0, weight=1)
        
        # 2025-07-06: Replaced tk.Text with a tksheet.Sheet for sortable grid display
        self.product_trade_history_sheet = tksheet.Sheet(history_frame,
                                                         height=constants.DEFAULT_TRADE_HISTORY_HEIGHT_ROWS * 15, # Approximate height
                                                         show_x_scrollbar=True,
                                                         show_y_scrollbar=True)
        self.product_trade_history_sheet.grid(row=0, column=0, sticky="nsew")
        # 2025-07-14: Removed readonly setting to make sheet editable.
        # self.product_trade_history_sheet.readonly(True) # Make the sheet read-only
        
        parent_frame.rowconfigure(3, weight=constants.DEFAULT_ACTIVE_TRADES_ROW_WEIGHT)
        parent_frame.rowconfigure(5, weight=constants.DEFAULT_TRADE_HISTORY_ROW_WEIGHT)

    def _setup_ui(self) -> None:
        control_frame = ttk.Frame(self.root, padding="5"); control_frame.pack(fill=tk.X)
        ttk.Label(control_frame,text="Refresh (s):").pack(side=tk.LEFT);ttk.Entry(control_frame,textvariable=self.app_state.refresh_rate,width=5).pack(side=tk.LEFT,padx=5)
        ttk.Button(control_frame, text="Launch Instance", command=self._show_launch_instance_dialog).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Refresh Now", command=lambda: self.trigger_manual_refresh(fetch_new=True)).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Show History", command=self.show_snapshot_history).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Hist Graph (Closed)", command=self.show_history_graph_closed).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Hist Graph (Open)", command=self.show_history_graph_open).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Daily Net Return", command=self.show_daily_net_return_graph).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Buy/Sell Counts", command=self.show_pos_buy_sell_count_screen).pack(side=tk.LEFT, padx=5)
        # 2025-07-23: Added for transcript feature
        ttk.Button(control_frame, text="View Transcript", command=self._show_transcript_window).pack(side=tk.LEFT, padx=5)
        ttk.Button(control_frame, text="Strategy Details", command=self.show_strategy_details).pack(side=tk.RIGHT, padx=5)
        ttk.Button(control_frame, text="Clear All Trades", command=self.clear_all_product_trades_confirmed).pack(side=tk.RIGHT, padx=5)
        
        filters_outer_frame=ttk.LabelFrame(self.root,text="Filters & View Options",padding="5"); filters_outer_frame.pack(fill=tk.X,padx=5,pady=2)
        filter_row1=ttk.Frame(filters_outer_frame); filter_row1.pack(fill=tk.X,pady=2)
        ttk.Label(filter_row1,text="Time Column:").pack(side=tk.LEFT);time_col_combo=ttk.Combobox(filter_row1,textvariable=self.app_state.selected_time_column,values=("created","last_update"),state="readonly",width=10);time_col_combo.pack(side=tk.LEFT,padx=5);time_col_combo.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))
        ttk.Label(filter_row1,text="Product:").pack(side=tk.LEFT,padx=(10,0));self.product_dropdown=ttk.Combobox(filter_row1,textvariable=self.app_state.selected_product,postcommand=self._load_initial_dropdown_values,width=10);self.product_dropdown.pack(side=tk.LEFT,padx=5);self.product_dropdown.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=True))
        ttk.Label(filter_row1,text="Model:").pack(side=tk.LEFT,padx=(10,0));self.model_dropdown=ttk.Combobox(filter_row1,textvariable=self.app_state.selected_model,width=10,state="readonly");self.model_dropdown.pack(side=tk.LEFT,padx=5);self.model_dropdown.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))
        filter_row2=ttk.Frame(filters_outer_frame);filter_row2.pack(fill=tk.X,pady=2)
        ttk.Label(filter_row2,text="Block Size (min):").pack(side=tk.LEFT);ttk.Entry(filter_row2,textvariable=self.app_state.block_size,width=5).pack(side=tk.LEFT,padx=5)
        ttk.Label(filter_row2,text="# Blocks:").pack(side=tk.LEFT,padx=(10,0));ttk.Entry(filter_row2,textvariable=self.app_state.num_blocks,width=5).pack(side=tk.LEFT,padx=5)
        self.app_state.block_size.trace_add("write",lambda*a:self.trigger_manual_refresh(fetch_new=False));self.app_state.num_blocks.trace_add("write",lambda*a:self.trigger_manual_refresh(fetch_new=False))
        ttk.Label(filter_row2,text="Return Type:").pack(side=tk.LEFT,padx=(10,0));ret_type_combo=ttk.Combobox(filter_row2,textvariable=self.app_state.selected_return_type,state="readonly",values=("net_return","alt_net_return"),width=12);ret_type_combo.pack(side=tk.LEFT,padx=5);ret_type_combo.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))
        filter_row3=ttk.Frame(filters_outer_frame);filter_row3.pack(fill=tk.X,pady=2)
        ttk.Label(filter_row3,text="Tradeable:").pack(side=tk.LEFT);tradeable_combo=ttk.Combobox(filter_row3,textvariable=self.app_state.selected_tradeable,state="readonly",values=("All","1","0"),width=5);tradeable_combo.pack(side=tk.LEFT,padx=5);tradeable_combo.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))
        ttk.Label(filter_row3,text="Linked:").pack(side=tk.LEFT,padx=(10,0));self.linked_dropdown=ttk.Combobox(filter_row3,textvariable=self.app_state.selected_linked,state="readonly",width=5);self.linked_dropdown.pack(side=tk.LEFT,padx=5);self.linked_dropdown.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))
        ttk.Label(filter_row3,text="PA Tgt Profit:").pack(side=tk.LEFT,padx=(10,0));self.target_profit_dropdown=ttk.Combobox(filter_row3,textvariable=self.app_state.pa_selected_target_profit,state="readonly",width=10);self.target_profit_dropdown.pack(side=tk.LEFT,padx=5);self.target_profit_dropdown.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))
        ttk.Label(filter_row3,text="PA Tgt Loss:").pack(side=tk.LEFT,padx=(10,0));self.target_loss_dropdown=ttk.Combobox(filter_row3,textvariable=self.app_state.pa_selected_target_loss,state="readonly",width=10);self.target_loss_dropdown.pack(side=tk.LEFT,padx=5);self.target_loss_dropdown.bind("<<ComboboxSelected>>",lambda e:self.trigger_manual_refresh(fetch_new=False))

        # 2025-07-03: Added for daily target feature
        # 2025-07-03: Reposition Daily Target & Auto-Launch Trigger side-by-side
        target_auto_container = ttk.Frame(self.root)
        target_auto_container.pack(fill=tk.X, padx=5, pady=2)
        target_auto_container.columnconfigure((0,1,2), weight=1) # 2025-07-19: Added column for S08R
        # 2025-07-03: Reposition Daily Target & Auto-Launch Trigger side-by-side
        target_auto_container = ttk.Frame(self.root)
        target_auto_container.pack(fill=tk.X, padx=5, pady=2)
        target_auto_container.columnconfigure((0,1), weight=1)
        daily_target_frame = ttk.LabelFrame(target_auto_container, text="Daily Target", padding=5)
        # 2025-07-03: Replaced pack with grid for side-by-side layout
        # 2025-07-03: Replaced pack with grid for side-by-side layout
        # # daily_target_frame.pack(fill=tk.X, padx=5, pady=2)
        daily_target_frame.grid(row=0, column=1, sticky='w', padx=(10,0))
        daily_target_frame.grid(row=0, column=1, sticky='w', padx=(10,0))

        ttk.Label(daily_target_frame, text="P&L Type:").pack(side=tk.LEFT)
        pnl_type_combo = ttk.Combobox(daily_target_frame, textvariable=self.app_state.daily_target_pnl_type_var,
                                      values=["net_return", "alt_net_return"], state="readonly", width=15)
        pnl_type_combo.pack(side=tk.LEFT, padx=5)

        self.daily_target_status_label = ttk.Label(daily_target_frame, textvariable=self.app_state.daily_target_status_var, font=("Arial", 10, "bold"))
        self.daily_target_status_label.pack(side=tk.LEFT, padx=10)

        # 2025-07-19: Added for S08R range type UI selection
        s08r_frame = ttk.LabelFrame(target_auto_container, text="S08R Range Type", padding=5)
        s08r_frame.grid(row=0, column=2, sticky='w', padx=(10,0))
        s08r_range_combo = ttk.Combobox(s08r_frame, textvariable=self.app_state.s08r_range_type_var,
                                        values=constants.S08R_RANGE_TYPE_OPTIONS, state="readonly", width=15)
        s08r_range_combo.pack(side=tk.LEFT, padx=5)

        # 2025-07-01: Added Auto-Launch Trigger UI
        auto_launch_frame = ttk.LabelFrame(target_auto_container, text="Auto-Launch Trigger", padding=5)
        # 2025-07-03: Replaced pack with grid for side-by-side layout
        # 2025-07-03: Replaced pack with grid for side-by-side layout
        # # auto_launch_frame.pack(fill=tk.X, padx=5, pady=2)
        auto_launch_frame.grid(row=0, column=0, sticky='w')
        auto_launch_frame.grid(row=0, column=0, sticky='w')

        ttk.Checkbutton(auto_launch_frame, text="Enable", variable=self.app_state.auto_launch_enabled_var).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(auto_launch_frame, text="Condition:").pack(side=tk.LEFT)
        condition_combo = ttk.Combobox(auto_launch_frame, textvariable=self.app_state.auto_launch_condition_var,
                                       values=["net_return > X", "net_return < X", "alt_net_return > X", "alt_net_return < X"],
                                       state="readonly", width=20)
        condition_combo.pack(side=tk.LEFT, padx=5)

        ttk.Label(auto_launch_frame, text="Threshold (X):").pack(side=tk.LEFT)
        ttk.Entry(auto_launch_frame, textvariable=self.app_state.auto_launch_threshold_var, width=10).pack(side=tk.LEFT, padx=5)
        
        strat_auto_frame=ttk.LabelFrame(self.root,text="Strategy & Automation",padding="5"); strat_auto_frame.pack(fill=tk.X,padx=5,pady=2)
        
        control_row_frame=ttk.Frame(strat_auto_frame)
        control_row_frame.pack(fill=tk.X, pady=(0, 3))
        
        ttk.Label(control_row_frame, text="Trade Restriction:").pack(side=tk.LEFT)
        restr_combo=ttk.Combobox(control_row_frame, textvariable=self.app_state.trade_restriction_var,
                                 values=("All Trades", "Buy Only", "Sell Only"), state="readonly", width=12)
        restr_combo.pack(side=tk.LEFT, padx=5)

        ttk.Separator(control_row_frame, orient='vertical').pack(side=tk.LEFT, padx=(10, 5), fill='y', ipady=20)

        # 2025-07-04: Replaced Checkbutton with a Combobox for directional bias modes
        ttk.Label(control_row_frame, text="Directional Bias:").pack(side=tk.LEFT, padx=5)
        bias_modes = ['No Directional Bias', 'Negative Directional Bias', 'Positive Directional Bias']
        bias_combo = ttk.Combobox(control_row_frame, textvariable=self.app_state.directional_bias_mode_var, values=bias_modes, state="readonly", width=25)
        bias_combo.pack(side=tk.LEFT, padx=5)
        self.bias_label = ttk.Label(control_row_frame, textvariable=self.app_state.bias_display_var, font=("Arial", 9, "italic"))
        self.bias_label.pack(side=tk.LEFT, padx=5)

        ttk.Label(control_row_frame, text="Bias Threshold (%):").pack(side=tk.LEFT, padx=(10, 0))
        ttk.Entry(control_row_frame, textvariable=self.app_state.bias_threshold_var, width=5).pack(side=tk.LEFT, padx=5)
        ttk.Label(control_row_frame, text="Max Bias Threshold (%):").pack(side=tk.LEFT, padx=(10, 0))
        ttk.Entry(control_row_frame, textvariable=self.app_state.max_bias_threshold_var, width=5).pack(side=tk.LEFT, padx=5)

        # 2025-07-28: Added for directional bias source selection
        ttk.Label(control_row_frame, text="Bias Source:").pack(side=tk.LEFT, padx=(10, 0))
        bias_source_options = ["Open Trades", "Closed Positive"]
        bias_source_combo = ttk.Combobox(control_row_frame, textvariable=self.app_state.bias_source_var, values=bias_source_options, state="readonly", width=15)
        bias_source_combo.pack(side=tk.LEFT, padx=5)
        bias_source_combo.bind("<<ComboboxSelected>>", lambda e: self.trigger_manual_refresh(fetch_new=False))
        
        ttk.Label(control_row_frame, text="Pause Mode:").pack(side=tk.LEFT)
        pause_mode_values = [("No Pause", "no_pause"),("Manual Pause", "manual_pause"),("Buy Criteria Pause", "buy_criteria"),("Sell Criteria Pause", "sell_criteria")]
        self.pause_mode_combo = ttk.Combobox(control_row_frame, state="readonly", width=18)
        self.pause_mode_combo.pack(side=tk.LEFT, padx=5)
        self.pause_mode_combo['values'] = [v[0] for v in pause_mode_values]
        def on_pause_select(event):
            selected_display_name = self.pause_mode_combo.get()
            for display, value in pause_mode_values:
                if display == selected_display_name: self.app_state.pause_mode_var.set(value); break
        self.pause_mode_combo.bind("<<ComboboxSelected>>", on_pause_select)
        self.app_state.pause_mode_var.trace_add("write", self._on_pause_mode_change)
        self.app_state.pause_mode_var.trace_add("write", self._update_pause_combo_display) # Bind to update display too

        self.auto_close_checkbutton = ttk.Checkbutton(control_row_frame, text="Auto-Close on Trigger", variable=self.app_state.pause_auto_close_var)
        self.auto_close_checkbutton.pack(side=tk.LEFT, padx=5)
        
        row1_sa=ttk.Frame(strat_auto_frame);row1_sa.pack(fill=tk.X,pady=1)
        ttk.Label(row1_sa,text="BuyOpenPos Lim (%):").pack(side=tk.LEFT);ttk.Entry(row1_sa,textvariable=self.app_state.buy_response_limit_var,width=4).pack(side=tk.LEFT,padx=(0,5));ttk.Label(row1_sa,text="SellOpenPos Lim (%):").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.sell_response_limit_var,width=4).pack(side=tk.LEFT,padx=(0,5));ttk.Label(row1_sa,text="Stop-Loss:").pack(side=tk.LEFT,padx=(5,0));sl_combo=ttk.Combobox(row1_sa,textvariable=self.app_state.stop_loss_var,values=constants.STOP_LOSS_VALUES,width=6);sl_combo.pack(side=tk.LEFT,padx=(0,5));ttk.Label(row1_sa,text="PT (S05+):").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.profit_target_var,width=5).pack(side=tk.LEFT,padx=(0,5));ttk.Label(row1_sa,text="Protect %:").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.protection_value_var,width=3).pack(side=tk.LEFT,padx=(0,5));ttk.Label(row1_sa,text="S05 ClsdThld:").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.s05_closed_trade_threshold_var,width=3).pack(side=tk.LEFT,padx=(0,5));ttk.Label(row1_sa,text="S06 MnDif:").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.s06_min_diff_var,width=5).pack(side=tk.LEFT,padx=(0,5));
        
        # --- NEW: Add S08 Threshold Entry ---
        # This uses the s07_pos_trade_threshold_var from PivotAppState, which is common for S07 and S08.
        ttk.Label(row1_sa,text="S07/8 Entry:").pack(side=tk.LEFT,padx=(5,0));self.s08_entry_threshold_entry=ttk.Entry(row1_sa,textvariable=self.app_state.s07_pos_trade_threshold_var,width=5);self.s08_entry_threshold_entry.pack(side=tk.LEFT,padx=(0,5))
        # --- End New ---
        # 2025-06-27: Added for S09
        ttk.Label(row1_sa,text="S09 Lookback:").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.s09_lookback_var,width=3).pack(side=tk.LEFT,padx=(0,5))
        ttk.Label(row1_sa,text="S061 Range:").pack(side=tk.LEFT,padx=(5,0));ttk.Entry(row1_sa,textvariable=self.app_state.s061_open_trade_range_var,width=3).pack(side=tk.LEFT,padx=(0,5))
        
        row2_sa=ttk.Frame(strat_auto_frame);row2_sa.pack(fill=tk.X,pady=1)
        ttk.Label(row2_sa,text="Strategy:").pack(side=tk.LEFT);strategy_options=["None"]+sorted(list(StrategyRegistry.keys()));strat_combo=ttk.Combobox(row2_sa,textvariable=self.app_state.selected_strategy_var,values=strategy_options,state="readonly",width=12);strat_combo.pack(side=tk.LEFT,padx=(0,5));strat_combo.bind("<<ComboboxSelected>>", self._on_strategy_change) # Added bind
        
        ttk.Label(row2_sa, text="Agent:").pack(side=tk.LEFT, padx=(5, 0))
        agent_combo = ttk.Combobox(row2_sa, textvariable=self.app_state.selected_agent_var,
                                   values=self.agent_manager.get_available_agents(),
                                   state="readonly", width=12)
        agent_combo.pack(side=tk.LEFT)
        agent_combo.bind("<<ComboboxSelected>>", self._on_agent_change) # Added bind

        # 2025-07-03: Added for Strategy00BS additional trade logic
        self.s00bs_additional_trade_frame = ttk.Frame(strat_auto_frame)
        ttk.Label(self.s00bs_additional_trade_frame, text="S00BS Add. Trade Qty:").pack(side=tk.LEFT)
        ttk.Entry(self.s00bs_additional_trade_frame, textvariable=self.app_state.max_added_trade_qty_var, width=8).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Label(self.s00bs_additional_trade_frame, text="Condition:").pack(side=tk.LEFT)
        s00bs_condition_combo = ttk.Combobox(self.s00bs_additional_trade_frame, textvariable=self.app_state.additional_trade_condition_var,
                                             values=constants.ADDITIONAL_TRADE_CONDITIONS, state="readonly", width=30)
        s00bs_condition_combo.pack(side=tk.LEFT, padx=(0, 5))
        
        # 2025-07-09: Added threshold entry for the 'Net Return > X' condition
        ttk.Label(self.s00bs_additional_trade_frame, text="Add Trade (X):").pack(side=tk.LEFT, padx=(5,0))
        ttk.Entry(self.s00bs_additional_trade_frame, textvariable=self.app_state.add_trade_threshold_var, width=5).pack(side=tk.LEFT)
        ttk.Label(self.s00bs_additional_trade_frame, text="Max Added Trades:").pack(side=tk.LEFT, padx=(5,0))
        ttk.Entry(self.s00bs_additional_trade_frame, textvariable=self.app_state.max_added_trades_count_var, width=6).pack(side=tk.LEFT)
        # 2025-07-28: Added "Close All at Target" checkbox for S00BS
        ttk.Checkbutton(self.s00bs_additional_trade_frame, text="Close All at Target", variable=self.app_state.s00bs_close_all_at_target_var).pack(side=tk.LEFT, padx=(10, 0))

        # 2025-07-14: Added for Strategy11
        self.s11_datetime_filter_frame = ttk.Frame(strat_auto_frame)
        ttk.Label(self.s11_datetime_filter_frame, text="S11 Filter Datetime (YYYY-MM-DD HH:MM:SS):").pack(side=tk.LEFT)
        ttk.Entry(self.s11_datetime_filter_frame, textvariable=self.app_state.s11_filter_datetime_var, width=25).pack(side=tk.LEFT, padx=(0, 5))
        # 2025-07-15: Add Update and Source buttons for S11
        ttk.Button(self.s11_datetime_filter_frame, text="Update", command=self._update_s11_datetime, width=8).pack(side=tk.LEFT)
        ttk.Button(self.s11_datetime_filter_frame, text="S11 Source", command=self._show_s11_source_data, width=10).pack(side=tk.LEFT, padx=5)

        ttk.Checkbutton(row2_sa,text="Auto Resp",variable=self.app_state.auto_responder_var).pack(side=tk.LEFT,padx=1);ttk.Checkbutton(row2_sa,text="SilentPrmt",variable=self.app_state.silent_prompts_var).pack(side=tk.LEFT,padx=1);ttk.Checkbutton(row2_sa,text="FlipCSV",variable=self.app_state.flip_trade_var).pack(side=tk.LEFT,padx=1);ttk.Checkbutton(row2_sa,text="RevExec",variable=self.app_state.reverse_trade_var).pack(side=tk.LEFT,padx=1);ttk.Label(row2_sa,text="CSV Rule:").pack(side=tk.LEFT,padx=(5,0));csv_rules=["no csv","gen csv","gen on positive net_return","gen on pos alt_net"];csv_rule_combo=ttk.Combobox(row2_sa,textvariable=self.app_state.csv_gen_rule_var,values=csv_rules,state="readonly",width=20);csv_rule_combo.pack(side=tk.LEFT,padx=(0,5));ttk.Checkbutton(row2_sa,text="Apply@SignalLvl",variable=self.app_state.apply_csv_rule_at_signal_level_var).pack(side=tk.LEFT,padx=1)
        ttk.Checkbutton(row2_sa, text="TestCSV", variable=self.app_state.send_csv_to_test_folder_var).pack(side=tk.LEFT, padx=1)
        ttk.Checkbutton(row2_sa,text="UseTrailSL",variable=self.app_state.use_trailing_stop_var).pack(side=tk.LEFT,padx=1);ttk.Checkbutton(row2_sa,text="Trade@AvgPx",variable=self.app_state.trade_at_avg_price_var).pack(side=tk.LEFT,padx=1);ttk.Label(row2_sa,text="AvgRange:").pack(side=tk.LEFT,padx=(0,0));ttk.Entry(row2_sa,textvariable=self.app_state.avg_tradeable_range_var,width=6).pack(side=tk.LEFT,padx=(0,5))

        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL); main_pane.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        stats_blocks_frame = ttk.Frame(main_pane, relief=tk.SOLID, borderwidth=1); main_pane.add(stats_blocks_frame, weight=2)
        self.blocks_container_canvas = tk.Canvas(stats_blocks_frame); self.blocks_container_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        blocks_scrollbar = ttk.Scrollbar(stats_blocks_frame, orient=tk.VERTICAL, command=self.blocks_container_canvas.yview); blocks_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.blocks_container_canvas.configure(yscrollcommand=blocks_scrollbar.set)
        self.blocks_scrollable_frame = ttk.Frame(self.blocks_container_canvas); self.blocks_container_canvas.create_window((0,0), window=self.blocks_scrollable_frame, anchor="nw"); self.blocks_scrollable_frame.bind("<Configure>", lambda e: self.blocks_container_canvas.configure(scrollregion=self.blocks_container_canvas.bbox("all")))
        product_trade_panel_frame = ttk.Frame(main_pane, relief=tk.SOLID, borderwidth=1, padding=5); main_pane.add(product_trade_panel_frame, weight=1)
        self._setup_product_trade_panel(product_trade_panel_frame)
        
        self._on_pause_mode_change() # Initialize the state of auto_close_checkbutton based on initial pause_mode_var
    
    def _load_initial_dropdown_values(self) -> None: # Renamed from _load_initial_dropdown_data for clarity
        # Fetch data once to populate initial dropdowns
        open_data, _ = self.manager.load_initial_data()
        source_df = open_data if open_data is not None and not open_data.empty else pd.DataFrame()
        
        if not source_df.empty:
            time_c = self.app_state.selected_time_column.get()
            if time_c in source_df.columns: source_df[time_c] = pd.to_datetime(source_df[time_c], errors="coerce")
            for col in ['linked', 'tradeable', 'target_profit', 'target_loss', 'model', 'product']:
                if col in source_df.columns:
                    # Ensure data is string, replace NaNs with 'N/A', strip whitespace
                    source_df[col] = source_df[col].astype(str).replace('nan', 'N/A').str.strip()
        
        # Populate product dropdown
        self._last_known_products = sorted([p for p in source_df["product"].astype(str).dropna().unique() if p and p != 'N/A']) if "product" in source_df.columns else []
        if self.manager.is_simulation_mode:
            if constants.DEFAULT_SELECTED_PRODUCT not in self._last_known_products:
                self._last_known_products.insert(0, constants.DEFAULT_SELECTED_PRODUCT)

        if not self._last_known_products:
            self._last_known_products = [constants.DEFAULT_SELECTED_PRODUCT]
        if self.product_dropdown: self.product_dropdown["values"] = self._last_known_products
        
        # Populate model dropdown
        self._last_known_models = ["All"] + sorted([m for m in source_df["model"].astype(str).dropna().unique() if m and m != 'N/A']) if "model" in source_df.columns else ["All"]
        if self.model_dropdown: self.model_dropdown["values"] = self._last_known_models
        
        # Populate linked dropdown
        self._last_known_linked_vals = ["All"] + sorted([l for l in source_df["linked"].astype(str).dropna().unique() if l and l != 'N/A']) if "linked" in source_df.columns else ["All"]
        if self.linked_dropdown: self.linked_dropdown["values"] = self._last_known_linked_vals
        
        # Populate target profit dropdown
        self._last_known_target_profits = ["All"] + sorted([tp for tp in source_df["target_profit"].astype(str).dropna().unique() if tp and tp != 'N/A']) if "target_profit" in source_df.columns else ["All"]
        if self.target_profit_dropdown: self.target_profit_dropdown["values"] = self._last_known_target_profits
        
        # Populate target loss dropdown
        self._last_known_target_losses = ["All"] + sorted([tl for tl in source_df["target_loss"].astype(str).dropna().unique() if tl and tl != 'N/A']) if "target_loss" in source_df.columns else ["All"]
        if self.target_loss_dropdown: self.target_loss_dropdown["values"] = self._last_known_target_losses
        
        # Set default selections if current selections are invalid or empty
        if (not self.app_state.selected_product.get() or self.app_state.selected_product.get() not in self._last_known_products) and self._last_known_products:
            self.app_state.selected_product.set(self._last_known_products[0])
        
        for combo, var, cache in [(self.model_dropdown, self.app_state.selected_model, self._last_known_models),
                                  (self.linked_dropdown, self.app_state.selected_linked, self._last_known_linked_vals),
                                  (self.target_profit_dropdown, self.app_state.pa_selected_target_profit, self._last_known_target_profits),
                                  (self.target_loss_dropdown, self.app_state.pa_selected_target_loss, self._last_known_target_losses)]:
            if combo and (var.get() not in cache or not var.get()) and cache:
                var.set(cache[0])
        
        # Initialize the pause mode combobox display
        self._update_pause_combo_display()

    def trigger_manual_refresh(self, fetch_new: bool = True) -> None:
        logger.info(f"Manual refresh triggered. Fetch new data: {fetch_new}")
        current_config = self.app_state.get_current_config_dict()
        # 2025-07-24: Send refresh request to worker thread
        self.worker_input_queue.put({
            "type": "refresh_data",
            "config": current_config,
            "fetch_new_data": fetch_new
        })
        # UI update will happen when worker signals completion via output queue

    def _update_ui_after_refresh(self) -> None:
        logger.debug("Updating UI elements after data refresh.")
        self.update_stats_display()
        self.update_product_trade_panel()
        self._update_bias_restriction()  # Add this call
        if self.history_graph_win and self.history_graph_win.winfo_exists(): self.update_history_graph_closed()
        if self.history_graph_open_win and self.history_graph_open_win.winfo_exists(): self.update_history_graph_open()
        if self.history_win and self.history_win.winfo_exists(): self.update_snapshot_history_window()
        if self.daily_net_return_win and self.daily_net_return_win.winfo_exists(): self.update_daily_net_return_graph()
        logger.debug("UI update after refresh complete.")

    def _start_ui_auto_refresh(self) -> None:
        # 2025-07-24: Modified to use worker thread
        def auto_refresh_job() -> None:
            # Check if the root window still exists before scheduling
            if not self.root.winfo_exists(): return
            try:
                rate = self.app_state.refresh_rate.get()
                # Ensure rate is positive, fallback to default if not
                rate = rate if rate > 0 else constants.DEFAULT_REFRESH_RATE_SECONDS
                logger.debug(f"Auto-refresh: Sending refresh request to worker. Interval: {rate}s")
                self.worker_input_queue.put({
                    "type": "refresh_data",
                    "config": self.app_state.get_current_config_dict(),
                    "fetch_new_data": True
                })
                # Schedule the next refresh
                self.root.after(rate * 1000, auto_refresh_job)
            except tk.TclError:
                logger.info("Auto-refresh TclError encountered, likely window destroyed. Stopping refresh.")
            except Exception as e:
                logger.error(f"Error in UI auto-refresh loop: {e}", exc_info=True)
                # Schedule retry after a delay if an error occurs
                self.root.after(30000, auto_refresh_job) # Retry after 30 seconds
        
        # Start the first auto-refresh job after an initial delay
        initial_delay_ms = self.app_state.refresh_rate.get() * 1000
        self.root.after(initial_delay_ms, auto_refresh_job)
        logger.info("UI auto-refresh loop started.")
        # 2025-07-24: Start checking worker output queue
        self._check_worker_output_queue()

    def update_stats_display(self) -> None:
        logger.debug("Updating stats display (left panel)...")
        if not self.blocks_scrollable_frame:
            logger.error("CRITICAL: blocks_scrollable_frame is None. Cannot update stats.")
            return
        
        # Clear existing widgets
        for widget in self._block_display_widgets:
            try: widget.destroy()
            except tk.TclError: pass # Widget might already be destroyed
        self._block_display_widgets.clear()
        
        # Clear the frame itself
        for child in list(self.blocks_scrollable_frame.winfo_children()):
            try: child.destroy()
            except tk.TclError: pass
        
        # 2025-07-27: Debugging data availability
        logger.debug(f"Processed open data shape: {self.manager.processed_open_data.shape if self.manager.processed_open_data is not None else 'None'}")
        logger.debug(f"Processed closed data shape: {self.manager.processed_closed_data.shape if self.manager.processed_closed_data is not None else 'None'}")

        # Check if there's any data to display
        no_open = (self.manager.processed_open_data is None or self.manager.processed_open_data.empty)
        no_closed = (self.manager.processed_closed_data is None or self.manager.processed_closed_data.empty)
        
        if no_open and no_closed:
            ttk.Label(self.blocks_scrollable_frame, text="No open or closed trade data for current filters.").pack(pady=10)
            if self.blocks_container_canvas: self.blocks_container_canvas.update_idletasks(); self.blocks_container_canvas.configure(scrollregion=self.blocks_container_canvas.bbox("all"))
        
        # Get current filtering and block settings
        time_col = self.app_state.selected_time_column.get()
        block_size = self.app_state.block_size.get()
        num_bl = self.app_state.num_blocks.get()
        ret_type = self.app_state.selected_return_type.get()
        
        # Validate block configuration
        if block_size <= 0 or num_bl <= 0:
            ttk.Label(self.blocks_scrollable_frame, text="Invalid block configuration (size/count must be > 0).").pack(pady=10)
            if self.blocks_container_canvas: self.blocks_container_canvas.update_idletasks(); self.blocks_container_canvas.configure(scrollregion=self.blocks_container_canvas.bbox("all"))
            return
        
        max_ts = self.manager.overall_max_ts # Timestamp of the latest data
        current_cfg = self.app_state.get_current_config_dict() # Get current settings for strategies

        # Generate BlockDisplayWidgets
        for i in range(num_bl):
            # Calculate time range for the current block
            b_end_dt = max_ts - pd.Timedelta(minutes=block_size * i)
            b_start_dt = max_ts - pd.Timedelta(minutes=block_size * (i + 1))
            b_end = pd.Timestamp(b_end_dt)
            b_start = pd.Timestamp(b_start_dt)
            
            open_df = pd.DataFrame()
            closed_df = pd.DataFrame()

            # Filter open data for the block
            if self.manager.processed_open_data is not None and not self.manager.processed_open_data.empty and time_col in self.manager.processed_open_data.columns and pd.api.types.is_datetime64_any_dtype(self.manager.processed_open_data[time_col]):
                try:
                    open_df = self.manager.processed_open_data[(self.manager.processed_open_data[time_col] >= b_start) & (self.manager.processed_open_data[time_col] < b_end)].copy()
                except Exception as e:
                    logger.error(f"Error filtering open_data for block {i}: {e}", exc_info=True)
            
            # Filter closed data for the block
            if self.manager.processed_closed_data is not None and not self.manager.processed_closed_data.empty and time_col in self.manager.processed_closed_data.columns and pd.api.types.is_datetime64_any_dtype(self.manager.processed_closed_data[time_col]):
                try:
                    closed_df = self.manager.processed_closed_data[(self.manager.processed_closed_data[time_col] >= b_start) & (self.manager.processed_closed_data[time_col] < b_end)].copy()
                except Exception as e:
                    logger.error(f"Error filtering closed_data for block {i}: {e}", exc_info=True)
            
            # Combine open and closed data for latest price and statistics
            comb_df = pd.concat([open_df, closed_df], ignore_index=True)
            latest_p = utils.get_latest_price_from_df(comb_df, time_col, b_start, b_end)
            
            # Calculate average prices for each segment
            avg_bo = self.manager._calculate_avg_entry_price(open_df, "buy", current_cfg)
            avg_so = self.manager._calculate_avg_entry_price(open_df, "sell", current_cfg)
            avg_bc = self.manager._calculate_avg_entry_price(closed_df, "buy", current_cfg)
            avg_sc = self.manager._calculate_avg_entry_price(closed_df, "sell", current_cfg)
            
            range_s = f"{b_start_dt:%H:%M} - {b_end_dt:%H:%M}" # Display time range

            try:
                # Create a BlockDisplayWidget for each block
                logger.debug(f"Attempting to create BlockDisplayWidget for block {i}...")
                block_w = BlockDisplayWidget(
                    self.blocks_scrollable_frame, i, block_size, range_s, latest_p,
                    open_df, closed_df, avg_bo, avg_so, avg_bc, avg_sc, ret_type,
                    self.show_drill_down # Pass the drill-down handler
                )
                logger.debug(f"BlockDisplayWidget {i} created. Attempting to pack...")
                block_w.pack(fill=tk.X, padx=5, pady=3, anchor="nw")
                self._block_display_widgets.append(block_w)
                logger.debug(f"BlockDisplayWidget {i} packed. Total widgets: {len(self._block_display_widgets)}")
            except Exception as e:
                logger.error(f"Error creating BlockDisplayWidget for block {i}: {e}", exc_info=True)
        
        # Update scroll region after all widgets are packed
        if self.blocks_container_canvas:
            self.blocks_container_canvas.update_idletasks()
            self.blocks_container_canvas.configure(scrollregion=self.blocks_container_canvas.bbox("all"))
        
        logger.debug(f"Stats display updated. Created {len(self._block_display_widgets)} block widgets.")

    def update_product_trade_panel(self) -> None:
        logger.debug("Updating product trade panel...")
        if not self.product_ask_price_label:
            logger.warning("Product panel UI not initialized. Cannot update.")
            return
            
        sel_prod_raw = self.app_state.selected_product.get()
        sel_prod_filter = sel_prod_raw.lower() # For internal lookups
        sel_prod_display = sel_prod_raw.upper() if sel_prod_raw else "N/A" # For UI display
        
        # Update panel titles based on selected product
        if self.product_panel_title_label: self.product_panel_title_label.config(text=f"Trade - {sel_prod_display}")
        if self.active_product_trades_title_label: self.active_product_trades_title_label.config(text=f"Active {sel_prod_display} Trades")
        if self.total_product_panel_pnl_title_label: self.total_product_panel_pnl_title_label.config(text=f"Total {sel_prod_display} Panel Closed P/L:")
        if self.product_trade_history_title_label: self.product_trade_history_title_label.config(text=f"Trade History ({sel_prod_display} Panel)")
        
        # Get and display current forex prices
        prices = self.manager.get_current_forex_prices(sel_prod_filter)
        self.product_ask_price_label.config(text=utils.format_price(prices.get('ask')) if prices and prices.get('ask') is not None else "N/A")
        self.product_bid_price_label.config(text=utils.format_price(prices.get('bid')) if prices and prices.get('bid') is not None else "N/A")
        
        # Display total closed PnL for the selected product
        pnl_value = self.manager.total_closed_pnl_by_product.get(sel_prod_filter, 0.0)
        alt_pnl_value = self.manager.total_closed_alt_pnl_by_product.get(sel_prod_filter, 0.0)
        
        pnl_fg_color = "green" if pnl_value >= 0 else "red"
        self.product_total_closed_pnl_label.config(text=f"{pnl_value:.2f}", foreground=pnl_fg_color)
        
        alt_pnl_fg_color = "green" if alt_pnl_value >= 0 else "red"
        self.product_total_closed_alt_pnl_label.config(text=f"({alt_pnl_value:.2f})", foreground=alt_pnl_fg_color)

        # 2025-07-05: Modified to filter P/L summary for the current date only.
        c_summary = {}
        today_date = datetime.now().date()
        for entry in self.manager.session_closed_trade_history:
            try:
                # Check if the trade was opened today
                entry_date = datetime.strptime(entry['entry_time_str'], '%d/%m/%y %H:%M').date()
                if entry_date != today_date:
                    continue
            except (ValueError, TypeError):
                continue # Skip if date parsing fails

            if entry.get('product', '').lower() == sel_prod_filter:
                # Construct a code like 'B N C' (Buy, Not Flipped, CSV Generated)
                sig_code = f"{entry['signal_char']}{entry['is_flipped_char']}{entry['csv_generated_char']}"
                # Only count trades that generated a CSV ('C')
                if sig_code.strip().lower().endswith('c'):
                    if sig_code not in c_summary:
                        c_summary[sig_code] = [0.0, 0.0] # [Net PnL, Alt Net PnL]
                    try:
                        # Attempt to parse PnL values, handling potential errors
                        c_summary[sig_code][0] += float(str(entry['final_ret_str']).replace('(', '').replace(')', '').replace(',', ''))
                    except (ValueError, TypeError):
                        pass # Ignore if PnL string is invalid
                    try:
                        c_summary[sig_code][1] += float(str(entry['alt_ret_display_str']).replace('(', '').replace(')', '').replace(',', ''))
                    except (ValueError, TypeError):
                        pass # Ignore if Alt PnL string is invalid
        
        # Clear previous summary widgets
        if self.product_c_summary_frame:
            for widget in self.product_c_summary_frame.winfo_children():
                widget.destroy()

            # Display current summary data
            if c_summary:
                for k, v in sorted(c_summary.items()):
                    pnl_val, alt_pnl_val = v[0], v[1]
                    pnl_color = "green" if pnl_val >= 0 else "red"
                    alt_pnl_color = "green" if alt_pnl_val >= 0 else "red"
                    
                    group_frame = ttk.Frame(self.product_c_summary_frame)
                    group_frame.pack(side=tk.LEFT, padx=(0, 10))
                    
                    ttk.Label(group_frame, text=f"{k}", font=("Arial", 9)).pack(side=tk.LEFT, padx=(0, 3))
                    ttk.Label(group_frame, text=f"{int(pnl_val)}", font=("Arial", 9), foreground=pnl_color).pack(side=tk.LEFT, padx=(0, 3))
                    ttk.Label(group_frame, text=f"({int(alt_pnl_val)})", font=("Arial", 9), foreground=alt_pnl_color).pack(side=tk.LEFT)

        # --- Update Active Trades Display ---
        if self.product_active_trades_display_area:
            # Clear previous active trades
            for widget in self.product_active_trades_display_area.winfo_children(): widget.destroy()
            
            total_open_pnl = 0.0
            total_open_alt_pnl = 0.0

            # Get only active trades for the selected product
            active_trades = [t for t in self.manager.active_trades_list if t.get('product', '').lower() == sel_prod_filter]
            
            if not active_trades:
                # Display message if no active trades
                ttk.Label(self.product_active_trades_display_area, text=f"No active {sel_prod_display} trades.", font=("Arial", 9)).pack(pady=10)
            else:
                # Display each active trade
                for trade_info in active_trades:
                    row = ttk.Frame(self.product_active_trades_display_area)
                    row.pack(fill=tk.X, pady=1)
                    
                    entry_time_str = trade_info['entry_time'].strftime('%d/%m %H:%M')
                    signal_char = "B" if trade_info['type'] == 'buy' else "S"
                    is_flipped_char = 'F' if trade_info.get('is_flipped') == 'F' else 'N'
                    csv_char = 'C' if trade_info.get('csv_generated_on_open', False) else ''
                    quantity_str = utils.format_quantity_human(trade_info['quantity'])
                    entry_price_str = utils.format_price(trade_info['entry_price'])

                    # Combine core trade info into a single label for space efficiency
                    details_text = f"{entry_time_str} {signal_char}{is_flipped_char}{csv_char} {quantity_str} {trade_info['product'].upper()} @ {entry_price_str}"
                    ttk.Label(row, text=details_text, anchor="w", justify=tk.LEFT, font=("Arial", 8), wraplength=200).pack(side=tk.LEFT, padx=2, fill=tk.X, expand=True)
                    
                    # Frame for PnL and action buttons
                    right_frame = ttk.Frame(row)
                    right_frame.pack(side=tk.LEFT, padx=2)
                    
                    # Calculate and display PnL for this trade
                    current_pnl, alt_pnl = self.manager._calculate_trade_pnl(trade_info, prices)

                    if current_pnl is not None: total_open_pnl += current_pnl
                    if alt_pnl is not None: total_open_alt_pnl += alt_pnl
                    
                    pnl_str = utils.format_pnl(current_pnl, 2)
                    pnl_fg = "green" if current_pnl is not None and current_pnl >= 0 else "red"
                    ttk.Label(right_frame, text=pnl_str, anchor="w", font=("Arial", 8, "bold"), width=7, foreground=pnl_fg).pack(side=tk.LEFT)
                    
                    alt_pnl_str = f"({utils.format_pnl(alt_pnl, 2)})" if alt_pnl is not None else "(N/A)"
                    alt_pnl_fg = "green" if alt_pnl is not None and alt_pnl >= 0 else "red"
                    ttk.Label(right_frame, text=alt_pnl_str, anchor="w", font=("Arial", 8), width=8, foreground=alt_pnl_fg).pack(side=tk.LEFT, padx=(2, 0))
                    
                    # Display Trailing Stop Loss level if active
                    if trade_info.get('trailing_stop_active') and pd.notna(trade_info.get('current_trailing_stop_level')):
                        ttk.Label(right_frame, text=f"SL:{utils.format_pnl(trade_info['current_trailing_stop_level'], 2)}", anchor="w", font=("Arial", 8), width=7).pack(side=tk.LEFT, padx=(5, 0))
                    
                    # Button to manually close the trade
                    ttk.Button(right_frame, text="Close", command=lambda t=trade_info: self.execute_manual_close_trade(t), width=5).pack(side=tk.LEFT, padx=(5, 0))

            # Update total open PnL labels
            if self.total_open_pnl_label and self.total_open_alt_pnl_label:
                pnl_fg = "green" if total_open_pnl >= 0 else "red"
                self.total_open_pnl_label.config(text=f"{total_open_pnl:.2f}", foreground=pnl_fg)
                
                alt_pnl_fg = "green" if total_open_alt_pnl >= 0 else "red"
                self.total_open_alt_pnl_label.config(text=f"({total_open_alt_pnl:.2f})", foreground=alt_pnl_fg)

        # --- Update Trade History Display ---
        self._update_product_trade_history_display()
        
        # --- Re-evaluate enabled state of manual trade buttons ---
        self._update_manual_trade_button_states()
        
        logger.debug("Product trade panel updated.")


    def execute_manual_buy_trade(self) -> None:
        logger.info("Manual BUY button clicked.")
        current_cfg = self.app_state.get_current_config_dict()
        prod = current_cfg.get('selected_product', "").lower()
        if not prod:
            messagebox.showerror("Error", "No product selected.", parent=self.root)
            logger.error("Manual BUY: No product selected.")
            return
        
        log_dets = {'strategy': 'Manual', 'event': 'manual_buy_button_ui'}
        if self.manager.execute_automated_buy_trade(config=current_cfg, triggered_by="manual_buy_button_ui", entry_log_details=log_dets):
            self.update_product_trade_panel() # Refresh panel to show new trade/state
            logger.info("Manual BUY executed successfully.")
        else:
            logger.warning("Manual BUY failed or was blocked.")

    def execute_manual_sell_trade(self) -> None:
        logger.info("Manual SELL button clicked.")
        current_cfg = self.app_state.get_current_config_dict()
        prod = current_cfg.get('selected_product', "").lower()
        if not prod:
            messagebox.showerror("Error", "No product selected.", parent=self.root)
            logger.error("Manual SELL: No product selected.")
            return
        
        log_dets = {'strategy': 'Manual', 'event': 'manual_sell_button_ui'}
        if self.manager.execute_automated_sell_trade(config=current_cfg, triggered_by="manual_sell_button_ui", entry_log_details=log_dets):
            self.update_product_trade_panel() # Refresh panel
            logger.info("Manual SELL executed successfully.")
        else:
            logger.warning("Manual SELL failed or was blocked.")

    def execute_manual_close_trade(self, trade_to_close: TradeData) -> None:
        sel_prod_disp = self.app_state.selected_product.get().upper()
        logger.info(f"Manual CLOSE for trade ID {trade_to_close.get('app_trade_id')} for {sel_prod_disp}")
        current_cfg = self.app_state.get_current_config_dict()
        # Log details for manual close
        log_dets = {'reason': 'ManualPanelClose', 'strategy_at_close': 'Manual', 'variables': {}}
        
        if self.manager.execute_close_trade(trade_to_close=trade_to_close, config=current_cfg, close_log_details=log_dets):
            self.update_product_trade_panel() # Refresh panel to reflect closure
            logger.info(f"Manual CLOSE for trade {trade_to_close.get('app_trade_id')} successful.")
        else:
            logger.warning(f"Failed to execute manual close for trade {trade_to_close.get('app_trade_id')}")
            messagebox.showwarning("Close Failed", "Could not close trade. Already closed?", parent=self.root)
            # Refresh panel even on failure to ensure UI state is consistent (e.g., removing a trade that might have failed to close but is no longer active)
            self.update_product_trade_panel()

    def clear_all_product_trades_confirmed(self) -> None:
        """Asks for user confirmation before clearing all trades."""
        if messagebox.askyesno("Clear All Trades", "Are you sure you want to clear ALL active trades and reset P/L for ALL products?\nThis action cannot be undone.", parent=self.root):
            self.manager.clear_all_trades_data()
            # 2025-07-06: Clear the tksheet widget
            if self.product_trade_history_sheet:
                self.product_trade_history_sheet.set_sheet_data(data=[[]])
            self.update_product_trade_panel()
            logger.info("All active trades cleared and P/L history reset.")

    def _update_product_trade_history_display(self) -> None:
        """Updates the tksheet widget with the trade history for the selected product."""
        # 2025-07-06: Rewritten to populate the new tksheet.Sheet widget
        if not self.product_trade_history_sheet:
            logger.warning("Product history sheet widget is not initialized.")
            return

        sel_prod_filter = self.app_state.selected_product.get().lower()
        all_history = self.manager.get_session_trade_history()
        product_specific_history = [e for e in all_history if e.get('product', '').lower() == sel_prod_filter]

        if not product_specific_history:
            self.product_trade_history_sheet.set_sheet_data(data=[[]], reset_col_positions=True, reset_row_positions=True)
            self.product_trade_history_sheet.set_header_data([])
            logger.debug(f"Product trade history for '{sel_prod_filter}' is empty.")
            return

        # Prepare data for the sheet
        headers = list(product_specific_history[0].keys())
        data = [[entry.get(h, '') for h in headers] for entry in product_specific_history]

        # Populate the sheet
        self.product_trade_history_sheet.set_header_data(headers)
        self.product_trade_history_sheet.set_sheet_data(data, reset_col_positions=True, reset_row_positions=True)
        # Safe resize wrapper
        try:
            self.product_trade_history_sheet.auto_resize_columns()
        except AttributeError:
            try:
                self.product_trade_history_sheet.autosize_columns()
            except AttributeError:
                pass
        logger.debug(f"Product trade history for '{sel_prod_filter}' updated with {len(product_specific_history)} entries.")

    def _show_trade_history_summary(self) -> None:
        """
        2025-07-06: New method to calculate and display a summary of the trade history
        for the selected product in a new tksheet window.
        """
        sel_prod_filter = self.app_state.selected_product.get().lower()
        all_history = self.manager.get_session_trade_history()
        product_history = [e for e in all_history if e.get('product', '').lower() == sel_prod_filter]

        if not product_history:
            messagebox.showinfo("No History", f"No trade history available for {sel_prod_filter.upper()}.")
            return

        # --- Calculation Logic ---
        total_trades = len(product_history)
        buy_trades = [t for t in product_history if t.get('signal_char', '').startswith('B')]
        sell_trades = [t for t in product_history if t.get('signal_char', '').startswith('S')]
        buy_c_trades = [t for t in buy_trades if 'C' in t.get('csv_generated_char', '')]
        sell_c_trades = [t for t in sell_trades if 'C' in t.get('csv_generated_char', '')]

        def parse_ret(val_str): # Helper to safely parse P&L strings
            try:
                return float(str(val_str).replace('(', '-').replace(')', ''))
            except (ValueError, TypeError):
                return 0.0

        def get_summary_for_list(trade_list):
            count = len(trade_list)
            profit_count = sum(1 for t in trade_list if parse_ret(t.get('final_ret_str')) > 0)
            net_return = sum(parse_ret(t.get('final_ret_str')) for t in trade_list)
            alt_net_return = sum(parse_ret(t.get('alt_ret_display_str')) for t in trade_list)
            return count, profit_count, net_return, alt_net_return

        buy_count, buy_profit_count, buy_net, buy_alt_net = get_summary_for_list(buy_trades)
        sell_count, sell_profit_count, sell_net, sell_alt_net = get_summary_for_list(sell_trades)
        buy_c_count, buy_c_profit_count, buy_c_net, buy_c_alt_net = get_summary_for_list(buy_c_trades)
        sell_c_count, sell_c_profit_count, sell_c_net, sell_c_alt_net = get_summary_for_list(sell_c_trades)

        # Average age calculation
        total_buy_age = pd.Timedelta(0)
        for t in buy_trades:
            try:
                entry = datetime.strptime(t['entry_time_str'], '%d/%m/%y %H:%M')
                exit_str = f"{entry.strftime('%d/%m/%y')} {t['exit_time_str']}"
                exit = datetime.strptime(exit_str, '%d/%m/%y %H:%M')
                total_buy_age += (exit - entry)
            except (ValueError, TypeError): continue
        avg_buy_age = total_buy_age / buy_count if buy_count > 0 else pd.Timedelta(0)

        total_sell_age = pd.Timedelta(0)
        for t in sell_trades:
            try:
                entry = datetime.strptime(t['entry_time_str'], '%d/%m/%y %H:%M')
                exit_str = f"{entry.strftime('%d/%m/%y')} {t['exit_time_str']}"
                exit = datetime.strptime(exit_str, '%d/%m/%y %H:%M')
                total_sell_age += (exit - entry)
            except (ValueError, TypeError): continue
        avg_sell_age = total_sell_age / sell_count if sell_count > 0 else pd.Timedelta(0)

        # --- Display Window ---
        summary_win = tk.Toplevel(self.root)
        summary_win.title(f"{sel_prod_filter.upper()} History Summary")
        summary_win.geometry("600x450")

        sheet = tksheet.Sheet(summary_win)
        sheet.pack(fill="both", expand=True, padx=10, pady=10)

        headers = ["Metric", "Value"]
        data = [
            ["Total Trades", total_trades],
            ["", ""], # Spacer
            ["Buy Trades", f"{buy_count}"],
            ["  - Profit Count", f"{buy_profit_count}"],
            ["  - Net Return", f"{buy_net:.2f}"],
            ["  - Alt Net Return", f"{buy_alt_net:.2f}"],
            ["", ""], # Spacer
            ["Sell Trades", f"{sell_count}"],
            ["  - Profit Count", f"{sell_profit_count}"],
            ["  - Net Return", f"{sell_net:.2f}"],
            ["  - Alt Net Return", f"{sell_alt_net:.2f}"],
            ["", ""], # Spacer
            ["Buy 'C' Trades", f"{buy_c_count}"],
            ["  - Profit Count", f"{buy_c_profit_count}"],
            ["  - Net Return", f"{buy_c_net:.2f}"],
            ["  - Alt Net Return", f"{buy_c_alt_net:.2f}"],
            ["", ""], # Spacer
            ["Sell 'C' Trades", f"{sell_c_count}"],
            ["  - Profit Count", f"{sell_c_profit_count}"],
            ["  - Net Return", f"{sell_c_net:.2f}"],
            ["  - Alt Net Return", f"{sell_c_alt_net:.2f}"],
            ["", ""], # Spacer
            ["Avg. Buy Trade Age", str(avg_buy_age).split('.')[0]],
            ["Avg. Sell Trade Age", str(avg_sell_age).split('.')[0]]
        ]

        sheet.set_sheet_data(data, reset_col_positions=True, reset_row_positions=True)
        sheet.set_header_data(headers)
        # 2025-07-14: Removed readonly setting to make sheet editable.
        # sheet.readonly(True)
        # Safe resize wrapper
        try:
            sheet.auto_resize_columns()
        except AttributeError:
            try:
                sheet.autosize_columns()
            except AttributeError:
                pass

    # 2025-07-23: Added for transcript feature
    def _show_transcript_window(self):
        """Opens the floating log window, creating it if necessary."""
        if self.transcript_window is None or not self.transcript_window.winfo_exists():
            self.transcript_window = FloatingLogWindow(self.root, self.transcript_handler)
        else:
            self.transcript_window.lift()

    def show_drill_down(self, df: pd.DataFrame, title: str):
        """Opens a new window to display detailed data from a drill-down."""
        DrillDownWindow(self.root, df, title)
    
    def _show_launch_instance_dialog(self) -> None:
        """Opens the dialog to configure and launch a new TradePanel instance."""
        # Get current settings to pre-fill the dialog
        current_product = self.app_state.selected_product.get()
        current_strategy = self.app_state.selected_strategy_var.get()
        stop_loss = self.app_state.stop_loss_var.get()
        profit_target = self.app_state.profit_target_var.get()
        
        # Determine if the parent instance is in simulation mode
        parent_is_simulation = self.manager.is_simulation_mode

        current_config_for_dialog = {
            'product': current_product,
            'strategy': current_strategy if current_strategy != 'None' else '', # Pass empty if 'None'
            'stop_loss': stop_loss,
            'profit_target': profit_target,
            'simulation': parent_is_simulation
        }
        
        # Get available options for dropdowns
        all_products = self._last_known_products or [current_product] # Use last known or current
        all_strategies = ["None"] + sorted(list(StrategyRegistry.keys())) # Add "None" option

        # Open the dialog
        LaunchInstanceDialog(self.root, current_config_for_dialog, all_products, all_strategies, self._launch_new_instance)

    def _launch_new_instance(self, config: Dict[str, Any]) -> None:
        """Launches a new TradePanel instance based on the provided configuration."""
        # 2025-07-07: This method now handles both manual and auto-launches and constructs commands safely.
        python_executable = sys.executable # Get the path to the current Python interpreter
        
        # Base command to run the main script
        command = [python_executable, "-m", "tradepanel.main"]

        # Add arguments based on user's dialog selections
        if config.get("mode"):
            command.extend(["--mode", config['mode'].lower()])
        if config.get("product"):
            command.extend(["--product", config['product']])
        if config.get("strategy") and config["strategy"] != "None":
            command.extend(["--strategy", config['strategy']])
        if config.get("stop_loss"):
            command.extend(["--stop-loss", config['stop_loss']])
        if config.get("profit_target"):
            command.extend(["--profit-target", config['profit_target']])
        
        # Add advanced options to the command
        if config.get("auto_responder"):
            command.append("--auto-responder")
        if config.get("csv_rule"):
            command.extend(["--csv-rule", config["csv_rule"]])
        if config.get("apply_csv_rule_at_signal_level"):
            command.append("--apply-csv-at-signal-level")

        if config.get("simulation", True):
            command.append("--simulation")
        else:
            # Confirmation for LIVE mode launch
            if not messagebox.askyesno("Confirm LIVE Launch", "You are about to launch a new LIVE instance.\nThis will use real funds if not configured otherwise.\n\nAre you absolutely sure?", parent=self.root):
                logger.warning("User aborted LIVE instance launch from dialog.")
                return
            logger.warning("User confirmed and is spawning a LIVE instance from the GUI!")

        logger.info(f"Spawning new instance with command: {' '.join(command)}")
        try:
            # Use subprocess.Popen to start the new instance without blocking the current GUI
            subprocess.Popen(command)
            logger.info("Successfully launched new instance process.")
        except Exception as e:
            logger.error(f"Failed to launch new instance: {e}", exc_info=True)
            messagebox.showerror("Launch Error", f"Could not launch new instance:\n{e}", parent=self.root)

    def show_strategy_details(self):
        """Opens a dialog to show the definition JSON for the currently selected strategy."""
        strat_name = self.app_state.selected_strategy_var.get()
        if not strat_name or strat_name == "None":
            messagebox.showinfo("Strategy Details", "No strategy selected.", parent=self.root)
            return

        json_str = _STRATEGY_DEFINITIONS.get(strat_name, f"Definition for '{strat_name}' not found.")
        
        win = tk.Toplevel(self.root)
        win.title(f"Details: {strat_name}")
        win.geometry("700x600")
        
        tf = ttk.Frame(win, padding=10)
        tf.pack(fill=tk.BOTH, expand=True)
        
        txt = tk.Text(tf, wrap=tk.WORD, font=("Courier New", 9), relief=tk.SOLID, bd=1)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        sb = ttk.Scrollbar(tf, orient=tk.VERTICAL, command=txt.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        txt.config(yscrollcommand=sb.set)
        txt.insert(tk.END, json_str)
        txt.config(state=tk.DISABLED) # Make the text read-only

    def show_snapshot_history(self):
        """Opens a window displaying the history of captured snapshots using tksheet."""
        snaps = self.manager.snapshot_system.get_all_snapshots()
        if not snaps:
            messagebox.showinfo("History", "No snapshot history available.", parent=self.root)
            return

        if self.history_win and self.history_win.winfo_exists():
            self.history_win.lift()
            return

        self.history_win = tk.Toplevel(self.root)
        self.history_win.title("Snapshot History")
        self.history_win.geometry("1200x450")

        main_fr = ttk.Frame(self.history_win)
        main_fr.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Use tksheet.Sheet instead of ttk.Treeview
        self.history_sheet = tksheet.Sheet(main_fr)
        self.history_sheet.pack(fill=tk.BOTH, expand=True)
        # 2025-07-14: Removed readonly setting to make sheet editable.
        # self.history_sheet.readonly(True)

        button_fr = ttk.Frame(main_fr)
        button_fr.pack(fill=tk.X, pady=(5,0))
        ttk.Button(button_fr, text="Export to CSV", command=self._export_snapshot_history).pack(side=tk.RIGHT)

        self.update_snapshot_history_window()
        self.history_win.protocol("WM_DELETE_WINDOW", self._on_snapshot_history_close)

    def _export_snapshot_history(self):
        """Exports the current snapshot history to a CSV file."""
        snaps = self.manager.snapshot_system.get_all_snapshots()
        if not snaps:
            messagebox.showwarning("No Data", "There is no snapshot data to export.", parent=self.history_win)
            return

        try:
            df = pd.DataFrame(snaps)
            from tkinter import filedialog
            file_path = filedialog.asksaveasfilename(
                parent=self.history_win,
                title="Save Snapshot History As",
                defaultextension=".csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])

            if not file_path:
                self.logger.info("Snapshot history export cancelled by user.")
                return

            df.to_csv(file_path, index=False)
            self.logger.info(f"Snapshot history exported to: {file_path}")
            messagebox.showinfo("Export Successful", f"Snapshot history successfully exported to:\n{file_path}", parent=self.history_win)

        except Exception as e:
            self.logger.error(f"Failed to export snapshot history: {e}", exc_info=True)
            messagebox.showerror("Export Error", f"An error occurred during export:\n{e}", parent=self.history_win)

    def update_snapshot_history_window(self):
        """Updates the tksheet widget with the latest snapshot data."""
        if not self.history_sheet or not self.history_win or not self.history_win.winfo_exists():
            return

        snaps = self.manager.snapshot_system.get_all_snapshots()
        if not snaps:
            self.history_sheet.set_sheet_data(data=[[]])
            self.history_sheet.set_header_data([])
            return

        headers = list(snaps[0].keys())
        data = [[s.get(h, '') for h in headers] for s in reversed(snaps)]

        self.history_sheet.set_header_data(headers)
        self.history_sheet.set_sheet_data(data)
        # Safe resize wrapper
        try:
            self.history_sheet.auto_resize_columns()
        except AttributeError:
            try:
                self.history_sheet.autosize_columns()
            except AttributeError:
                pass

    def _on_snapshot_history_close(self):
        """Handles the closing of the snapshot history window."""
        if self.history_win:
            self.history_win.destroy()
            self.history_win = None
            self.history_sheet = None
    
    def show_history_graph_closed(self):
        """Opens a window displaying a graph of closed trade statistics over time."""
        # Check if there's any data to plot
        if self.manager.processed_closed_data is None or self.manager.processed_closed_data.empty:
            messagebox.showinfo("No Data", "No closed trades data available to graph.", parent=self.root)
            return
        
        # If graph window is already open, bring it to front
        if self.history_graph_win and self.history_graph_win.winfo_exists():
            self.history_graph_win.lift()
            return
        
        # Create the graph window and figure
        self.history_graph_win = tk.Toplevel(self.root)
        self.history_graph_win.title("Hist Graph (Closed Trades)")
        # Create figure and axes for plotting
        self.history_graph_fig, self.history_graph_ax_left = plt.subplots(figsize=(12, 6))
        self.history_graph_ax_right = self.history_graph_ax_left.twinx() # Secondary Y-axis for prices
        self.history_graph_canvas = FigureCanvasTkAgg(self.history_graph_fig, master=self.history_graph_win)
        self.history_graph_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # Handle window close event
        self.history_graph_win.protocol("WM_DELETE_WINDOW", self._on_history_graph_closed_close)
        self.update_history_graph_closed() # Initial plot update
        
    def update_history_graph_closed(self):
        """Updates the closed trades graph with current data."""
        # Ensure all necessary components are initialized
        if not all([self.history_graph_win, self.history_graph_fig, self.history_graph_ax_left, self.history_graph_ax_right, self.history_graph_canvas]):
            return
        
        # Check for data again
        if self.manager.processed_closed_data is None or self.manager.processed_closed_data.empty:
            self.history_graph_canvas.draw() # Draw an empty plot if no data
            return
            
        df = self.manager.processed_closed_data.copy()
        tc, rc = self.app_state.selected_time_column.get(), self.app_state.selected_return_type.get()
        
        # Check for required columns
        if not all(c in df.columns for c in [tc, 'signal', rc, 'latest_price']):
            logger.warning("Missing required columns for closed trades graph. Cannot plot.")
            return
        
        # Data preprocessing for plotting
        df[tc] = pd.to_datetime(df[tc], errors='coerce')
        df[rc] = pd.to_numeric(df[rc], errors='coerce').fillna(0)
        df['latest_price'] = pd.to_numeric(df['latest_price'], errors='coerce')
        df = df.dropna(subset=[tc, 'signal', rc]) # Remove rows with critical missing data
        
        # Graph settings (block size and number of blocks)
        bs, nb = constants.HISTORY_GRAPH_CLOSED_BLOCK_SIZE_MIN, constants.HISTORY_GRAPH_CLOSED_NUM_BLOCKS
        lp, pb, ps = [], [], [] # Lists to store Latest Price, Positive Buy Trades, Positive Sell Trades per block
        mts = self.manager.overall_max_ts # Timestamp of latest data
        
        # Process data into blocks
        for i in range(nb):
            # Calculate time range for the current block
            b_end_dt = mts - pd.Timedelta(minutes=bs * i)
            b_start_dt = mts - pd.Timedelta(minutes=bs * (i + 1))
            
            # Filter data for the current block
            df_block = df[(df[tc] >= pd.Timestamp(b_start_dt)) & (df[tc] < pd.Timestamp(b_end_dt))]
            
            # Extract latest price for the block
            lp_val = pd.to_numeric(df_block['latest_price'].dropna().iloc[-1], errors='coerce') if not df_block['latest_price'].dropna().empty else None
            lp.append(lp_val)
            
            # Count positive trades in the block
            pb.append(len(df_block[(df_block["signal"] == "buy") & (df_block[rc] > 0)]))
            ps.append(len(df_block[(df_block["signal"] == "sell") & (df_block[rc] > 0)]))
        
        # Reverse lists to display blocks chronologically (oldest first)
        xp = list(range(nb)) # X-axis positions
        bl = [f"{mts - pd.Timedelta(minutes=bs * (i + 1)):%H:%M}-{mts - pd.Timedelta(minutes=bs * i):%H:%M}" for i in range(nb)] # Block time labels
        bl.reverse(); lp.reverse(); pb.reverse(); ps.reverse()
        
        # Plotting
        axl, axr = self.history_graph_ax_left, self.history_graph_ax_right
        axl.cla(); axr.cla() # Clear previous plots
        
        axl.set_xlabel(f"{nb}x{bs}min Blocks")
        axl.set_ylabel("Positive Trades Count")
        axl.grid(True)
        axr.set_ylabel("Latest Price")
        
        # Plot positive buy and sell trades
        axl.plot(xp, pb, c="blue", label="Pos Buy Trades", marker='o', ms=3)
        axl.plot(xp, ps, c="red", label="Pos Sell Trades", marker='x', ms=4)
        # Plot latest price
        axr.plot(xp, lp, c="black", label="Latest Price", marker='.', ms=3, lw=2)
        
        # Configure X-axis tick labels for readability
        tick_indices = xp[::max(1, len(xp) // 15)] # Show about 15 ticks max
        tick_labels = [bl[i] for i in tick_indices]
        axl.set_xticks(tick_indices)
        axl.set_xticklabels(tick_labels, rotation=45, ha="right", fontsize=8)
        
        # Combine legends from both axes
        ll, la = axl.get_legend_handles_labels()
        lr, lar = axr.get_legend_handles_labels()
        axr.legend(ll + lr, la + lar, loc="best")
        
        self.history_graph_fig.tight_layout() # Adjust layout to prevent labels overlapping
        self.history_graph_canvas.draw() # Redraw the canvas
    
    def _on_history_graph_closed_close(self):
        """Handles the closing of the closed trades graph window."""
        if self.history_graph_win:
            self.history_graph_win.destroy()
            self.history_graph_win = None
            self.history_graph_fig = None
            self.history_graph_ax_left = None
            self.history_graph_ax_right = None
            self.history_graph_canvas = None
    
    def show_history_graph_open(self):
        """Opens a window displaying a graph of open trade snapshots over time."""
        # Get latest snapshots, limited by constant
        snaps = self.manager.snapshot_system.get_latest_snapshots(constants.MAX_SNAPSHOTS_IN_HISTORY_GRAPH_OPEN)
        if not snaps:
            messagebox.showinfo("No Data", "No snapshot data available to graph.", parent=self.root)
            return
        
        # If graph window is already open, bring it to front
        if self.history_graph_open_win and self.history_graph_open_win.winfo_exists():
            self.history_graph_open_win.lift()
            return
        
        # Create the graph window and figure
        self.history_graph_open_win = tk.Toplevel(self.root)
        self.history_graph_open_win.title("Hist Graph (Open Snaps)")
        self.history_graph_open_fig, self.history_graph_open_ax_left = plt.subplots(figsize=(12, 6))
        self.history_graph_open_ax_right = self.history_graph_open_ax_left.twinx() # Secondary Y-axis
        self.history_graph_open_canvas = FigureCanvasTkAgg(self.history_graph_open_fig, master=self.history_graph_open_win)
        self.history_graph_open_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # Handle window close event
        self.history_graph_open_win.protocol("WM_DELETE_WINDOW", self._on_history_graph_open_close)
        self.update_history_graph_open() # Initial plot
    
    def update_history_graph_open(self):
        """Updates the open trade snapshots graph."""
        # Ensure components are initialized
        if not all([self.history_graph_open_win, self.history_graph_open_fig, self.history_graph_open_ax_left, self.history_graph_open_ax_right, self.history_graph_open_canvas]):
            return
        
        snaps = self.manager.snapshot_system.get_latest_snapshots(constants.MAX_SNAPSHOTS_IN_HISTORY_GRAPH_OPEN)
        if not snaps:
            self.history_graph_open_canvas.draw() # Draw empty plot if no data
            return
            
        # Prepare data for plotting
        xl, bop, sop, lp = [], [], [], [] # X-labels, Buy Open Pos Trades, Sell Open Pos Trades, Latest Price
        for s in snaps:
            tr = s.get("Time_Range", "")
            lbl = tr # Default label is the full time range string
            try:
                # Attempt to parse and simplify the time range label if possible
                if "(" in tr and "-" in tr:
                    lbl = f"{tr.split('(')[0].strip()} {tr.split('-')[1].replace(')','').strip()}" # e.g., "10:05 - 10:10"
            except Exception:
                pass # Keep original label if parsing fails
            xl.append(lbl)
            
            # Get numeric data, defaulting to 0 or None if not found/invalid
            bop.append(pd.to_numeric(s.get("Buy_Open_Positive_Trades", 0)))
            sop.append(pd.to_numeric(s.get("Sell_Open_Positive_Trades", 0)))
            lp.append(pd.to_numeric(s.get("Latest_Price")))
        
        xp = list(range(len(xl))) # X-axis positions
        axl, axr = self.history_graph_open_ax_left, self.history_graph_open_ax_right
        axl.cla(); axr.cla() # Clear previous plots
        
        axl.set_xlabel("Snapshot Time")
        axl.set_ylabel("Positive Open Trades")
        axl.grid(True)
        axr.set_ylabel("Latest Price")
        
        # Plotting data
        axl.plot(xp, bop, c="blue", label="BuyOpenPos", marker='o', ms=3)
        axl.plot(xp, sop, c="red", label="SellOpenPos", marker='x', ms=4)
        axr.plot(xp, lp, c="black", label="LatestPx", marker='.', ms=3, lw=2)
        
        # Configure X-axis ticks for readability
        tick_indices = xp[::max(1, len(xp) // 15)] # Show about 15 ticks max
        tick_labels = [xl[i] for i in tick_indices]
        axl.set_xticks(tick_indices)
        axl.set_xticklabels(tick_labels, rotation=45, ha="right", fontsize=8)
        
        # Combine legends
        ll, la = axl.get_legend_handles_labels()
        lr, lar = axr.get_legend_handles_labels()
        axr.legend(ll + lr, la + lar, loc="best")
        
        self.history_graph_open_fig.tight_layout() # Adjust layout
        self.history_graph_open_canvas.draw() # Redraw canvas
        
    def _on_history_graph_open_close(self):
        """Handles the closing of the open trades graph window."""
        if self.history_graph_open_win:
            self.history_graph_open_win.destroy()
            self.history_graph_open_win = None
            self.history_graph_open_fig = None
            self.history_graph_open_ax_left = None
            self.history_graph_open_ax_right = None
            self.history_graph_open_canvas = None

    # 2025-07-24: New method to check the worker thread's output queue
    def _check_worker_output_queue(self) -> None:
        try:
            while True:
                message = self.worker_output_queue.get_nowait()
                if message == "refresh_complete":
                    # 2025-07-27: Ensure data is ready before updating UI
                    if self.manager.processed_open_data is not None and \
                       not self.manager.processed_open_data.empty and \
                       self.manager.processed_closed_data is not None and \
                       not self.manager.processed_closed_data.empty:
                        logger.debug("Worker signaled refresh complete and data is available. Updating UI.")
                        self._update_ui_after_refresh()
                    else:
                        logger.debug("Worker signaled refresh complete, but data is not yet available or empty. Skipping UI update for now.")
                # Add more message types here if needed for other worker communications
        except queue.Empty:
            pass # No messages in queue
        except Exception as e:
            logger.error(f"Error checking worker output queue: {e}", exc_info=True)
        finally:
            self.root.after(100, self._check_worker_output_queue) # Check again after 100ms

    def show_daily_net_return_graph(self):
        """Opens a window displaying a graph of daily net returns by product."""
        # If window exists, bring to front
        if self.daily_net_return_win and self.daily_net_return_win.winfo_exists():
            self.daily_net_return_win.lift()
            return
        
        # Create window and figure
        self.daily_net_return_win = tk.Toplevel(self.root)
        self.daily_net_return_win.title("Daily Net Return by Product")
        self.daily_net_return_win.geometry("800x500")
        self.daily_net_return_fig, self.daily_net_return_ax = plt.subplots(figsize=(8, 4))
        self.daily_net_return_canvas = FigureCanvasTkAgg(self.daily_net_return_fig, master=self.daily_net_return_win)
        self.daily_net_return_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # Handle window close
        self.daily_net_return_win.protocol("WM_DELETE_WINDOW", self._on_daily_net_return_close)
        self.update_daily_net_return_graph() # Initial plot
    
    def update_daily_net_return_graph(self):
        """Updates the daily net return graph."""
        # Ensure components are initialized
        if not all([self.daily_net_return_win, self.daily_net_return_fig, self.daily_net_return_ax, self.daily_net_return_canvas]):
            return
        
        logger.debug("Updating daily net graph...")
        ax = self.daily_net_return_ax
        ax.cla() # Clear previous plot
        ax.set_xlabel("Time")
        ax.set_ylabel("Cumulative Net Return")
        ax.grid(True)
        
        # Fetch data from the API endpoint for alternative net group analysis
        df = api.fetch_data_from_api(constants.ENDPOINT_ALT_NET_GROUP)
        
        if df is None or df.empty:
            ax.text(0.5, 0.5, "Error: No data or failed to fetch data.", ha='center', va='center', transform=ax.transAxes, color="red" if df is None else "black")
            self.daily_net_return_canvas.draw()
            return
            
        try:
            # Data preprocessing
            df['update_time'] = pd.to_datetime(df['update_time'], errors='coerce')
            df['net_return'] = pd.to_numeric(df['net_return'], errors='coerce')
            df['product'] = df['product'].astype(str).str.lower()
            df['signal'] = df['signal'].astype(str).str.lower()
            df = df.dropna(subset=['update_time', 'net_return', 'product', 'signal']) # Remove critical NaNs
            
            prod_f = self.app_state.selected_product.get().lower() # Get selected product from UI
            
            if not prod_f:
                ax.text(0.5, 0.5, "Please select a product.", ha='center', va='center', transform=ax.transAxes)
            else:
                # Filter data for the selected product
                df_p = df[df['product'] == prod_f]
                
                if df_p.empty:
                    ax.text(0.5, 0.5, f"No data found for product '{prod_f}'.", ha='center', va='center', transform=ax.transAxes)
                else:
                    # Resample and calculate cumulative returns for Buy and Sell signals separately
                    # Resample at 15-minute intervals and sum returns for each interval
                    df_b = df_p[df_p['signal'] == 'buy'].set_index('update_time')['net_return'].resample('15min').sum().cumsum()
                    df_s = df_p[df_p['signal'] == 'sell'].set_index('update_time')['net_return'].resample('15min').sum().cumsum()
                    
                    # Plot Buy cumulative returns
                    if not df_b.empty:
                        ax.plot(df_b.index, df_b.values, label=f'{prod_f.upper()} Buy', marker='o', linestyle='-', c='blue', ms=4)
                    # Plot Sell cumulative returns
                    if not df_s.empty:
                        ax.plot(df_s.index, df_s.values, label=f'{prod_f.upper()} Sell', marker='x', linestyle='--', c='red', ms=4)
                    
                    # Add legend if any data was plotted
                    if not df_b.empty or not df_s.empty:
                        ax.legend()
            
            self.daily_net_return_fig.tight_layout() # Adjust layout
            self.daily_net_return_canvas.draw() # Redraw canvas
            logger.debug("Daily net return graph updated.")
            
        except Exception as e:
            logger.error(f"Error updating daily net return graph: {e}", exc_info=True)
            ax.cla() # Clear axes on error
            ax.text(0.5, 0.5, f"Error plotting data:\n{e}", ha='center', va='center', transform=ax.transAxes, color='red')
            self.daily_net_return_canvas.draw()
    
    def _on_daily_net_return_close(self):
        """Handles the closing of the daily net return graph window."""
        if self.daily_net_return_win:
            self.daily_net_return_win.destroy()
            self.daily_net_return_win = None
            self.daily_net_return_fig = None
            self.daily_net_return_ax = None
            self.daily_net_return_canvas = None
    
    def show_pos_buy_sell_count_screen(self):
        """Opens a screen showing the latest positive buy/sell counts from snapshots."""
        # If window exists, bring to front
        if self.pos_buy_sell_count_win and self.pos_buy_sell_count_win.winfo_exists():
            self.pos_buy_sell_count_win.lift()
            return
        
        # Create window and treeview
        self.pos_buy_sell_count_win = tk.Toplevel(self.root)
        self.pos_buy_sell_count_win.title("Positive Buy/Sell Counts (Snapshot Log)")
        self.pos_buy_sell_count_win.geometry("900x500")
        
        tree = ttk.Treeview(self.pos_buy_sell_count_win, show="headings")
        vsb = ttk.Scrollbar(self.pos_buy_sell_count_win, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(self.pos_buy_sell_count_win, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        hsb.pack(side=tk.BOTTOM, fill=tk.X)
        tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=(5,0))
        
        status = tk.StringVar(value="Loading...") # Status label
        ttk.Label(self.pos_buy_sell_count_win, textvariable=status, anchor='w').pack(fill=tk.X, padx=10, pady=(2,5))
        
        # Function to fetch and display data, with auto-refresh
        def fetch_and_display_counts():
            # Check if the window is still valid
            if not self.pos_buy_sell_count_win or not self.pos_buy_sell_count_win.winfo_exists():
                # If window is gone, cancel any pending refresh
                if self._pos_buy_sell_count_after_id:
                    try: self.root.after_cancel(self._pos_buy_sell_count_after_id)
                    except Exception: pass # Ignore if it's already cancelled or invalid
                    self._pos_buy_sell_count_after_id = None
                return
            
            status.set("Fetching data...") # Update status
            # Fetch data from the snapshot log endpoint
            df = api.fetch_data_from_api(constants.ENDPOINT_POS_BUY_SELL_COUNT)
            
            # Clear previous data in the treeview
            for i in tree.get_children(): tree.delete(i)
            
            if df is None or df.empty:
                status.set("No data or error fetching data.")
            else:
                # Display only the top N rows (e.g., 50) for manageability
                disp_df = df.head(50)
                tree["columns"] = list(disp_df.columns) # Set column headers
                
                # Configure column widths
                for cn in disp_df.columns:
                    tree.heading(cn, text=cn)
                    # Estimate column width based on header and content
                    col_width = tkFont.Font().measure(str(cn)) + 20 # Header width + padding
                    try:
                        # Limit string length for measurement to avoid excessive width
                        max_content_width = max(tkFont.Font().measure(str(v)[:50]) for v in disp_df[cn].astype(str) if pd.notna(v))
                        col_width = max(col_width, max_content_width)
                    except Exception:
                        pass # Use header width if data measurement fails
                    tree.column(cn, width=max(col_width, 50), minwidth=50, anchor="w", stretch=tk.NO)
                
                # Populate treeview with data
                for _, row_data in disp_df.iterrows():
                    tree.insert("", "end", values=[str(row_data.get(c, '')) for c in disp_df.columns])
                
                status.set(f"Showing top {len(disp_df)} rows. Updated: {datetime.now():%H:%M:%S}")
            
            # Schedule the next refresh if the window is still valid
            if self.pos_buy_sell_count_win and self.pos_buy_sell_count_win.winfo_exists():
                self._pos_buy_sell_count_after_id = self.root.after(5000, fetch_and_display_counts) # Refresh every 5 seconds
        
        fetch_and_display_counts() # Initial data fetch and display
        self.pos_buy_sell_count_win.protocol("WM_DELETE_WINDOW", self._on_pos_buy_sell_count_close) # Handle window close event

    def _on_pos_buy_sell_count_close(self):
        """Handles the closing of the positive buy/sell counts window and cancels pending refreshes."""
        if self._pos_buy_sell_count_after_id:
            try: self.root.after_cancel(self._pos_buy_sell_count_after_id) # Cancel scheduled refresh
            except Exception: pass
            self._pos_buy_sell_count_after_id = None
        if self.pos_buy_sell_count_win:
            self.pos_buy_sell_count_win.destroy()
            self.pos_buy_sell_count_win = None

    def export_history(self) -> None:
        """Handles the user request to export the session's trade history to CSV."""
        logger.info("Export history button clicked.")
        exported_path = self.manager.export_session_history_to_csv()
        if exported_path:
            messagebox.showinfo("Export Successful", f"Trade history exported successfully to:\n{exported_path}", parent=self.root)
        else:
            messagebox.showwarning("Export Failed", "Could not export trade history. It might be empty or an error occurred.", parent=self.root)

    def _update_manual_trade_button_states(self) -> None:
        """Updates the enabled/disabled state of the manual BUY/SELL buttons."""
        try:
            # Get current configuration and states
            current_cfg = self.app_state.get_current_config_dict()
            sel_prod_filter = self.app_state.selected_product.get().lower()
            
            # Get trade limits and current open positions
            qty_str = self.app_state.product_trade_quantity_var.get()
            max_qty_str = self.app_state.product_max_total_quantity_var.get()
            qty = float(qty_str) if qty_str else 0.0
            max_q = float(max_qty_str) if max_qty_str else float(constants.DEFAULT_MAX_GBP_TRADE_QTY) # Use default if max qty is invalid
            
            # Calculate currently open buy/sell quantities for the selected product
            open_buy_qty = sum(t['quantity'] for t in self.manager.active_trades_list if t.get('type') == 'buy' and t.get('product', '').lower() == sel_prod_filter)
            open_sell_qty = sum(t['quantity'] for t in self.manager.active_trades_list if t.get('type') == 'sell' and t.get('product', '').lower() == sel_prod_filter)
            
            # Determine if BUY or SELL actions are allowed based on limits and restrictions
            can_buy = (qty > 0 and open_buy_qty + qty <= max_q)
            can_sell = (qty > 0 and open_sell_qty + qty <= max_q) # CORRECTED TYPO: Changed open_open_sell_qty to open_sell_qty
            
            restriction = self.app_state.trade_restriction_var.get()
            if restriction == "Sell Only":
                can_buy = False
            elif restriction == "Buy Only":
                can_sell = False
            
            # Check for global pause states
            is_manually_paused = self.app_state.pause_mode_var.get() == 'manual_pause'
            is_system_paused = self.manager._is_system_paused # Accessing protected member, but necessary for UI state
            is_globally_paused = is_manually_paused or is_system_paused
            
            if is_globally_paused:
                can_buy = False
                can_sell = False
            
            # Update button states
            if self.product_buy_button: self.product_buy_button.config(state=tk.NORMAL if can_buy else tk.DISABLED)
            if self.product_sell_button: self.product_sell_button.config(state=tk.NORMAL if can_sell else tk.DISABLED)

        except (ValueError, TypeError) as e:
            # Disable buttons if quantities or limits are invalid
            logger.warning(f"Could not update manual trade button states due to invalid input: {e}")
            if self.product_buy_button: self.product_buy_button.config(state=tk.DISABLED)
            if self.product_sell_button: self.product_sell_button.config(state=tk.DISABLED)
        except Exception as e:
            logger.error(f"An unexpected error occurred updating manual trade button states: {e}", exc_info=True)
            if self.product_buy_button: self.product_buy_button.config(state=tk.DISABLED)
            if self.product_sell_button: self.product_sell_button.config(state=tk.DISABLED)


    def run(self) -> None:
        """Starts the Tkinter main event loop."""
        self.root.mainloop()

    # 2025-07-15: Added for S11 UI controls
    def _update_s11_datetime(self) -> None:
        """Updates the S11 datetime filter to the current time and posts it to the API."""
        now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.app_state.s11_filter_datetime_var.set(now_str)
        self.logger.info(f"S11 datetime updated to: {now_str}")
        # Post the update to the backend
        success = self.manager.api_client.post_config_update(config_name="strategy11", config_value=now_str)
        if success:
            self.logger.info("Successfully posted S11 config update to API.")
        else:
            messagebox.showerror("API Error", "Failed to post S11 configuration update to the API.", parent=self.root)

    def _show_s11_source_data(self) -> None:
        """Fetches and displays the S11 source data in a new tksheet window."""
        try:
            df = self.manager.api_client.fetch_trade_summary_log(s11_restricted=True)
        except Exception as e:
            messagebox.showerror("API Error", f"Failed to fetch S11 source data:\n{e}", parent=self.root)
            return

        if df.empty:
            messagebox.showinfo("No Data", "No data returned from the S11 source endpoint.", parent=self.root)
            return

        win = tk.Toplevel(self.root)
        win.title("Strategy 11/11P Source Data")
        win.geometry("900x600")
        sheet = tksheet.Sheet(win)
        sheet.pack(fill="both", expand=True, padx=10, pady=10)

        # Sort data by CurrentDateTime descending
        if 'CurrentDateTime' in df.columns:
            df['CurrentDateTime'] = pd.to_datetime(df['CurrentDateTime'])
            df = df.sort_values(by='CurrentDateTime', ascending=False)

        headers = list(df.columns)
        data = [list(row) for row in df.itertuples(index=False, name=None)]

        sheet.set_sheet_data(data, reset_col_positions=True, reset_row_positions=True)
        sheet.set_header_data(headers)
        sheet.auto_resize_columns()