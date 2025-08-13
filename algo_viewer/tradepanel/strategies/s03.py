# FILE: tradepanel/strategies/s03.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from .s01 import Strategy01 # For inheriting __init__ (buy/sell limit percentages)
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy03(Strategy01): # Inherits __init__ from S01
    name = "Strategy 03"

    # No __init__ needed here as it inherits from Strategy01

    def evaluate(self) -> bool:
        # S03 is like S02 (limit breach only, no zero-opposing) but with INVERSE actions for limit breaches.
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # --- MODIFICATION START: 2025-07-24 ---
        # Added detailed tradeflow logging for transcript
        tradeflow.info("s03_evaluation_start", {
            'buy_open_total': tm.block0_buy_open_total_trades,
            'buy_open_positive': tm.block0_buy_open_positive_trades,
            'sell_open_total': tm.block0_sell_open_total_trades,
            'sell_open_positive': tm.block0_sell_open_positive_trades,
            'buy_limit_pct': self.buy_limit_pct,
            'sell_limit_pct': self.sell_limit_pct
        })
        # --- MODIFICATION END: 2025-07-24 ---

        # Limit Breach Logic (Inverse of S01/S02 for entry)
        # If Buy Open Positive Trades > threshold -> S01/S02 would SELL. S03 BUYS.
        if tm.block0_buy_open_total_trades > 0 and \
           (tm.block0_buy_open_positive_trades / tm.block0_buy_open_total_trades) > self.buy_limit_pct:
            prompt_key = f"s03_buy_limit_inv_{tm.block0_buy_open_positive_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info(f"{self.name}: Buy limit exceeded (inverse). Pos: {tm.block0_buy_open_positive_trades}, Tot: {tm.block0_buy_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
                'b0_buy_open_tot': tm.block0_buy_open_total_trades,
                'buy_limit_cfg': self.buy_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s03_buy_limit_breach_inverse", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s03_buy_limit_breach_inverse", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                # S01 would SELL, so S03 BUYS (before global reverse)
                if tm.execute_automated_buy_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_buy_limit_inverse",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                # S01 intended SELL. S03 intends BUY. Global reverse flips S03's BUY.
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (S03 BUY reversed by global Reverse)"
                if self.ui_proxy.request_user_confirmation("S03 Buy Limit Exceeded (Inverse)",
                                                           f"Buy(Open)Pos > {self.buy_limit_pct*100:.0f}% threshold.\nS03 Action: Execute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_buy_limit_inverse_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # If Sell Open Positive Trades > threshold -> S01/S02 would BUY. S03 SELLS.
        if tm.block0_sell_open_total_trades > 0 and \
           (tm.block0_sell_open_positive_trades / tm.block0_sell_open_total_trades) > self.sell_limit_pct:
            prompt_key = f"s03_sell_limit_inv_{tm.block0_sell_open_positive_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info(f"{self.name}: Sell limit exceeded (inverse). Pos: {tm.block0_sell_open_positive_trades}, Tot: {tm.block0_sell_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
                'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                'sell_limit_cfg': self.sell_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s03_sell_limit_breach_inverse", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s03_sell_limit_breach_inverse", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                # S01 would BUY, so S03 SELLS (before global reverse)
                if tm.execute_automated_sell_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_sell_limit_inverse",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                # S01 intended BUY. S03 intends SELL. Global reverse flips S03's SELL.
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (S03 SELL reversed by global Reverse)"
                if self.ui_proxy.request_user_confirmation("S03 Sell Limit Exceeded (Inverse)",
                                                           f"Sell(Open)Pos > {self.sell_limit_pct*100:.0f}% threshold.\nS03 Action: Execute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_sell_limit_inverse_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s03_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s03_limit_breach = {
            "note_on_limit_breach": "S03: Action is INVERSE of S01/S02's INTENDED action for limit breaches. S03's final action IS subject to global 'Reverse Trade'.",
            "scenario_buy_limit_exceeded": {
                "triggering_conditions": [ "block0_buy_open_positive > threshold" ],
                "s01_s02_intended_action": "SELL",
                "s03_intended_final_action": {"action_type": "EXECUTE_BUY_TRADE (Inverse of S01/S02's SELL)", "execution_prerequisites": PREREQ_BUY_DESC}
            },
            "scenario_sell_limit_exceeded": {
                "triggering_conditions": [ "block0_sell_open_positive > threshold" ],
                "s01_s02_intended_action": "BUY",
                "s03_intended_final_action": {"action_type": "EXECUTE_SELL_TRADE (Inverse of S01/S02's BUY)", "execution_prerequisites": PREREQ_SELL_DESC}
            }
        }
        s03_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"] = s03_limit_breach
        s03_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S03: Excludes Zero-opposing. Limit breach is INVERSE of S01/S02's intended action (subject to global Reverse). Stop-loss. (Profit Target not active)."
        if "actions_due_to_profit_target_trigger" in s03_dict["automated_trade_execution_criteria"]:
             s03_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is NOT active for Strategy 03. Trailing Stop logic (if globally enabled) would not activate via PT for S03."

        # S03 does not have zero-opposing, so remove if it was copied from BASE_STRATEGY_DICT_SHELL
        if "actions_due_to_zero_opposing_trades_condition" in s03_dict["automated_trade_execution_criteria"]:
            del s03_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]

        return json.dumps(s03_dict, indent=2)