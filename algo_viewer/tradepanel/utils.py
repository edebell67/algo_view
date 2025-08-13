import os
import pandas as pd
from datetime import datetime
from typing import Optional, Any
import math

import re

def format_price(price: Optional[float], precision: int = 5) -> str:
    """Formats a price to a string with specified precision, or 'N/A'."""
    if price is not None and pd.notna(price):
        return f"{price:.{precision}f}"
    return "N/A"

def format_pnl(pnl: Optional[float], precision: int = 2) -> str:
    """Formats PnL to a string with specified precision, or 'N/A'."""
    if pnl is not None and pd.notna(pnl):
        return f"{pnl:.{precision}f}"
    return "N/A"

def format_quantity_human(quantity: float) -> str:
    """Formats quantity into a human-readable string (e.g., 10k, 500)."""
    if quantity >= 1000:
        return f"{quantity/1000:.0f}k"
    return f"{quantity:.0f}"



def parse_numeric_input(val: str,
                        default: float = 0.0,
                        *,
                        allow_negative: bool = True,
                        allow_percentage: bool = False) -> float:
    """
    Convert a string to float.

    • If allow_percentage=True and the string ends with “%”, convert “2.5%” ➜ 0.025.  
    • If allow_negative=False, negatives are forced to zero.
    • Returns `default` on any parse error.
    """
    try:
        s = str(val).strip()

        # handle percentages like "0.75%"  (only when caller opts-in)
        if allow_percentage and s.endswith('%'):
            s = s[:-1]           # drop the %
            return float(s) / 100.0

        num = float(s)
        if not allow_negative and num < 0:
            return 0.0
        return num
    except (TypeError, ValueError):
        return default



def parse_integer_input(value_str: str, default_value: int = 0, allow_negative: bool = True) -> int:
    """
    Safely parses a string to an int, returning a default if invalid.
    Args:
        value_str: The string to parse.
        default_value: The value to return on parsing error.
        allow_negative: If False, negative parsed values become default_value.
    Returns:
        The parsed int or the default value.
    """
    try:
        val = int(value_str)
        if not allow_negative and val < 0:
            return default_value
        return val
    except ValueError:
        return default_value

def get_latest_price_from_df(
    data: Optional[pd.DataFrame],
    time_column_name: str,
    start_time: pd.Timestamp,
    end_time: pd.Timestamp
) -> Optional[float]:
    """
    Extracts the latest price from a DataFrame within a given time range.
    Args:
        data: DataFrame possibly containing price data.
        time_column_name: Name of the datetime column to filter by.
        start_time: Start of the time window.
        end_time: End of the time window.
    Returns:
        The latest price as a float, or None if not found/error.
    """
    if data is None or data.empty or "latest_price" not in data.columns:
        return None
    if time_column_name not in data.columns:
        return None
    
    # Ensure time column is datetime
    if not pd.api.types.is_datetime64_any_dtype(data[time_column_name]):
        # This function should receive already processed data, but as a safeguard:
        try:
            data[time_column_name] = pd.to_datetime(data[time_column_name], errors="coerce")
        except Exception: # pylint: disable=broad-except
            return None 
        if not pd.api.types.is_datetime64_any_dtype(data[time_column_name]):
            return None

    # Filter data for the time range
    latest_data_in_range = data[
        (data[time_column_name] >= start_time) & (data[time_column_name] < end_time)
    ].copy()

    if not latest_data_in_range.empty:
        # Get the last price in the filtered data
        lp_val = pd.to_numeric(latest_data_in_range.iloc[-1]["latest_price"], errors='coerce')
        return lp_val if pd.notna(lp_val) else None
    return None

def sanitize_for_json(data: Any) -> Any:
    """Recursively sanitizes data for JSON serialization (handles NaN, Inf)."""
    if isinstance(data, dict):
        return {k: sanitize_for_json(v) for k, v in data.items()}
    if isinstance(data, list):
        return [sanitize_for_json(i) for i in data]
    if isinstance(data, float):
        if math.isnan(data) or math.isinf(data):
            return None
    if pd.isna(data): # Catches pandas NaT, etc.
        return None
    return data

def get_app_name_prefix(script_filename: Optional[str] = None) -> str:
    """Gets the application name prefix based on the script filename."""
    from . import constants # Local import to avoid circularity at module load time
    if script_filename:
        return os.path.splitext(os.path.basename(script_filename))[0]
    return constants.APP_NAME_PREFIX

