# FILE: tradepanel/main.py

import tkinter as tk
import argparse
import logging
import logging.config
import os
import sys
import time
from typing import Dict, Any, Optional # 2025-07-28: Added Optional
import traceback # 2025-07-28: Added for detailed exception logging
import json # 2025-07-28: Added for detailed exception logging

from tradepanel.trade_engine import TradeManager, ActionEngine

# 2025-07-28: Global reference for TradeManager to be accessible by exception hook
_global_trade_manager: Optional['TradeManager'] = None

from tradepanel import constants
from tradepanel.api import APIClient
from tradepanel.patterns import PatternAnalyzer
from tradepanel.snapshots import DataSnapshots
from tradepanel.strategies.base import UIProxyInterface
# Importing the 'strategies' package itself triggers the loading of all strategies via their decorators.
# No explicit imports of individual strategy files are needed here if they are correctly registered.
from tradepanel.strategies import * 
from tradepanel.ui.main_window import PivotApp, PivotAppState
from tradepanel.agents import AgentManager
# 2025-07-23: Added for transcript feature
from tradepanel.floating_log import setup_tradeflow_logger, UILogHandler

class NoOpUIProxy(UIProxyInterface):
    """
    A 'dummy' UI proxy that allows the TradeManager to run without a real UI.
    It has no-op methods for UI interactions and holds a config dictionary for headless runs.
    """
    def __init__(self, initial_config: Dict[str, Any]):
        self._config = initial_config
        self.logger = logging.getLogger(__name__ + ".NoOpUIProxy")
        self.logger.info("NoOpUIProxy initialized with initial config.")

    def request_user_confirmation(self, title: str, message: str) -> bool:
        """Suppresses user confirmation requests in headless mode."""
        self.logger.info(f"Headless confirmation request suppressed: '{title}' - Returning False.")
        return False # Always return False, as no user is present

    def get_current_config_as_dict(self) -> Dict[str, Any]:
        """Returns the current configuration managed by this proxy."""
        self.logger.debug("Returning current headless config.")
        return self._config

    def set_config_value(self, config_key: str, value: Any) -> None:
        """Updates a configuration value managed by this proxy."""
        if config_key in self._config:
            self._config[config_key] = value
            self.logger.debug(f"Headless config updated: '{config_key}' = '{value}'")
        else:
            self.logger.warning(f"Attempted to set unknown headless config key: '{config_key}'")

    def update_product_trade_panel(self) -> None:
        """No-op method for headless mode, as there's no UI to update."""
        pass


def custom_exception_handler(exc_type, exc_value, exc_traceback):
    """Custom exception handler to log detailed information before crashing."""
    logger.critical(f"UNHANDLED EXCEPTION: {exc_type.__name__}: {exc_value}")
    logger.critical(f"Traceback:\n{''.join(traceback.format_exception(exc_type, exc_value, exc_traceback))}")

    global _global_trade_manager
    if _global_trade_manager:
        logger.critical("--- TradeManager State at Crash ---")
        try:
            logger.critical(f"  Active Trades Count: {len(_global_trade_manager.active_trades_list)}")
        except Exception as e:
            logger.critical(f"  Could not get active trades count: {e}")
        try:
            # Use default=str to handle non-serializable objects like datetime
            logger.critical(f"  Current Config: {json.dumps(_global_trade_manager.current_run_config, indent=2, default=str)}")
        except Exception as e:
            logger.critical(f"  Could not get current config: {e}")
        try:
            logger.critical(f"  Last Processed Open Data Shape: {_global_trade_manager.processed_open_data.shape if _global_trade_manager.processed_open_data is not None else 'None'}")
        except Exception as e:
            logger.critical(f"  Could not get processed open data shape: {e}")
        try:
            logger.critical(f"  Last Processed Closed Data Shape: {_global_trade_manager.processed_closed_data.shape if _global_trade_manager.processed_closed_data is not None else 'None'}")
        except Exception as e:
            logger.critical(f"  Could not get processed closed data shape: {e}")
        logger.critical("------------------------------------")
    else:
        logger.critical("TradeManager instance not available for state dump.")

    # Call the default exception handler to ensure the program still terminates and prints to stderr
    sys.__excepthook__(exc_type, exc_value, exc_traceback)


