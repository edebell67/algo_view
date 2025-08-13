# FILE: tradepanel/constants.py

import os
# The import for Dict was missing here. It has now been added.
from typing import Final, Dict, List
import logging

VERSION: Final[str] = "64.3.10"  #2025-07-29: Fixed BlockDisplayWidget attributes
APP_NAME_PREFIX: Final[str] = "tradepanel"

# --- API Configuration ---
# Define ONLY the base URLs. The APIClient will add the simulation suffix.
API_BASE_URL: Final[str] = "http://127.0.0.1:8000/api"
SIM_DB_SUFFIX: Final[str] = "?db=tradedb_sim" # The suffix to be used by the client

# --- API Endpoints (Base paths only) ---
ENDPOINT_OPEN_TRADES: Final[str] = f"{API_BASE_URL}/vwcombined_trades_open"
ENDPOINT_CLOSED_TRADES: Final[str] = f"{API_BASE_URL}/vwcombined_trades_closed"
ENDPOINT_ALT_NET_GROUP: Final[str] = f"{API_BASE_URL}/vwalt_net_group"
ENDPOINT_POS_BUY_SELL_COUNT: Final[str] = f"{API_BASE_URL}/vw_103_TradeSnapshotLog"
ENDPOINT_FOREX_PRICES_APP: Final[str] = f"{API_BASE_URL}/vw_000_forex_prices"
ENDPOINT_TRADE_LIFECYCLE_SNAPSHOTS: Final[str] = f"{API_BASE_URL}/trade_lifecycle_snapshots"
# 2025-07-03: Added for daily target feature
ENDPOINT_DAILY_TARGET: Final[str] = f"{API_BASE_URL}/vw_997_daily_target"
# 2025-07-13: Added for Strategy10
ENDPOINT_TRADE_SUMMARY_LOG: Final[str] = f"{API_BASE_URL}/vw_104_TradeSummaryLog_120min"
# 2025-07-15: Added for Strategy11 and config updates
ENDPOINT_TRADE_SUMMARY_LOG_S11: Final[str] = f"{API_BASE_URL}/vw_104_TradeSummaryLog_120min_restricted"
ENDPOINT_CONFIG_UPDATE: Final[str] = f"{API_BASE_URL}/config_update"

# --- UI Defaults and Settings ---
DEFAULT_REFRESH_RATE_SECONDS: Final[int] = 30
DEFAULT_FOREX_PRICE_FETCH_INTERVAL_SECONDS: Final[int] = 2
DEFAULT_LIFECYCLE_SNAPSHOT_INTERVAL_SECONDS: Final[int] = 60
MAX_SNAPSHOTS_IN_HISTORY_GRAPH_OPEN: Final[int] = 100
HISTORY_GRAPH_CLOSED_BLOCK_SIZE_MIN: Final[int] = 5
HISTORY_GRAPH_CLOSED_NUM_BLOCKS: Final[int] = 100
DEFAULT_MAX_GBP_TRADE_QTY: Final[str] = "100000"
DEFAULT_GBP_COMMISSION: Final[str] = "20"
DEFAULT_S05_CLOSED_TRADE_THRESHOLD: Final[str] = "2"
DEFAULT_S06_MIN_DIFF: Final[str] = "1"
# --- This constant is reused for Strategy07 and Strategy08's entry threshold ---
DEFAULT_S07_UI_THRESHOLD: Final[str] = "28"
# 2025-07-18: Added for Strategy08R
S08R_PERCENT_DIFF_THRESHOLD: Final[int] = 90
# 2025-07-19: Added for Strategy08R range type UI selection
S08R_RANGE_TYPE_OPTIONS: Final[List[str]] = ["Breakout (1)", "Range (2)"]
DEFAULT_S08R_RANGE_TYPE: Final[str] = "Range (2)"

DEFAULT_S061_OPEN_TRADE_RANGE: Final[str] = "50" 
# 2025-07-03: Added for Strategy00BS additional trade logic
DEFAULT_MAX_ADDED_TRADE_QTY: Final[str] = "100000"
# 2025-07-09: Added threshold for S00BS 'Net Return > X' condition
DEFAULT_ADD_TRADE_THRESHOLD: Final[str] = "25"
DEFAULT_MAX_ADDED_TRADES_COUNT: Final[int] = 100
ADDITIONAL_TRADE_CONDITIONS: Final[List[str]] = ["None", "Open 'C' Trade Net Return > 0", "Total 'BNC'/'SNC' Net Return > 0", "Open Trade Net Return > X"] 
# 2025-06-27: Added S09 default lookback
DEFAULT_S09_LOOKBACK: Final[int] = 3
DEFAULT_AVG_TRADEABLE_RANGE: Final[str] = "0.0001"
DEFAULT_UI_BLOCK_SIZE_MINUTES: Final[int] = 120
DEFAULT_UI_NUM_BLOCKS: Final[int] = 2
DEFAULT_SELECTED_PRODUCT: Final[str] = "gbp"

# --- New UI Layout Constants ---
DEFAULT_ACTIVE_TRADES_ROW_WEIGHT: Final[int] = 1
DEFAULT_TRADE_HISTORY_ROW_WEIGHT: Final[int] = 3 # Make history 3x larger than active trades
DEFAULT_TRADE_HISTORY_HEIGHT_ROWS: Final[int] = 10 # Explicitly request 10 rows of height

# CSV Generation
CSV_TARGET_BASE_DIR: Final[str] = r"C:\Users\edebe\eds"
CSV_TARGET_SUBFOLDER: Final[str] = "trades_rt"
CSV_TEST_BASE_DIR: Final[str] = "trades_rt_test"

# Threading constants
THREAD_JOIN_TIMEOUT_SECONDS: Final[int] = 5 # Timeout for joining threads

# --- Logging Configuration ---
LOG_FILE_NAME: Final[str] = "tradepanel.log"
LOG_FILE_MAX_BYTES: Final[int] = 10 * 1024 * 1024 # 10 MB
LOG_FILE_BACKUP_COUNT: Final[int] = 5

# --- Risk Management Defaults ---
STOP_LOSS_VALUES: Final[list[str]] = ["-50", "-80", "-100", "-150", "-200", "-250", "None"]
DEFAULT_STOP_LOSS: Final[str] = "-100"
DEFAULT_PROFIT_TARGET: Final[str] = "100"
DEFAULT_PROTECTION_PERCENTAGE: Final[str] = "50" # For trailing stop loss protection

# --- Miscellaneous Constants ---
PRODUCT_DECIMAL_PLACES: Final[int] = 5 # For price formatting
PNL_DECIMAL_PLACES: Final[int] = 2 # For PnL formatting

# --- NEW CONSTANT FOR CONTROLLER.PY (as hinted in original analysis) ---
# Dictionary mapping strategy identifiers to their file paths.
# This can be dynamically populated if strategy loading becomes more complex.
STRATEGY_FILES: Final[Dict[str, str]] = {
    's00b': "strategies/s00b.py",
    's00s': "strategies/s00s.py",
    's01': "strategies/s01.py",
    's02': "strategies/s02.py",
    's03': "strategies/s03.py",
    's04': "strategies/s04.py",
    's05': "strategies/s05.py",
    's06': "strategies/s06.py",
    's062': "strategies/s06.py", # Assuming s06.py contains both S06 and S062
    's07': "strategies/s07.py",
    's08': "strategies/s08.py", # Added entry for the new Strategy08
    's09': "strategies/s09.py", # 2025-06-27: Added entry for the new Strategy09
    's061': "strategies/s061.py",
}