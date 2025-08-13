# FILE: tradepanel/snapshots.py
import pandas as pd # Optional: only if pd.notna or other pd functions are truly needed here
import logging
from typing import List, Dict, Any, Optional, Union

# 2025-07-19: Added constants import for S08R threshold
from . import constants
from .models import SnapshotDataItem # Ensure SnapshotDataItem is imported
from tradepanel.api import APIClient # Import APIClient, though may not be used if API calls are commented

logger = logging.getLogger(__name__)

class DataSnapshots:
    """Manages the capture and storage of trade data snapshots."""

    def __init__(self, api_client: APIClient):
        self.api_client = api_client # api_client might not be used if sending to API is commented out
        self.snapshots: List[SnapshotDataItem] = []
        logger.info("DataSnapshots initialized.")

    def add_snapshot_from_dict(self, snapshot_dict: Dict[str, Any]) -> None:
        """
        Adds a new snapshot (as a generic dict) to the internal list.
        Prefer using capture_snapshot which creates typed SnapshotDataItem.
        """
        try:
            # Basic check to see if it resembles SnapshotDataItem enough
            # A more robust check would involve checking for all required keys
            if isinstance(snapshot_dict, dict) and "Time_Range" in snapshot_dict: # Example key
                 self.snapshots.append(snapshot_dict) # type: ignore # Suppress if dict not exactly SnapshotDataItem yet
            else:
                logger.warning(f"Attempted to add an invalid dict to snapshots: {snapshot_dict}")
        except Exception as e:
            logger.error(f"Error appending generic dict to snapshots: {e}")

        logger.debug(f"Generic snapshot dict processed. Total snapshots: {len(self.snapshots)}")


    def capture_snapshot(
        self,
        time_range_str: str,
        latest_price: Optional[Union[float, str]], # Allow str for "N/A"
        summary_data: Dict[str, Any] # This dict comes from TradeManager presumably
    ) -> Optional[SnapshotDataItem]: # Return type is SnapshotDataItem
        """
        Captures a snapshot of trading data summary and stores it.
        Args:
            time_range_str: String describing the time range of the snapshot.
            latest_price: The latest price at the time of the snapshot.
            summary_data: A dictionary containing summary statistics for the snapshot period.
                          Expected to contain keys like:
                          "Buy Open Trade", "Buy Open Net Return", "Buy Open Alt Net Return", etc.
        Returns:
            The captured snapshot data as a SnapshotDataItem, or None if it doesn't meet filtering criteria.
        """
        # Construct the snapshot dictionary ensuring keys match SnapshotDataItem
        # Using .get() with defaults for robustness from summary_data
        buy_open_trade = summary_data.get("Buy Open Trade", 0)
        buy_open_positive_trades = summary_data.get("Buy Open Positive Trades", 0)
        sell_open_trade = summary_data.get("Sell Open Trade", 0)
        sell_open_positive_trades = summary_data.get("Sell Open Positive Trades", 0)

        # 2025-07-22: Added filter to only include snapshots with both buy and sell open trades.
        if not (buy_open_trade > 0 and sell_open_trade > 0):
            logger.debug(f"Snapshot discarded: buy_open_trade ({buy_open_trade}) and sell_open_trade ({sell_open_trade}) must both be > 0.")
            return None
        
        # 2025-07-16: Calculate open_diff
        open_diff = int(buy_open_trade) - int(sell_open_trade)

        # 2025-07-18: Calculate percent_diff
        buy_percentage = (buy_open_positive_trades * 100 / buy_open_trade) if buy_open_trade > 0 else 0
        sell_percentage = (sell_open_positive_trades * 100 / sell_open_trade) if sell_open_trade > 0 else 0
        percent_diff = int(buy_percentage - sell_percentage)

        # 2025-07-24: Calculate pos_diff
        pos_diff = int(buy_open_positive_trades) - int(sell_open_positive_trades)

        # 2025-07-28: Calculate closed_pos_diff
        buy_closed_pos_raw = summary_data.get("Buy Closed Positive Trades", 0)
        sell_closed_pos_raw = summary_data.get("Sell Closed Positive Trades", 0)
        buy_closed_pos_num = pd.to_numeric(buy_closed_pos_raw, errors='coerce')
        sell_closed_pos_num = pd.to_numeric(sell_closed_pos_raw, errors='coerce')
        buy_closed_pos = 0 if pd.isna(buy_closed_pos_num) else int(buy_closed_pos_num)
        sell_closed_pos = 0 if pd.isna(sell_closed_pos_num) else int(sell_closed_pos_num)
        closed_pos_diff = buy_closed_pos - sell_closed_pos # 2025-07-28: Added for snapshot history

        # 2025-07-19: Added for S08R historical value tracking
        # Look back through existing snapshots to find the open_diff from the most recent
        # snapshot where the percent_diff threshold was breached.
        historic_open_diff_capture = 0
        for i in range(len(self.snapshots) - 1, -1, -1):
            past_snapshot = self.snapshots[i]
            if abs(past_snapshot.get("percent_diff", 0)) > constants.S08R_PERCENT_DIFF_THRESHOLD:
                historic_open_diff_capture = past_snapshot.get("open_diff", 0)
                break # Found the most recent one, stop searching

        snapshot_values: Dict[str, Any] = {
            "Time_Range": time_range_str,
            "Buy_Open_Trade": buy_open_trade,
            "Buy_Open_Positive_Trades": buy_open_positive_trades,
            "Buy_Open_Net_Return": summary_data.get("Buy Open Net Return", 0.0),
            "Buy_Open_Alt_Net_Return": summary_data.get("Buy Open Alt Net Return", 0.0),
            "Buy_Closed_Trade": summary_data.get("Buy Closed Trade", 0),
            "Buy_Closed_Positive_Trades": buy_closed_pos, # Use the parsed value
            "Sell_Open_Trade": sell_open_trade,
            "Sell_Open_Positive_Trades": sell_open_positive_trades,
            "Sell_Open_Net_Return": summary_data.get("Sell Open Net Return", 0.0),
            "Sell_Open_Alt_Net_Return": summary_data.get("Sell Open Alt Net Return", 0.0),
            "Sell_Closed_Trade": summary_data.get("Sell Closed Trade", 0),
            "Sell_Closed_Positive_Trades": sell_closed_pos, # Use the parsed value
            # Robust check for None or pandas NaN before assigning "N/A"
            "Latest_Price": latest_price if latest_price is not None and not (isinstance(latest_price, float) and pd.isna(latest_price)) else "N/A",
            "signal": "N", # Default signal
            "open_diff": open_diff, # 2025-07-16: Added for snapshot history
            "percent_diff": percent_diff, # 2025-07-18: Added for snapshot history
            "pos_diff": pos_diff, # 2025-07-24: Added for snapshot history
            "historic_open_diff_capture": historic_open_diff_capture, # 2025-07-19: Added for S08R historical value tracking
            "closed_pos_diff": closed_pos_diff # 2025-07-28: Added for snapshot history
        }

        # The buy_closed_pos and sell_closed_pos are already calculated above.
        # The try-except block for parsing them is no longer needed here.
        
        if buy_closed_pos > 0 and sell_closed_pos == 0:
            snapshot_values["signal"] = "B"
        elif buy_closed_pos == 0 and sell_closed_pos > 0:
            snapshot_values["signal"] = "S"
        
        # Attempt to cast to SnapshotDataItem.
        # If this fails due to missing keys or wrong types, a TypeError will be raised
        # if SnapshotDataItem is a TypedDict and type checking is enforced.
        # The `type: ignore` can suppress static checker warnings but won't prevent runtime errors
        # if the structure is fundamentally incompatible.
        try:
            typed_snapshot: SnapshotDataItem = snapshot_values # type: ignore # If strict typing causes issues with Optional fields
            self.snapshots.append(typed_snapshot)
            logger.debug(f"Snapshot captured: {typed_snapshot}. Total: {len(self.snapshots)}")
            # Example: Persist snapshot via API (currently commented out in original)
            # self.api_client.record_trade_event_to_api("data_snapshot_created", typed_snapshot)
            return typed_snapshot
        except TypeError as e: # Catch if snapshot_values doesn't match SnapshotDataItem
            logger.error(f"TypeError creating SnapshotDataItem. Mismatch with TypedDict definition? Error: {e}")
            logger.error(f"Snapshot values attempted: {snapshot_values}")
            # Depending on how critical this is, you might re-raise, or return a partially valid dict,
            # or even a specific error object. For now, re-raising to make the issue visible.
            raise


    def get_all_snapshots(self) -> List[SnapshotDataItem]:
        """Returns all captured snapshots."""
        # Ensure that what's returned is a list of actual SnapshotDataItem or compatible dicts
        return list(self.snapshots) # Return a copy

    def get_latest_snapshots(self, count: int) -> List[SnapshotDataItem]:
        """Returns the most recent 'count' snapshots."""
        if count <= 0:
            return []
        # Ensure that what's returned is a list of actual SnapshotDataItem or compatible dicts
        return self.snapshots[-count:]