def start_gui_instance(args: argparse.Namespace):
    global _global_trade_manager # 2025-07-28: Moved global declaration to top of function
    """Initializes and runs the full GUI application."""
    logger.info(f"Starting GUI instance for app '{args.app_name_prefix}'...")
    
    # 2025-07-23: Setup transcript logger
    transcript_handler = setup_tradeflow_logger()

    root = tk.Tk()
    app_state = PivotAppState() # Holds all Tkinter variables for UI state
    
    # Set initial values from command-line arguments if provided
    if args.product: app_state.selected_product.set(args.product)
    if args.strategy: app_state.selected_strategy_var.set(args.strategy)
    if args.agent: app_state.selected_agent_var.set(args.agent)
    
    if args.simulation:
        app_state.simulation_mode_display_text.set(" - SIMULATION")
        logger.info("Starting in SIMULATION mode.")
    else:
        app_state.simulation_mode_display_text.set(" - LIVE")
        logger.warning("Starting in LIVE mode. Be cautious with real capital.")
        
    # Apply command-line overrides for risk parameters
    if args.stop_loss is not None:
        app_state.stop_loss_var.set(args.stop_loss)
        logger.info(f"Overriding Stop Loss with command-line value: {args.stop_loss}")
        
    if args.profit_target is not None:
        app_state.profit_target_var.set(args.profit_target)
        logger.info(f"Overriding Profit Target with command-line value: {args.profit_target}")

    # 2025-07-07: Apply advanced headless/spawning options
    if args.daily_target is not None:
        app_state.daily_target_pnl_type_var.set(args.daily_target) # This assumes the target value itself is passed, the type is defaulted.
    if args.directional_bias is not None:
        app_state.directional_bias_mode_var.set(args.directional_bias)
    if args.s00bs_condition is not None:
        app_state.additional_trade_condition_var.set(args.s00bs_condition)
    if args.no_test_csv:
        app_state.send_csv_to_test_folder_var.set(False)

    # Initialize core components
    api_client = APIClient(is_simulation_mode=args.simulation)
    data_snapshots = DataSnapshots(api_client=api_client)
    pattern_analyzer = PatternAnalyzer()
    action_engine = ActionEngine() # ActionEngine is now instantiated here, not passed from main

    # Initialize TradeManager with UI proxy and app state
    global _global_trade_manager # 2025-07-28: Make TradeManager instance globally accessible for exception hook
    manager = TradeManager(
        ui_proxy=None, # Placeholder, will be set by PivotApp
        app_state=app_state,
        api_client=api_client,
        data_snapshots=data_snapshots,
        pattern_analyzer=pattern_analyzer,
        action_engine=action_engine,
        is_simulation_mode=args.simulation,
        app_name_prefix=args.app_name_prefix
    )
    _global_trade_manager = manager

    # Initialize the main GUI application (PivotApp)
    # 2025-07-23: Pass the transcript handler to the UI
    app = PivotApp(root, app_state, manager, transcript_handler)
    # Now that app is created, set the ui_proxy on the manager
    manager.ui_proxy = app

    manager.start_background_tasks() # Start background threads (price fetching, etc.)
    
    # Handle window close event: stop background tasks before destroying root window
    # 2025-07-23: Also close the transcript handler
    def on_close():
        manager.stop_background_tasks()
        transcript_handler.close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    
    app.run() # Start the Tkinter event loop
    logger.info("GUI instance shut down.")


