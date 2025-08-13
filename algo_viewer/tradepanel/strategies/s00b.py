# FILE: tradepanel/strategies/s00b.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, BASE_STRATEGY_DICT_SHELL

@BaseStrategy.register_strategy()
class Strategy00B(BaseStrategy):
    name = "Strategy 00B" # Always Buy

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        entry_vars = self._get_common_entry_log_vars()
        entry_vars.update({'condition': "Always Buy Strategy Trigger"})
        log_details = {'strategy': self.name, 'event': "s00b_always_buy_trigger", 'variables': entry_vars}
        self.logger.info(f"{self.name}: Attempting to execute a BUY trade based on 'Always Buy' logic.")

        if tm.execute_automated_buy_trade(
                config=self.config,  # MODIFIED
                triggered_by=f"{self.name.lower()}_trigger",
                entry_log_details=log_details):
            action_taken = True
        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s00b_logic = {
            "triggering_conditions": ["Strategy is active (always attempts to trigger)"],
            "intended_action_pre_global_reverse_trade": "BUY",
            "outcome": {
                "action_type": "EXECUTE_BUY_TRADE",
                "note_on_reversal": "If global 'Reverse Execution' (RevExec) is ON, this will result in a SELL trade.",
                "execution_prerequisites": PREREQ_BUY_DESC + [
                    "Also subject to global Trade Restriction if set by another mechanism (e.g. UI 'Sell Only')."
                ]
            }
        }

        s00b_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s00b_dict["strategy_name"] = cls.name
        s00b_dict["strategy_id"] = cls.__name__
        # S00B doesn't define a specific trade_restriction itself, inherits from BaseStrategy (None)
        # s00b_dict["trade_restriction"] = None # Or remove if not overriding BaseStrategy's default

        s00b_dict["automated_trade_execution_criteria"]["always_buy_logic"] = s00b_logic
        s00b_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: This strategy always attempts to initiate a BUY trade. "
            "The actual trade executed (BUY or SELL) depends on the global 'Reverse Execution' setting. "
            "All trades are subject to global Stop-Loss, Profit Target (if applicable), "
            "and other trade execution rules managed by the TradeManager (e.g., max quantity, 'Trade at Avg Price')."
        )
        if "actions_due_to_profit_target_trigger" in s00b_dict["automated_trade_execution_criteria"]:
            s00b_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = (
                f"Profit Target is NOT actively checked by {cls.name} itself to trigger actions. "
                "However, trades opened by this strategy are subject to global Profit Target rules if met."
            )
        # S00B does not use limit breach or zero-opposing, remove if copied
        if "actions_due_to_limit_breach" in s00b_dict["automated_trade_execution_criteria"]:
            del s00b_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s00b_dict["automated_trade_execution_criteria"]:
            del s00b_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]

        return json.dumps(s00b_dict, indent=2)