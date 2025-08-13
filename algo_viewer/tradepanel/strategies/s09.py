# 2025-06-29: Added check for total trades > 0 during lookback
# FILE: tradepanel/strategies/s09.py
# 2025-06-27: Strategy 09 Implementation

import json
import logging
from typing import Dict, Any, Optional, List

from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel import constants
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy09(BaseStrategy):
    """
    A momentum ignition strategy that looks for a 'V-shape' recovery pattern in positive trade counts.
    It triggers when the count of positive trades for one side drops to zero and then rises above a threshold within a specific lookback period.
    """
    name = "Strategy 09"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            self.entry_threshold = int(self.config.get('s07_pos_trade_threshold_var', constants.DEFAULT_S07_UI_THRESHOLD))
            self.lookback_period = int(self.config.get('s09_lookback_var', constants.DEFAULT_S09_LOOKBACK))
        except (ValueError, TypeError):
            self.entry_threshold = int(constants.DEFAULT_S07_UI_THRESHOLD)
            self.lookback_period = int(constants.DEFAULT_S09_LOOKBACK)
            self.logger.warning(f"Invalid S09 parameters, using defaults. Threshold: {self.entry_threshold}, Lookback: {self.lookback_period}")

    def _check_ignition_pattern(self, positive_history: List[int], total_history: List[int]) -> bool:
        """
        Checks for the 0 -> high value pattern in the lookback window, ensuring
        that total trades remained > 0 throughout the period.
        """
        if len(positive_history) < self.lookback_period or len(total_history) < self.lookback_period:
            return False

        positive_lookback = positive_history[-self.lookback_period:]
        total_lookback = total_history[-self.lookback_period:]

        # New condition: ensure total trades never dropped to zero
        if not all(total > 0 for total in total_lookback):
            return False

        try:
            zero_index = positive_lookback.index(0)
        except ValueError:
            return False  # No zero found in the positive window

        # Check for a value greater than the threshold *after* the zero
        for i in range(zero_index + 1, len(positive_lookback)):
            if positive_lookback[i] > self.entry_threshold:
                return True  # Pattern found

        return False

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # Fetch snapshot history
        snapshots = tm.snapshot_system.get_latest_snapshots(self.lookback_period)
        if len(snapshots) < self.lookback_period:
            return False # Not enough data to evaluate

        buy_pos_history = [int(s.get('Buy_Open_Positive_Trades', 0)) for s in snapshots]
        buy_total_history = [int(s.get('Buy_Open_Trade', 0)) for s in snapshots]
        sell_pos_history = [int(s.get('Sell_Open_Positive_Trades', 0)) for s in snapshots]
        sell_total_history = [int(s.get('Sell_Open_Trade', 0)) for s in snapshots]

        # Check for BUY signal
        if self._check_ignition_pattern(buy_pos_history, buy_total_history):
            prompt_key = f"s09_buy_ignition_{buy_pos_history[-1]}"
            self.logger.info(f"{self.name}: BUY ignition pattern detected. History: {buy_pos_history}, Total Hist: {buy_total_history}")
            log_details = {'strategy': self.name, 'event': 's09_buy_ignition', 'variables': {'history': buy_pos_history, 'total_history': buy_total_history}}
            
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_ignition", entry_log_details=log_details):
                    action_taken = True
            else:
                final_action = "SELL" if reverse_trade_active else "BUY"
                if self.ui_proxy.request_user_confirmation("S09 BUY Signal", f"S09 BUY ignition pattern detected.\nExecute {final_action} trade?"):
                    if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_ignition_manual", entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # Check for SELL signal
        if self._check_ignition_pattern(sell_pos_history, sell_total_history):
            prompt_key = f"s09_sell_ignition_{sell_pos_history[-1]}"
            self.logger.info(f"{self.name}: SELL ignition pattern detected. History: {sell_pos_history}, Total Hist: {sell_total_history}")
            log_details = {'strategy': self.name, 'event': 's09_sell_ignition', 'variables': {'history': sell_pos_history, 'total_history': sell_total_history}}

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_ignition", entry_log_details=log_details):
                    action_taken = True
            else:
                final_action = "BUY" if reverse_trade_active else "SELL"
                if self.ui_proxy.request_user_confirmation("S09 SELL Signal", f"S09 SELL ignition pattern detected.\nExecute {final_action} trade?"):
                    if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_ignition_manual", entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s09_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s09_custom_criteria = {
            "note_on_s09_actions": "S09: Enters on a 'V-shape' recovery pattern. It triggers if, within the lookback period, the positive trade count for a side was 0 and then later exceeded the entry threshold, while the total trade count for that side remained > 0 for the entire period.",
            "entry_criteria": {
                "buy_conditions": [
                    "Within the last N (lookback) snapshots:",
                    "1. For Buy_Open_Positive_Trades, a value of 0 exists.",
                    "2. For Buy_Open_Positive_Trades, a value > EntryThreshold exists after the 0.",
                    "3. For Buy_Open_Trade, all values in the lookback period are > 0."
                ],
                "outcome_buy": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC},
                "sell_conditions": [
                    "Within the last N (lookback) snapshots:",
                    "1. For Sell_Open_Positive_Trades, a value of 0 exists.",
                    "2. For Sell_Open_Positive_Trades, a value > EntryThreshold exists after the 0.",
                    "3. For Sell_Open_Trade, all values in the lookback period are > 0."
                ],
                "outcome_sell": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            }
        }
        s09_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_09_custom_criteria"] = s09_custom_criteria
        s09_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S09: Entry based on a V-shape recovery in positive trade counts, ensuring total trades > 0. Relies on global SL/PT for exits."
        
        # Clean up unused sections
        if "actions_due_to_limit_breach" in s09_dict["automated_trade_execution_criteria"]:
            del s09_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s09_dict["automated_trade_execution_criteria"]:
            del s09_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]

        return json.dumps(s09_dict, indent=2)