def start_headless_instance(args: argparse.Namespace):
    global _global_trade_manager # 2025-07-28: Moved global declaration to top of function
    """Initializes and runs the application in headless (no UI) mode."""
    logger.info(f"Starting HEADLESS instance for app '{args.app_name_prefix}'...")
    logger.info(f"Product: {args.product}, Strategy: {args.strategy}, Agent: {args.agent}, Simulation: {args.simulation}")

    # Headless mode requires product and strategy to be specified
    if not args.product or not args.strategy:
        logger.error("Headless mode requires both --product and --strategy arguments.")
        sys.exit(1)

    # Define initial configuration for the headless instance
    headless_config = {
        "selected_product": args.product,
        "selected_strategy_var": args.strategy,
        "selected_agent": args.agent or "None",
        "refresh_rate": constants.DEFAULT_REFRESH_RATE_SECONDS,
        "auto_responder_var": args.auto_responder,
        "silent_prompts_var": True, # Usually True for headless
        "is_paused_var": False,
        "pause_mode_var": 'manual',
        "stop_loss_var": str(args.stop_loss) if args.stop_loss is not None else str(constants.DEFAULT_STOP_LOSS),
        "profit_target_var": str(args.profit_target) if args.profit_target is not None else str(constants.DEFAULT_PROFIT_TARGET),
        "csv_gen_rule_var": args.csv_rule,
        "apply_csv_rule_at_signal_level": args.apply_csv_at_signal_level,
        # Sensible defaults for other params not exposed via CLI
        "s05_closed_trade_threshold_var": "28",
        "s06_min_diff_var": "1",
        "s07_pos_trade_threshold_var": str(constants.DEFAULT_S07_UI_THRESHOLD),
        "product_trade_quantity_var": str(constants.DEFAULT_MAX_GBP_TRADE_QTY),
        "product_trade_commission_var": str(constants.DEFAULT_GBP_COMMISSION),
        "product_max_total_quantity_var": str(constants.DEFAULT_MAX_GBP_TRADE_QTY),
        "reverse_trade_active": False,
        "flip_trade_csv_active": False,
        "trade_restriction_var": "All Trades",
        "use_trailing_stop_var": False,
        "trade_at_avg_price_var": False,
        "send_csv_to_test_folder_var": not args.no_test_csv,
        "pause_auto_close_var": False,
        "daily_target_pnl_type_var": args.daily_target or "net_return",
        "directional_bias_mode_var": args.directional_bias or "No Directional Bias",
        "additional_trade_condition_var": args.s00bs_condition or "None",
    }
    
    logger.info(f"Initial headless config: {headless_config}")
    
    # Use the NoOpUIProxy as the UI interface
    noop_ui_proxy = NoOpUIProxy(headless_config)
    
    # Initialize core components
    api_client = APIClient(is_simulation_mode=args.simulation)
    data_snapshots = DataSnapshots(api_client=api_client)
    pattern_analyzer = PatternAnalyzer()
    action_engine = ActionEngine()
    
    # Initialize TradeManager with the NoOpUIProxy
    global _global_trade_manager # 2025-07-28: Moved global declaration to top of function
    manager = TradeManager(
        ui_proxy=None, # Placeholder, will be set by PivotApp
        app_state=app_state,
        api_client=api_client,
        data_snapshots=data_snapshots,
        pattern_analyzer=pattern_analyzer,
        action_engine=action_engine,
        is_simulation_mode=args.simulation,
        app_name_prefix=args.app_name_prefix
    )
    _global_trade_manager = manager

    manager.start_background_tasks() # Start background tasks

    # Main loop for headless operation
    try:
        while True:
            logger.debug("Headless instance: starting data refresh cycle.")
            # Get the potentially updated configuration from the NoOpUIProxy
            current_cycle_config = noop_ui_proxy.get_current_config_as_dict()
            # Refresh data and execute strategy/agent logic
            manager.refresh_data_core(current_cycle_config, fetch_new_data=True)
            
            # Determine sleep interval from config, with a fallback
            refresh_interval = current_cycle_config.get("refresh_rate", constants.DEFAULT_REFRESH_RATE_SECONDS)
            # Ensure refresh interval is positive
            if refresh_interval <= 0: refresh_interval = constants.DEFAULT_REFRESH_RATE_SECONDS
            
            time.sleep(refresh_interval) # Sleep for the refresh interval
            
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received, shutting down headless instance...")
    except Exception as e:
        logger.error(f"An unexpected error occurred in the headless loop: {e}", exc_info=True)
    finally:
        manager.stop_background_tasks() # Ensure background tasks are stopped
        logger.info("Headless instance shut down.")


