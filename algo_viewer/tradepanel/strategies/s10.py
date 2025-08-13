# FILE: tradepanel/strategies/s10.py
# 2025-07-13: Strategy 10 Implementation
import json
import logging
from typing import Dict, Any, Optional

import pandas as pd

from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel import constants, utils
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy("Strategy 10")
class Strategy10(BaseStrategy):
    """
    A strategy based on the 'open_diff' from the 120-minute trade summary log.
    It buys when the difference turns positive under certain historical conditions
    and sells when it turns negative under others.
    """
    name = "Strategy 10"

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
            self.logger.warning(f"Invalid S10 parameters, using defaults. Entry: {self.entry_threshold}, Lookback: {self.lookback_period}, MinDiff: {self.min_diff_threshold}")

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        
        summary_log = tm.trade_summary_log
        if summary_log.empty:
            self.logger.debug("S10: Trade summary log is empty. No action taken.")
            return False

        # Ensure data is sorted by datetime descending, so the first row is the latest
        if 'CurrentDateTime' in summary_log.columns:
            summary_log['CurrentDateTime'] = pd.to_datetime(summary_log['CurrentDateTime'])
            summary_log = summary_log.sort_values(by='CurrentDateTime', ascending=False).reset_index(drop=True)
        
        if summary_log.empty:
            self.logger.debug("S10: Trade summary log is empty after processing. No action taken.")
            return False

        latest_data = summary_log.iloc[0]
        open_diff = latest_data.get('open_diff', 0)
        buy_open_total = latest_data.get('buy_open_total_trades', 0)
        sell_open_total = latest_data.get('sell_open_total_trades', 0)

        lookback_df = summary_log.head(self.lookback_period)
        
        # --- BUY Condition ---
        # 2025-07-14: Added filter to exclude rows where buy_open_positive_trades is zero
        if buy_open_total > 0 and open_diff > self.entry_threshold:
            if not lookback_df.empty and 'open_diff' in lookback_df.columns and 'buy_open_positive_trades' in lookback_df.columns:
                buy_lookback_filtered = lookback_df[lookback_df['buy_open_positive_trades'] > 0]
                if not buy_lookback_filtered.empty:
                    min_open_diff_lookback = buy_lookback_filtered['open_diff'].min()
                    if min_open_diff_lookback < self.min_diff_threshold:
                        self.logger.info(f"{self.name}: BUY condition met. open_diff ({open_diff}) > threshold ({self.entry_threshold}) and min_open_diff ({min_open_diff_lookback}) < min_diff_thresh ({self.min_diff_threshold}).")
                        # 2025-07-24: Sending pre-trade execution event to UI transcript
                        tradeflow.info("s10_buy_condition_met", {
                            "strategy_name": self.name,
                            "open_diff": open_diff,
                            "entry_threshold": self.entry_threshold,
                            "min_open_diff_lookback": min_open_diff_lookback,
                            "min_diff_threshold": self.min_diff_threshold
                        })
                        log_details = {'strategy': self.name, 'event': 's10_buy_trigger', 'variables': latest_data.to_dict()}
                        if tm.execute_automated_buy_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                            action_taken = True

        if action_taken:
            return True

        # --- SELL Condition ---
        # 2025-07-14: Added filter to exclude rows where sell_open_positive_trades is zero
        if sell_open_total > 0 and open_diff < (self.entry_threshold * -1):
            if not lookback_df.empty and 'open_diff' in lookback_df.columns and 'sell_open_positive_trades' in lookback_df.columns:
                sell_lookback_filtered = lookback_df[lookback_df['sell_open_positive_trades'] > 0]
                if not sell_lookback_filtered.empty:
                    max_open_diff_lookback = sell_lookback_filtered['open_diff'].max()
                    if max_open_diff_lookback > (self.min_diff_threshold * -1):
                        self.logger.info(f"{self.name}: SELL condition met. open_diff ({open_diff}) < threshold ({-self.entry_threshold}) and max_open_diff ({max_open_diff_lookback}) > min_diff_thresh ({-self.min_diff_threshold}).")
                        log_details = {'strategy': self.name, 'event': 's10_sell_trigger', 'variables': latest_data.to_dict()}
                        if tm.execute_automated_sell_trade(config=self.config, triggered_by=self.name, entry_log_details=log_details):
                            action_taken = True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> Optional[str]:
        s10_logic = {
            "strategy_name": cls.name,
            "description": "Trades based on the 'open_diff' value from a 120-minute summary log, using historical context for confirmation.",
            "buy_criteria": {
                "conditions": [
                    "Latest buy_open_total_trades > 0",
                    "Latest open_diff > UI S07/S08 Entry Threshold",
                    "Minimum open_diff over UI S09 Lookback period < UI S06 Min Diff"
                ],
                "outcome": "EXECUTE_BUY_TRADE"
            },
            "sell_criteria": {
                "conditions": [
                    "Latest sell_open_total_trades > 0",
                    "Latest open_diff < (UI S07/S08 Entry Threshold * -1)",
                    "Maximum open_diff over UI S09 Lookback period > (UI S06 Min Diff * -1)"
                ],
                "outcome": "EXECUTE_SELL_TRADE"
            },
            "notes": "This strategy relies on data from the vw_104_TradeSummaryLog_120min endpoint."
        }
        
        # Use a deep copy of the base shell to avoid modifying it globally
        s10_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s10_dict["strategy_name"] = cls.name
        s10_dict["strategy_id"] = cls.__name__
        s10_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_10_custom_criteria"] = s10_logic
        s10_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: This strategy uses the 'open_diff' from a trade summary log. "
            "It buys on positive diff with historical confirmation and sells on negative diff with historical confirmation. "
            "All trades are subject to global Stop-Loss, Profit Target, and other execution rules."
        )
        
        # Clean up unused sections from the base shell
        s10_dict["automated_trade_execution_criteria"].pop("actions_due_to_limit_breach", None)
        s10_dict["automated_trade_execution_criteria"].pop("actions_due_to_zero_opposing_trades_condition", None)

        return json.dumps(s10_dict, indent=2)
