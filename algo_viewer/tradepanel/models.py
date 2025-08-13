# FILE: tradepanel/models.py
from typing import TypedDict, Optional, Any, Literal, List, Dict, Union
from datetime import datetime
import pandas as pd # For pd.Timestamp, though consider removing direct pandas dependency from models if possible

# --- Core Trade Data ---
class TradeData(TypedDict):
    """Represents an active or closed trade within the GBP panel."""
    id: int
    guid: str
    app_trade_id: int # Often a duplicate of 'id' for consistency or specific app use cases

    type: Literal["buy", "sell"]
    product: str # e.g., "gbp", "eurusd"
    entry_price: float
    quantity: float
    commission: float
    entry_time: datetime
    
    entry_log_details: Dict[str, Any] 

    trailing_stop_active: bool
    current_trailing_stop_level: Optional[float]
    peak_net_return_since_trailing_active: Optional[float]
    
    is_flipped: Literal['F', 'N']

    total_net_return_at_entry: Optional[float]
    total_alt_net_return_at_entry: Optional[float]

    exit_price: Optional[float]
    final_ret: Optional[float] # This is the Net P&L after commissions for a CLOSED trade
    alt_net_return_at_close: Optional[float] # Alternative P&L calculation at close for a CLOSED trade
    close_log_details: Optional[Dict[str, Any]]
    
    # Field used internally by TradeManager for CSV generation logic
    csv_generated_on_open: Optional[bool]


# --- Data Snapshots for Pattern Analysis ---
class SnapshotDataItem(TypedDict):
    """
    Represents a single data snapshot taken at a point in time for historical analysis.
    Field names match original script's casing for compatibility if data is persisted/compared.
    """
    Time_Range: str
    Buy_Open_Trade: Union[int, str]
    Buy_Open_Positive_Trades: Union[int, str]
    Buy_Open_Net_Return: float       # Aggregate monetary net return for open BUY trades
    Buy_Open_Alt_Net_Return: float   # Aggregate monetary alt net return for open BUY trades
    Buy_Closed_Trade: Union[int, str]
    Buy_Closed_Positive_Trades: Union[int, str]
    Sell_Open_Trade: Union[int, str]
    Sell_Open_Positive_Trades: Union[int, str]
    Sell_Open_Net_Return: float      # Aggregate monetary net return for open SELL trades
    Sell_Open_Alt_Net_Return: float  # Aggregate monetary alt net return for open SELL trades
    Sell_Closed_Trade: Union[int, str]
    Sell_Closed_Positive_Trades: Union[int, str]
    Latest_Price: Union[float, str]
    signal: Literal["B", "S", "N"]
    open_diff: int # 2025-07-16: Added for snapshot history
    percent_diff: int # 2025-07-18: Added for snapshot history
    historic_open_diff_capture: int # 2025-07-19: Added for S08R historical value tracking
    closed_pos_diff: int # 2025-07-28: Added for snapshot history


# --- Forex Price Information ---
class ForexPriceInfo(TypedDict):
    """Represents the latest bid/ask prices for a currency product."""
    bid: Optional[float]
    ask: Optional[float]
    timestamp: datetime # Changed from pd.Timestamp for consistency with other datetime objects


# --- Trade Lifecycle Events for Backend API ---
class TradeLifecycleEvent(TypedDict):
    """
    Structure for events sent to the trade_lifecycle_snapshots API endpoint.
    This is for backend logging and analysis.
    """
    session_id: str
    app_trade_id: Optional[int]
    guid: Optional[str]
    timestamp: str # ISO format datetime string of when the event occurred
    event_type: Literal["open", "close", "snapshot"]

    trade_type: Optional[Literal["buy", "sell"]]
    product: Optional[str]
    entry_price: Optional[float]
    quantity: Optional[float]
    commission: Optional[float]
    is_flipped: Optional[Literal['F', 'N']]
    
    trailing_stop_active: Optional[bool]
    current_trailing_stop_level: Optional[float]
    peak_net_return_since_trailing_active: Optional[float]
    
    is_active: Optional[bool]
    strategy_config: Optional[str]
    
    total_net_return_at_entry: Optional[float]
    total_alt_net_return_at_entry: Optional[float]
    
    current_price: Optional[float]
    current_pnl: Optional[float]   # For an open trade snapshot, this IS its net_return
    alt_pnl: Optional[float]       # For an open trade snapshot, this IS its alt_net_return
    
    close_reason: Optional[str]
    close_price: Optional[float]


# In tradepanel/models.py, add a new simple model for history:
class TradeHistoryLogEntry(TypedDict):
    entry_time_str: str
    exit_time_str: str
    product: str
    quantity_str: str
    signal_char: str
    is_flipped_char: str
    csv_generated_char: str
    entry_price_str: str
    exit_price_str_display: str
    exit_price_prefix: str
    final_ret_str: str
    alt_ret_display_str: str
    formatted_strategy_config: str