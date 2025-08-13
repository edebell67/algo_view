# FILE: tradepanel/strategies/s00s.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy00S(BaseStrategy):
    name = "Strategy 00S" # always sell

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        entry_vars = self._get_common_entry_log_vars()
        entry_vars.update({'condition': "Always Sell Strategy Trigger"})
        log_details = {'strategy': self.name, 'event': "s00s_always_sell_trigger", 'variables': entry_vars}
        self.logger.info(f"{self.name}: Attempting to execute a SELL trade based on 'Always Sell' logic.")
        # 2025-07-24: Sending pre-trade execution event to UI transcript
        tradeflow.info("s00s_attempt_sell_trade", {
            "strategy_name": self.name,
            "logic_type": "Always Sell"
        })

        if tm.execute_automated_sell_trade(
                config=self.config,  # MODIFIED
                triggered_by=f"{self.name.lower()}_trigger",
                entry_log_details=log_details):
            action_taken = True
        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s00s_logic = {
            "triggering_conditions": ["Strategy is active (always attempts to trigger)"],
            "intended_action_pre_global_reverse_trade": "SELL",
            "outcome": {
                "action_type": "EXECUTE_SELL_TRADE",
                "note_on_reversal": "If global 'Reverse Execution' (RevExec) is ON, this will result in a BUY trade.",
                "execution_prerequisites": PREREQ_SELL_DESC + [
                    "Also subject to global Trade Restriction if set by another mechanism (e.g. UI 'Buy Only')."
                ]
            }
        }

        s00s_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s00s_dict["strategy_name"] = cls.name
        s00s_dict["strategy_id"] = cls.__name__
        # S00S doesn't define a specific trade_restriction itself, inherits from BaseStrategy (None)
        # s00s_dict["trade_restriction"] = None # Or remove if not overriding BaseStrategy's default

        s00s_dict["automated_trade_execution_criteria"]["always_sell_logic"] = s00s_logic
        s00s_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: This strategy always attempts to initiate a SELL trade. "
            "The actual trade executed (SELL or BUY) depends on the global 'Reverse Execution' setting. "
            "All trades are subject to global Stop-Loss, Profit Target (if applicable), "
            "and other trade execution rules managed by the TradeManager (e.g., max quantity, 'Trade at Avg Price')."
        )
        if "actions_due_to_profit_target_trigger" in s00s_dict["automated_trade_execution_criteria"]:
            s00s_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = (
                f"Profit Target is NOT actively checked by {cls.name} itself to trigger actions. "
                "However, trades opened by this strategy are subject to global Profit Target rules if met."
            )
        # S00S does not use limit breach or zero-opposing, remove if copied
        if "actions_due_to_limit_breach" in s00s_dict["automated_trade_execution_criteria"]:
            del s00s_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s00s_dict["automated_trade_execution_criteria"]:
            del s00s_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]

        return json.dumps(s00s_dict, indent=2)