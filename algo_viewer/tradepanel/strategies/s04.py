# FILE: tradepanel/strategies/s04.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from .s01 import Strategy01 # For S01 limit percentages and definition reference
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy04(Strategy01): # Inherits S01's __init__ for limit percentages
    name = "Strategy 04"

    # No __init__ needed here as it inherits from Strategy01

    def evaluate(self) -> bool:
        # S04: Inverse of S01 for limit breach OPEN actions and zero-opposing OPEN actions.
        # Zero-opposing CLOSE actions match S01.
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # --- MODIFICATION START: 2025-07-24 ---
        # Added detailed tradeflow logging for transcript
        tradeflow.info("s04_evaluation_start", {
            'buy_open_total': tm.block0_buy_open_total_trades,
            'buy_open_positive': tm.block0_buy_open_positive_trades,
            'sell_open_total': tm.block0_sell_open_total_trades,
            'sell_open_positive': tm.block0_sell_open_positive_trades,
            'buy_limit_pct': self.buy_limit_pct,
            'sell_limit_pct': self.sell_limit_pct
        })
        # --- MODIFICATION END: 2025-07-24 ---

        # Limit Breach Logic (Inverse of S01 for entry action)
        # If Buy Open Positive Trades > threshold -> S01 would SELL. S04 BUYS.
        if tm.block0_buy_open_total_trades > 0 and \
           (tm.block0_buy_open_positive_trades / tm.block0_buy_open_total_trades) > self.buy_limit_pct:
            prompt_key = f"s04_buy_limit_inv_{tm.block0_buy_open_positive_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info(f"{self.name}: Buy limit exceeded (S04 inverse). Pos: {tm.block0_buy_open_positive_trades}, Tot: {tm.block0_buy_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
                'b0_buy_open_tot': tm.block0_buy_open_total_trades,
                'buy_limit_cfg': self.buy_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s04_buy_limit_breach_inverse", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s04_buy_limit_breach_inverse", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                # S01 would SELL, S04 BUYS (before global reverse)
                if tm.execute_automated_buy_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_buy_limit_inverse",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                # S01 intended SELL. S04 intends BUY. Global reverse flips S04's BUY.
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (S04 BUY reversed by global Reverse)"
                if self.ui_proxy.request_user_confirmation("S04 Buy Limit Exceeded (Inverse)",
                                                           f"Buy(Open)Pos > {self.buy_limit_pct*100:.0f}% threshold.\nS04 Action: Execute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_buy_limit_inverse_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # If Sell Open Positive Trades > threshold -> S01 would BUY. S04 SELLS.
        if tm.block0_sell_open_total_trades > 0 and \
           (tm.block0_sell_open_positive_trades / tm.block0_sell_open_total_trades) > self.sell_limit_pct:
            prompt_key = f"s04_sell_limit_inv_{tm.block0_sell_open_positive_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info(f"{self.name}: Sell limit exceeded (S04 inverse). Pos: {tm.block0_sell_open_positive_trades}, Tot: {tm.block0_sell_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
                'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                'sell_limit_cfg': self.sell_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s04_sell_limit_breach_inverse", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s04_sell_limit_breach_inverse", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                # S01 would BUY, S04 SELLS (before global reverse)
                if tm.execute_automated_sell_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_sell_limit_inverse",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                 # S01 intended BUY. S04 intends SELL. Global reverse flips S04's SELL.
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (S04 SELL reversed by global Reverse)"
                if self.ui_proxy.request_user_confirmation("S04 Sell Limit Exceeded (Inverse)",
                                                           f"Sell(Open)Pos > {self.sell_limit_pct*100:.0f}% threshold.\nS04 Action: Execute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_sell_limit_inverse_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # Zero-Opposing Logic (S04)
        for trade_info in list(tm.active_trades_list):
            trade_id = trade_info['id']
            if trade_info['type'] == 'buy' and tm.block0_sell_open_positive_trades == 0:
                prompt_key = f"s04_zero_opp_buy_{trade_id}"
                self.logger.info(f"{self.name}: Zero-opposing for BUY trade {trade_id} (S04). Sell(Open)Pos is 0.")

                intended_action_s04 = "CLOSE"
                if reverse_trade_active:
                    intended_action_s04 = "SELL"

                close_vars = self._get_common_entry_log_vars()
                close_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'buy', 'b0_sell_open_pos': 0})
                close_log_details = {'reason': "ZeroOpp_S04_Buy_Close", 'strategy_at_close': self.name, 'variables': close_vars}

                entry_vars = self._get_common_entry_log_vars()
                entry_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'buy', 'b0_sell_open_pos': 0})
                entry_log_details = {'strategy': self.name, 'event': "ZeroOpp_S04_Buy_NewSell_Inv", 'variables': entry_vars}
                # 2025-07-24: Added for transcript feature
                tradeflow.info("s04_zero_opp_buy", {'variables': entry_vars})

                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if intended_action_s04 == "CLOSE":
                        if tm.execute_close_trade(
                                trade_info,
                                config=self.config,  # MODIFIED
                                close_log_details=close_log_details):
                            action_taken = True
                    elif intended_action_s04 == "SELL":
                        if tm.execute_automated_sell_trade(
                                config=self.config,  # MODIFIED
                                triggered_by=f"{self.name.lower()}_zeroopp_new_sell_inv",
                                entry_log_details=entry_log_details):
                            action_taken = True
                else:
                    msg_action = "CLOSE existing BUY trade (matches S01)"
                    if intended_action_s04 == "SELL":
                        msg_action = "OPEN NEW SELL trade (inverse of S01's new BUY, due to global Reverse)"

                    if self.ui_proxy.request_user_confirmation("S04 Zero Opposing Sell",
                                                               f"Active BUY trade exists, but Sell(Open)Pos is 0.\nS04 Action: {msg_action}?"):
                        if intended_action_s04 == "CLOSE":
                            if tm.execute_close_trade(
                                    trade_info,
                                    config=self.config,  # MODIFIED
                                    close_log_details=close_log_details):
                                action_taken = True
                        elif intended_action_s04 == "SELL":
                            if tm.execute_automated_sell_trade(
                                    config=self.config,  # MODIFIED
                                    triggered_by=f"{self.name.lower()}_zeroopp_new_sell_inv_manual",
                                    entry_log_details=entry_log_details):
                                action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

            elif trade_info['type'] == 'sell' and tm.block0_buy_open_positive_trades == 0:
                prompt_key = f"s04_zero_opp_sell_{trade_id}"
                self.logger.info(f"{self.name}: Zero-opposing for SELL trade {trade_id} (S04). Buy(Open)Pos is 0.")

                intended_action_s04 = "CLOSE"
                if reverse_trade_active:
                    intended_action_s04 = "BUY"

                close_vars = self._get_common_entry_log_vars()
                close_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'sell', 'b0_buy_open_pos': 0})
                close_log_details = {'reason': "ZeroOpp_S04_Sell_Close", 'strategy_at_close': self.name, 'variables': close_vars}

                entry_vars = self._get_common_entry_log_vars()
                entry_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'sell', 'b0_buy_open_pos': 0})
                entry_log_details = {'strategy': self.name, 'event': "ZeroOpp_S04_Sell_NewBuy_Inv", 'variables': entry_vars}
                # 2025-07-24: Added for transcript feature
                tradeflow.info("s04_zero_opp_sell", {'variables': entry_vars})

                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if intended_action_s04 == "CLOSE":
                        if tm.execute_close_trade(
                                trade_info,
                                config=self.config,  # MODIFIED
                                close_log_details=close_log_details):
                            action_taken = True
                    elif intended_action_s04 == "BUY":
                        if tm.execute_automated_buy_trade(
                                config=self.config,  # MODIFIED
                                triggered_by=f"{self.name.lower()}_zeroopp_new_buy_inv",
                                entry_log_details=entry_log_details):
                            action_taken = True
                else:
                    msg_action = "CLOSE existing SELL trade (matches S01)"
                    if intended_action_s04 == "BUY":
                        msg_action = "OPEN NEW BUY trade (inverse of S01's new SELL, due to global Reverse)"

                    if self.ui_proxy.request_user_confirmation("S04 Zero Opposing Buy",
                                                               f"Active SELL trade exists, but Buy(Open)Pos is 0.\nS04 Action: {msg_action}?"):
                        if intended_action_s04 == "CLOSE":
                            if tm.execute_close_trade(
                                    trade_info,
                                    config=self.config,  # MODIFIED
                                    close_log_details=close_log_details):
                                action_taken = True
                        elif intended_action_s04 == "BUY":
                             if tm.execute_automated_buy_trade(
                                     config=self.config,  # MODIFIED
                                     triggered_by=f"{self.name.lower()}_zeroopp_new_buy_inv_manual",
                                     entry_log_details=entry_log_details):
                                 action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True
        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s04_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s01_def_dict = json.loads(Strategy01.get_definition_json()) # Get S01 def for parts

        s04_limit_breach_actions = {
            "note_on_limit_breach": "S04: Action is INVERSE of S01's INTENDED action for limit breaches. S04's final action IS subject to global 'Reverse Trade'.",
             "scenario_buy_limit_exceeded": {
                "triggering_conditions": s01_def_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]["scenario_buy_limit_exceeded"]["triggering_conditions"],
                "s01_intended_action": "SELL", "s04_intended_final_action": {"action_type": "EXECUTE_BUY_TRADE (Opposite of S01's SELL)", "execution_prerequisites": PREREQ_BUY_DESC}
            },
            "scenario_sell_limit_exceeded": {
                "triggering_conditions": s01_def_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]["scenario_sell_limit_exceeded"]["triggering_conditions"],
                "s01_intended_action": "BUY", "s04_intended_final_action": {"action_type": "EXECUTE_SELL_TRADE (Opposite of S01's BUY)", "execution_prerequisites": PREREQ_SELL_DESC}
            }
        }
        s04_zero_opposing_actions = {
            "note_on_zero_opposing": "S04: If S01 CLOSES, S04 also CLOSES. If S01 OPENS new trade (due to global Reverse ON), S04 OPENS INVERSE new trade (subject to global Reverse).",
            "scenario_active_buy_no_positive_sells": {
                "triggering_condition": "block0_sell_open_positive_trades == 0",
                "s01_action_if_reverse_off": "CLOSE_BUY", "s04_final_action_close": {"action_type": "EXECUTE_CLOSE_TRADE (Matches S01's CLOSE for active BUY)"},
                "s01_action_if_reverse_on_intended_trade": "BUY", "s04_final_action_open_alt": {"action_type": "EXECUTE_SELL_TRADE (Opposite S01's new BUY)", "execution_prerequisites": PREREQ_SELL_DESC}
            },
            "scenario_active_sell_no_positive_buys": {
                "triggering_condition": "block0_buy_open_positive_trades == 0",
                "s01_action_if_reverse_off": "CLOSE_SELL", "s04_final_action_close": {"action_type": "EXECUTE_CLOSE_TRADE (Matches S01's CLOSE for active SELL)"},
                "s01_action_if_reverse_on_intended_trade": "SELL", "s04_final_action_open_alt": {"action_type": "EXECUTE_BUY_TRADE (Opposite S01's new SELL)", "execution_prerequisites": PREREQ_BUY_DESC}
            }
        }
        s04_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"] = s04_limit_breach_actions
        s04_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"] = s04_zero_opposing_actions
        s04_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S04: Limit breach & Zero-opposing OPEN actions are INVERSE of S01's intended actions (subject to global Reverse). Zero-opposing CLOSE matches S01. Stop-loss. (Profit Target not active)."
        if "actions_due_to_profit_target_trigger" in s04_dict["automated_trade_execution_criteria"]:
            s04_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is NOT active for Strategy 04. Trailing Stop logic (if globally enabled) would not activate via PT for S04."
        return json.dumps(s04_dict, indent=2)