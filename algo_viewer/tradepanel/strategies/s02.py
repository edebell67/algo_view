# FILE: tradepanel/strategies/s02.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from .s01 import Strategy01 # For limit breach logic and definition reference
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy02(Strategy01): # Inherits __init__ (including buy_limit_pct, sell_limit_pct) from S01
    name = "Strategy 02"

    # No __init__ needed here as it inherits from Strategy01 which has the necessary init

    def evaluate(self) -> bool:
        # S02 is S01 without the zero-opposing logic.
        # It only implements the limit breach part.

        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # --- MODIFICATION START: 2025-07-24 ---
        # Added detailed tradeflow logging for transcript
        tradeflow.info("s02_evaluation_start", {
            'buy_open_total': tm.block0_buy_open_total_trades,
            'buy_open_positive': tm.block0_buy_open_positive_trades,
            'sell_open_total': tm.block0_sell_open_total_trades,
            'sell_open_positive': tm.block0_sell_open_positive_trades,
            'buy_limit_pct': self.buy_limit_pct,
            'sell_limit_pct': self.sell_limit_pct
        })
        # --- MODIFICATION END: 2025-07-24 ---

        # Limit Breach Logic (copied from S01, context is S02)
        if tm.block0_buy_open_total_trades > 0 and \
           (tm.block0_buy_open_positive_trades / tm.block0_buy_open_total_trades) > self.buy_limit_pct:
            prompt_key = f"s02_buy_limit_{tm.block0_buy_open_positive_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info(f"{self.name}: Buy limit exceeded. Pos: {tm.block0_buy_open_positive_trades}, Tot: {tm.block0_buy_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
                'b0_buy_open_tot': tm.block0_buy_open_total_trades,
                'buy_limit_cfg': self.buy_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s02_buy_limit_breach", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s02_buy_limit_breach", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_buy_limit",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S02 Buy Limit Exceeded",
                                                           f"Buy(Open)Pos > {self.buy_limit_pct*100:.0f}% threshold.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_buy_limit_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        if tm.block0_sell_open_total_trades > 0 and \
           (tm.block0_sell_open_positive_trades / tm.block0_sell_open_total_trades) > self.sell_limit_pct:
            prompt_key = f"s02_sell_limit_{tm.block0_sell_open_positive_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info(f"{self.name}: Sell limit exceeded. Pos: {tm.block0_sell_open_positive_trades}, Tot: {tm.block0_sell_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
                'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                'sell_limit_cfg': self.sell_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s02_sell_limit_breach", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s02_sell_limit_breach", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_sell_limit",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S02 Sell Limit Exceeded",
                                                           f"Sell(Open)Pos > {self.sell_limit_pct*100:.0f}% threshold.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_sell_limit_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken # Only limit breach logic

    @classmethod
    def get_definition_json(cls) -> str:
        # S02 definition is S01's limit breach part, without zero-opposing.
        s01_def_dict = json.loads(Strategy01.get_definition_json())

        s02_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s02_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"] = \
            s01_def_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]

        s02_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = \
            "S02: Excludes Zero-opposing. Limit breach (subject to global Reverse). Stop-loss. (Profit Target section shown but not active for S02)."
        if "actions_due_to_profit_target_trigger" in s02_dict["automated_trade_execution_criteria"]:
            s02_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = \
                "Profit Target is NOT active for Strategy 02. Trailing Stop logic (if globally enabled) would not activate via PT for S02."

        # S02 does not have zero-opposing, so remove if it was copied from BASE_STRATEGY_DICT_SHELL
        if "actions_due_to_zero_opposing_trades_condition" in s02_dict["automated_trade_execution_criteria"]:
            del s02_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]

        return json.dumps(s02_dict, indent=2)