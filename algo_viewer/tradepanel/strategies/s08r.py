# FILE: tradepanel/strategies/s08r.py
# 2025-07-18: Strategy 08R Implementation (updated)
# 2025-07-19: Updated to use UI selection for range type
import json
import logging
import re
from typing import Dict, Any, Optional

import pandas as pd

from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel import constants, utils
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy("Strategy 08R")
class Strategy08R(BaseStrategy):
    """
    A strategy based on the real-time 'open_diff' from the block0 data.
    It can operate in two modes (breakout or range) based on a UI selection.
    It closes opposing trades before opening new ones.
    """
    name = "Strategy 08R"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            self.entry_threshold = int(self.config.get('s07_pos_trade_threshold_var', constants.DEFAULT_S07_UI_THRESHOLD))
            self.min_diff_threshold = int(self.config.get('s06_min_diff_var', constants.DEFAULT_S06_MIN_DIFF))
            
            # 2025-07-19: Updated to use UI selection for range type
            range_type_str = self.config.get('s08r_range_type', constants.DEFAULT_S08R_RANGE_TYPE)
            # Extract the integer from the string "Mode (X)"
            match = re.search(r'\((\d+)\)', range_type_str)
            if match:
                self.range_type = int(match.group(1))
            else:
                self.range_type = 2 # Default to Range if parsing fails
                self.logger.warning(f"Could not parse S08R range type '{range_type_str}'. Defaulting to 2 (Range).")

        except (ValueError, TypeError):
            self.entry_threshold = int(constants.DEFAULT_S07_UI_THRESHOLD)
            self.min_diff_threshold = int(constants.DEFAULT_S06_MIN_DIFF)
            self.range_type = 2 # Default to Range on any error
            self.logger.warning(
                f"Invalid S08R parameters, using defaults. Entry: {self.entry_threshold}, "
                f"MinDiff: {self.min_diff_threshold}, RangeType: {self.range_type}"
            )

    def evaluate(self) -> bool:
        # 2025-07-18: Rewritten to use new real-time open_diff logic with two modes
        action_taken = False
        tm = self.trade_manager
        
        open_diff = tm.block0_buy_open_total_trades - tm.block0_sell_open_total_trades
        buy_open_total = tm.block0_buy_open_total_trades
        sell_open_total = tm.block0_sell_open_total_trades

        buy_criteria_met = False
        sell_criteria_met = False

        # 2025-07-18: Conditional logic based on range_type
        if self.range_type == 2:
            # --- Range-based Logic ---
            buy_upper_bound = self.entry_threshold + self.min_diff_threshold
            if buy_open_total > 0 and self.entry_threshold < open_diff < buy_upper_bound:
                buy_criteria_met = True
            
            sell_lower_bound = self.entry_threshold - self.min_diff_threshold
            if sell_open_total > 0 and sell_lower_bound < open_diff < self.entry_threshold:
                sell_criteria_met = True
        else:
            # --- Breakout Logic (Default) ---
            buy_threshold = self.entry_threshold + self.min_diff_threshold
            if buy_open_total > 0 and open_diff > buy_threshold:
                buy_criteria_met = True

            sell_threshold = self.entry_threshold - self.min_diff_threshold
            if sell_open_total > 0 and open_diff < sell_threshold:
                sell_criteria_met = True

        # --- Execute Actions ---
        if buy_criteria_met:
            self.logger.info(f"{self.name} (Type {self.range_type}): BUY condition met. open_diff ({open_diff}). Closing SELL trades.")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s08r_buy_condition_met", {
                "strategy_name": self.name,
                "range_type": self.range_type,
                "open_diff": open_diff
            })
            for trade in tm.get_active_trades_for_product(self.config.get('selected_product', '').lower()):
                if trade['type'] == 'sell':
                    tm.execute_close_trade(trade, self.config, {'reason': 'S08R BUY signal'})
            
            log_details = {'strategy': self.name, 'event': 's08r_buy_trigger', 'variables': {'open_diff': open_diff}}
            if tm.execute_automated_buy_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                action_taken = True

        if action_taken:
            return True

        if sell_criteria_met:
            self.logger.info(f"{self.name} (Type {self.range_type}): SELL condition met. open_diff ({open_diff}). Closing BUY trades.")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s08r_sell_condition_met", {
                "strategy_name": self.name,
                "range_type": self.range_type,
                "open_diff": open_diff
            })
            for trade in tm.get_active_trades_for_product(self.config.get('selected_product', '').lower()):
                if trade['type'] == 'buy':
                    tm.execute_close_trade(trade, self.config, {'reason': 'S08R SELL signal'})

            log_details = {'strategy': self.name, 'event': 's08r_sell_trigger', 'variables': {'open_diff': open_diff}}
            if tm.execute_automated_sell_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                action_taken = True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> Optional[str]:
        # 2025-07-19: Updated to reflect new UI-based mode selection
        description = "Trades based on the real-time 'open_diff' from block0 data. It can operate in two modes (Breakout or Range) selected in the UI. It closes all opposing trades before opening a new one."
        
        buy_conditions_breakout = ["Mode is Breakout (1)", "block0_buy_open_total_trades > 0", "open_diff > (UI S07/S08 Entry Threshold + UI S06 Min Diff)"]
        sell_conditions_breakout = ["Mode is Breakout (1)", "block0_sell_open_total_trades > 0", "open_diff < (UI S07/S08 Entry Threshold - UI S06 Min Diff)"]
        
        buy_conditions_range = ["Mode is Range (2)", "block0_buy_open_total_trades > 0", "UI S07/08 Entry Thld < open_diff < (UI S07/08 Entry Thld + UI S06 Min Diff)"]
        sell_conditions_range = ["Mode is Range (2)", "block0_sell_open_total_trades > 0", "(UI S07/08 Entry Thld - UI S06 Min Diff) < open_diff < UI S07/08 Entry Thld"]

        s08r_logic = {
            "strategy_name": cls.name,
            "description": description,
            "parameters": [
                {
                    "name": "S08R Range Type",
                    "description": "Selects the operating mode. Breakout (1) triggers when open_diff exceeds a threshold. Range (2) triggers when open_diff is within a defined band."
                }
            ],
            "buy_criteria": {
                "breakout_conditions": buy_conditions_breakout,
                "range_conditions": buy_conditions_range,
                "outcome": "Close all open sell trades, then EXECUTE_BUY_TRADE"
            },
            "sell_criteria": {
                "breakout_conditions": sell_conditions_breakout,
                "range_conditions": sell_conditions_range,
                "outcome": "Close all open buy trades, then EXECUTE_SELL_TRADE"
            },
            "notes": "This strategy relies on real-time open-trade imbalance (open_diff). The mode is now selectable in the UI."
        }
        
        s08r_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s08r_dict["strategy_name"] = cls.name
        s08r_dict["strategy_id"] = cls.__name__
        s08r_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08r_custom_criteria"] = s08r_logic
        s08r_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: This strategy uses the real-time 'open_diff' from block0 data. "
            f"It operates in one of two modes (Breakout or Range) selected via the UI and closes opposing trades first. "
            "All trades are subject to global Stop-Loss, Profit Target, and other execution rules."
        )
        
        s08r_dict["automated_trade_execution_criteria"].pop("actions_due_to_limit_breach", None)
        s08r_dict["automated_trade_execution_criteria"].pop("actions_due_to_zero_opposing_trades_condition", None)

        return json.dumps(s08r_dict, indent=2)