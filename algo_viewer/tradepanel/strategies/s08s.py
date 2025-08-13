# FILE: tradepanel/strategies/s08s.py
# 2025-07-19: Strategy 08S Implementation
# 2025-07-19: Added explicit close logic for trade reversals.
import json
import logging
from typing import Dict, Any, Optional

from tradepanel import constants
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface
from .s08r import Strategy08R
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy("Strategy 08S")
class Strategy08S(Strategy08R):
    """
    A strategy with the same opening logic as Strategy08R, but which does NOT
    auto-update the S07/S08 Entry Threshold in the UI. It also includes
    explicit logic to close its own trades when market conditions reverse.
    """
    name = "Strategy 08S"

    # 2025-07-19: Added __init__ to fetch lookback period and ensure threshold is positive.
    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        # 2025-07-19: Ensure entry threshold is positive for bipolar criteria
        self.entry_threshold = abs(self.entry_threshold)
        try:
            self.lookback_period = int(self.config.get('s09_lookback_var', constants.DEFAULT_S09_LOOKBACK))
        except (ValueError, TypeError):
            self.lookback_period = int(constants.DEFAULT_S09_LOOKBACK)
            self.logger.warning(f"Invalid S09 lookback for Strategy08S, using default {self.lookback_period}.")

    def evaluate(self) -> bool:
        # 2025-07-22: Logic updated to use live open_diff instead of historical snapshot.
        tm = self.trade_manager
        
        # --- Data Gathering ---
        # Use live data from the trade manager instead of historical snapshots
        open_diff = tm.block0_buy_open_total_trades - tm.block0_sell_open_total_trades
        buy_open_total = tm.block0_buy_open_total_trades
        sell_open_total = tm.block0_sell_open_total_trades

        # --- Determine BUY/SELL criteria based on range type (same as S08R) ---
        buy_criteria_met = False
        sell_criteria_met = False

        # Historical lookback for confirmation remains
        lookback_snapshots = tm.snapshot_system.get_latest_snapshots(self.lookback_period)
        historical_diffs = [s.get('open_diff', 0) for s in lookback_snapshots]

        if self.range_type == 2: # Range
            buy_upper_bound = self.entry_threshold + self.min_diff_threshold
            if buy_open_total > 0 and self.entry_threshold < open_diff < buy_upper_bound and any(d < self.entry_threshold for d in historical_diffs):
                buy_criteria_met = True
            
            sell_lower_bound = -self.entry_threshold - self.min_diff_threshold
            if sell_open_total > 0 and sell_lower_bound < open_diff < -self.entry_threshold and any(d > -self.entry_threshold for d in historical_diffs):
                sell_criteria_met = True
        else: # Breakout
            buy_threshold = self.entry_threshold + self.min_diff_threshold
            if buy_open_total > 0 and open_diff > buy_threshold and any(d < self.entry_threshold for d in historical_diffs):
                buy_criteria_met = True
            
            sell_threshold = -self.entry_threshold - self.min_diff_threshold
            if sell_open_total > 0 and open_diff < sell_threshold and any(d > -self.entry_threshold for d in historical_diffs):
                sell_criteria_met = True

        # --- NEW: Explicit Close Logic ---
        for trade in list(tm.active_trades_list):
            if trade.get('entry_log_details', {}).get('strategy') != self.name:
                continue

            if trade['type'] == 'buy':
                if sell_criteria_met or (open_diff < -self.min_diff_threshold):
                    self.logger.info(f"{self.name}: Closing BUY trade {trade.get('id')} due to reversal. Sell criteria met: {sell_criteria_met}, open_diff < -min_diff: {open_diff < -self.min_diff_threshold}")
                    # 2025-07-24: Sending pre-trade execution event to UI transcript
                    tradeflow.info("s08s_close_buy_reversal", {
                        "strategy_name": self.name,
                        "trade_id": trade.get('id'),
                        "sell_criteria_met": sell_criteria_met,
                        "open_diff": open_diff,
                        "min_diff_threshold": self.min_diff_threshold
                    })
                    close_log_details = {'reason': f"S08S_ReversalClose_Buy", 'strategy_at_close': self.name}
                    if tm.execute_close_trade(trade, self.config, close_log_details):
                        return True

            elif trade['type'] == 'sell':
                if buy_criteria_met or (open_diff > self.min_diff_threshold):
                    self.logger.info(f"{self.name}: Closing SELL trade {trade.get('id')} due to reversal. Buy criteria met: {buy_criteria_met}, open_diff > min_diff: {open_diff > self.min_diff_threshold}")
                    close_log_details = {'reason': f"S08S_ReversalClose_Sell", 'strategy_at_close': self.name}
                    if tm.execute_close_trade(trade, self.config, close_log_details):
                        return True

        # --- Existing Open Logic (from S08R) ---
        action_taken = False
        if buy_criteria_met:
            self.logger.info(f"{self.name} (Type {self.range_type}): BUY condition met. open_diff ({open_diff}). Closing SELL trades.")
            for trade in tm.get_active_trades_for_product(self.config.get('selected_product', '').lower()):
                if trade['type'] == 'sell':
                    tm.execute_close_trade(trade, self.config, {'reason': 'S08S BUY signal'})
            
            log_details = {'strategy': self.name, 'event': 's08s_buy_trigger', 'variables': {'open_diff': open_diff}}
            if tm.execute_automated_buy_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                action_taken = True

        if action_taken:
            return True

        if sell_criteria_met:
            self.logger.info(f"{self.name} (Type {self.range_type}): SELL condition met. open_diff ({open_diff}). Closing BUY trades.")
            for trade in tm.get_active_trades_for_product(self.config.get('selected_product', '').lower()):
                if trade['type'] == 'buy':
                    tm.execute_close_trade(trade, self.config, {'reason': 'S08S SELL signal'})

            log_details = {'strategy': self.name, 'event': 's08s_sell_trigger', 'variables': {'open_diff': open_diff}}
            if tm.execute_automated_sell_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                action_taken = True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> Optional[str]:
        s08r_def_str = Strategy08R.get_definition_json()
        if not s08r_def_str:
            return None
            
        s08s_dict = json.loads(s08r_def_str)
        
        s08s_dict["strategy_name"] = cls.name
        s08s_dict["strategy_id"] = cls.__name__
        
        # 2025-07-22: Updated to reflect use of live open_diff
        s08s_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08r_custom_criteria"]["notes"] = (
            "This strategy relies on the live, real-time open_diff. "
            "The mode is selectable in the UI. This version (S08S) does NOT auto-update the UI threshold."
        )
        s08s_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: This strategy uses the live 'open_diff'. "
            f"It operates in one of two modes (Breakout or Range) selected via the UI and closes opposing trades first. "
            f"Unlike S08R, it does NOT update the S07/S08 Entry Threshold. "
            f"It has explicit logic to close its own trades on signal reversal. "
            "All trades are subject to global Stop-Loss, Profit Target, and other execution rules."
        )
        
        # The conditions in the base S08R definition are already correct for live data.
        # The historical confirmation part remains.
        s08s_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08r_custom_criteria"]["buy_criteria"]["breakout_conditions"].append("At least one open_diff in the S09 Lookback period < S07/S08 Entry Threshold")
        s08s_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08r_custom_criteria"]["buy_criteria"]["range_conditions"].append("At least one open_diff in the S09 Lookback period < S07/S08 Entry Threshold")
        s08s_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08r_custom_criteria"]["sell_criteria"]["breakout_conditions"] = ["Mode is Breakout (1)", "block0_sell_open_total_trades > 0", "open_diff < (-1 * UI S07/S08 Entry Threshold - UI S06 Min Diff)", "At least one open_diff in the S09 Lookback period > S07/S08 Entry Threshold"]
        s08s_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08r_custom_criteria"]["sell_criteria"]["range_conditions"] = ["Mode is Range (2)", "block0_sell_open_total_trades > 0", "(-1 * UI S07/08 Entry Thld - UI S06 Min Diff) < open_diff < (-1 * UI S07/08 Entry Thld)", "At least one open_diff in the S09 Lookback period > S07/S08 Entry Threshold"]

        s08s_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08s_close_criteria"] = {
            "note_on_s08s_close": "If an active S08S trade exists, it will be closed if the opposing entry signal is met OR if the open_diff crosses a min_diff threshold.",
            "close_active_buy_if": {
                "conditions": ["S08S Sell Entry condition is met", "OR", "open_diff < (-1 * s06_min_diff_value)"],
                "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active S08S BUY)"}
            },
            "close_active_sell_if": {
                "conditions": ["S08S Buy Entry condition is met", "OR", "open_diff > s06_min_diff_value"],
                "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active S08S SELL)"}
            }
        }

        return json.dumps(s08s_dict, indent=2)