def main():
    """Parses command-line arguments and starts the appropriate application mode."""
    # 2025-07-28: Set custom exception hook at the very beginning of main execution
    sys.excepthook = custom_exception_handler

    parser = argparse.ArgumentParser(description="TradePanel Application Launcher")
    
    # Mode argument: gui or headless
    parser.add_argument("--mode", type=str, choices=["gui", "headless"], default="gui", help="The mode in which to run the application.")
    
    # Arguments for headless mode, and initial settings for GUI
    parser.add_argument("--product", type=str, help="The initial product to select (e.g., 'gbp'). Required for headless.")
    parser.add_argument("--strategy", type=str, help="The initial strategy to run (e.g., 'Strategy 01'). Required for headless.")
    parser.add_argument("--agent", type=str, help="The initial agent to run (e.g., 'Agent-0001'). Optional.")
    
    # Application identification prefix
    parser.add_argument("--app-name-prefix", type=str, default=constants.APP_NAME_PREFIX, help="A prefix for logging and identification of the instance.")
    
    # Simulation mode flag
    parser.add_argument(
        "--simulation",
        action='store_true', # This makes it a flag; if present, it's True.
        help="If set, runs the application in simulation mode. Defaults to LIVE if omitted."
    )
    
    # Risk parameter overrides
    parser.add_argument("--stop-loss", type=str, help="The Stop Loss value to use (e.g., '-100'). Overrides config.")
    parser.add_argument("--profit-target", type=str, help="The Profit Target value to use (e.g., '100'). Overrides config.")

    # 2025-07-07: Add advanced headless/spawning options
    parser.add_argument("--auto-responder", action='store_true', help="Enable auto-responder for headless mode.")
    parser.add_argument("--csv-rule", type=str, default="no csv", help="The CSV generation rule to use.")
    parser.add_argument("--apply-csv-at-signal-level", action='store_true', help="Apply CSV rule at the signal level.")
    parser.add_argument("--daily-target", type=str, help="The Daily Target PNL value.")
    parser.add_argument("--directional-bias", type=str, help="The Directional Bias mode.")
    parser.add_argument("--s00bs-condition", type=str, help="The S00BS additional trade condition.")
    parser.add_argument("--no-test-csv", action='store_true', help="Send CSVs to the main folder instead of the test folder.")
    
    args = parser.parse_args()

    # --- Logging Configuration ---
    # Attempt to load logging configuration from file
    log_config_path = os.path.join(os.path.dirname(__file__), 'logging.conf') # Look for logging.conf in the same directory as main.py
    if os.path.exists(log_config_path):
        try:
            logging.config.fileConfig(log_config_path, disable_existing_loggers=False)
            logger.info(f"Loaded logging configuration from: {log_config_path}")
        except Exception as e:
            logger.error(f"Failed to load logging configuration from {log_config_path}: {e}. Falling back to basic config.")
            # Fallback to basic config if file loading fails
            logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    else:
        # Basic configuration if logging.conf is not found
        logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        logger.warning(f"Logging configuration file not found at {log_config_path}. Using basic logging setup.")
    
    # --- Application Mode Dispatch ---
    if args.mode == "gui":
        start_gui_instance(args)
    elif args.mode == "headless":
        start_headless_instance(args)

if __name__ == "__main__":
    # Ensure the script can be run directly
    main()
