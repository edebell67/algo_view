# FILE: tradepanel/strategies/s11.py
# 2025-07-14: Strategy 11 Implementation
import json
import logging
from typing import Dict, Any, Optional

import pandas as pd

from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel import constants, utils
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy("Strategy 11")
class Strategy11(BaseStrategy):
    """
    A strategy based on the change in 'open_diff' from the 120-minute trade summary log,
    since a user-defined start time.
    """
    name = "Strategy 11"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            self.entry_threshold = int(self.config.get('s07_pos_trade_threshold_var', constants.DEFAULT_S07_UI_THRESHOLD))
            self.lookback_period = int(self.config.get('s09_lookback_var', constants.DEFAULT_S09_LOOKBACK))
            self.min_diff_threshold = int(self.config.get('s06_min_diff_var', constants.DEFAULT_S06_MIN_DIFF))
        except (ValueError, TypeError):
            self.entry_threshold = int(constants.DEFAULT_S07_UI_THRESHOLD)
            self.lookback_period = int(constants.DEFAULT_S09_LOOKBACK)
            self.min_diff_threshold = int(constants.DEFAULT_S06_MIN_DIFF)
            self.logger.warning(f"Invalid S11 parameters, using defaults. Entry: {self.entry_threshold}, Lookback: {self.lookback_period}, MinDiff: {self.min_diff_threshold}")

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        
        summary_log = tm.trade_summary_log
        if summary_log.empty:
            self.logger.debug("S11: Trade summary log is empty. No action taken.")
            return False

        # 2025-07-15: The new endpoint provides pre-filtered and pre-calculated data.
        # The 'open_diff_change' is now a column in the summary_log DataFrame.
        # No client-side filtering or calculation is needed.

        # Sort by datetime descending to get the latest data easily
        if 'CurrentDateTime' in summary_log.columns:
            summary_log = summary_log.sort_values(by='CurrentDateTime', ascending=False).reset_index(drop=True)
        
        if summary_log.empty:
            self.logger.debug("S11: Summary log is empty after sorting.")
            return False

        latest_data = summary_log.iloc[0]
        open_diff_change = latest_data.get('open_diff_change', 0)
        buy_open_total = latest_data.get('buy_open_total_trades', 0)
        sell_open_total = latest_data.get('sell_open_total_trades', 0)

        lookback_df = summary_log.head(self.lookback_period)
        
        # --- BUY Condition ---
        if buy_open_total > 0 and open_diff_change > self.entry_threshold:
            if not lookback_df.empty and 'open_diff_change' in lookback_df.columns and 'buy_open_positive_trades' in lookback_df.columns:
                buy_lookback_filtered = lookback_df[lookback_df['buy_open_positive_trades'] > 0]
                if not buy_lookback_filtered.empty:
                    min_open_diff_change_lookback = buy_lookback_filtered['open_diff_change'].min()
                    if min_open_diff_change_lookback < self.min_diff_threshold:
                        self.logger.info(f"{self.name}: BUY condition met. open_diff_change ({open_diff_change:.2f}) > threshold ({self.entry_threshold}) and min_open_diff_change ({min_open_diff_change_lookback:.2f}) < min_diff_thresh ({self.min_diff_threshold}).")
                        # 2025-07-24: Sending pre-trade execution event to UI transcript
                        tradeflow.info("s11_buy_condition_met", {
                            "strategy_name": self.name,
                            "open_diff_change": open_diff_change,
                            "entry_threshold": self.entry_threshold,
                            "min_open_diff_change_lookback": min_open_diff_change_lookback,
                            "min_diff_threshold": self.min_diff_threshold
                        })
                        # Close all sell trades
                        for trade in tm.get_active_trades_for_product(self.config.get('selected_product', '').lower()):
                            if trade['type'] == 'sell':
                                tm.execute_close_trade(trade, self.config, {'reason': 'S11 BUY signal'})
                        log_details = {'strategy': self.name, 'event': 's11_buy_trigger', 'variables': latest_data.to_dict()}
                        if tm.execute_automated_buy_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                            action_taken = True

        if action_taken:
            return True

        # --- SELL Condition ---
        if sell_open_total > 0 and open_diff_change < (self.entry_threshold * -1):
            if not lookback_df.empty and 'open_diff_change' in lookback_df.columns and 'sell_open_positive_trades' in lookback_df.columns:
                sell_lookback_filtered = lookback_df[lookback_df['sell_open_positive_trades'] > 0]
                if not sell_lookback_filtered.empty:
                    max_open_diff_change_lookback = sell_lookback_filtered['open_diff_change'].max()
                    if max_open_diff_change_lookback > (self.min_diff_threshold * -1):
                        self.logger.info(f"{self.name}: SELL condition met. open_diff_change ({open_diff_change:.2f}) < threshold ({-self.entry_threshold}) and max_open_diff_change ({max_open_diff_change_lookback:.2f}) > min_diff_thresh ({-self.min_diff_threshold}).")
                        # Close all buy trades
                        for trade in tm.get_active_trades_for_product(self.config.get('selected_product', '').lower()):
                            if trade['type'] == 'buy':
                                tm.execute_close_trade(trade, self.config, {'reason': 'S11 SELL signal'})
                        log_details = {'strategy': self.name, 'event': 's11_sell_trigger', 'variables': latest_data.to_dict()}
                        if tm.execute_automated_sell_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                            action_taken = True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> Optional[str]:
        s11_logic = {
            "strategy_name": cls.name,
            "description": "Trades based on the change in 'open_diff' since a specified start time, using historical context for confirmation. When a buy signal is generated, all open sell trades are closed before the buy is executed, and vice versa.",
            "buy_criteria": {
                "conditions": [
                    "Data is filtered to be after the UI-specified S11 Filter Datetime.",
                    "open_diff_change = current_open_diff - first_open_diff_in_filtered_data",
                    "Latest buy_open_total_trades > 0",
                    "Latest open_diff_change > UI S07/S08 Entry Threshold",
                    "Minimum open_diff_change over UI S09 Lookback period (where buy_open_positive > 0) < UI S06 Min Diff"
                ],
                "outcome": "Close all open sell trades, then EXECUTE_BUY_TRADE"
            },
            "sell_criteria": {
                "conditions": [
                    "Data is filtered to be after the UI-specified S11 Filter Datetime.",
                    "open_diff_change = current_open_diff - first_open_diff_in_filtered_data",
                    "Latest sell_open_total_trades > 0",
                    "Latest open_diff_change < (UI S07/S08 Entry Threshold * -1)",
                    "Maximum open_diff_change over UI S09 Lookback period (where sell_open_positive > 0) > (UI S06 Min Diff * -1)"
                ],
                "outcome": "Close all open buy trades, then EXECUTE_SELL_TRADE"
            },
            "notes": "This strategy relies on data from the vw_104_TradeSummaryLog_120min endpoint."
        }
        
        s11_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s11_dict["strategy_name"] = cls.name
        s11_dict["strategy_id"] = cls.__name__
        s11_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_11_custom_criteria"] = s11_logic
        s11_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: This strategy uses the 'open_diff_change' from a trade summary log, filtered by a start datetime. "
            "It buys on positive change with historical confirmation and sells on negative change with historical confirmation. "
            "All trades are subject to global Stop-Loss, Profit Target, and other execution rules."
        )
        
        s11_dict["automated_trade_execution_criteria"].pop("actions_due_to_limit_breach", None)
        s11_dict["automated_trade_execution_criteria"].pop("actions_due_to_zero_opposing_trades_condition", None)

        return json.dumps(s11_dict, indent=2)
