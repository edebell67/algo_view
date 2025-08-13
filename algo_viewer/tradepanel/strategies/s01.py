# FILE: tradepanel/strategies/s01.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy01(BaseStrategy):
    name = "Strategy 01"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            self.buy_limit_pct = float(config.get('buy_response_limit_var', "75")) / 100.0
            self.sell_limit_pct = float(config.get('sell_response_limit_var', "75")) / 100.0
        except ValueError:
            self.buy_limit_pct = 0.75
            self.sell_limit_pct = 0.75
            self.logger.warning("Invalid limit percentage in config, using default 75%.")

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # --- MODIFICATION START: 2025-07-24 ---
        # Added detailed tradeflow logging for transcript
        tradeflow.info("s01_evaluation_start", {
            'buy_open_total': tm.block0_buy_open_total_trades,
            'buy_open_positive': tm.block0_buy_open_positive_trades,
            'sell_open_total': tm.block0_sell_open_total_trades,
            'sell_open_positive': tm.block0_sell_open_positive_trades,
            'buy_limit_pct': self.buy_limit_pct,
            'sell_limit_pct': self.sell_limit_pct
        })
        # --- MODIFICATION END: 2025-07-24 ---

        # Limit Breach Logic (S01)
        if tm.block0_buy_open_total_trades > 0 and \
           (tm.block0_buy_open_positive_trades / tm.block0_buy_open_total_trades) > self.buy_limit_pct:
            prompt_key = f"s01_buy_limit_{tm.block0_buy_open_positive_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info(f"{self.name}: Buy limit exceeded. Pos: {tm.block0_buy_open_positive_trades}, Tot: {tm.block0_buy_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
                'b0_buy_open_tot': tm.block0_buy_open_total_trades,
                'buy_limit_cfg': self.buy_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s01_buy_limit_breach", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s01_buy_limit_breach", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_buy_limit",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S01 Buy Limit Exceeded",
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
            prompt_key = f"s01_sell_limit_{tm.block0_sell_open_positive_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info(f"{self.name}: Sell limit exceeded. Pos: {tm.block0_sell_open_positive_trades}, Tot: {tm.block0_sell_open_total_trades}")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
                'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                'sell_limit_cfg': self.sell_limit_pct * 100
            })
            log_details = {'strategy': self.name, 'event': "s01_sell_limit_breach", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s01_sell_limit_breach", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_sell_limit",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S01 Sell Limit Exceeded",
                                                           f"Sell(Open)Pos > {self.sell_limit_pct*100:.0f}% threshold.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_sell_limit_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # Zero-Opposing Logic (S01)
        for trade_info in list(tm.active_trades_list):
            trade_id = trade_info['id']
            if trade_info['type'] == 'buy' and tm.block0_sell_open_positive_trades == 0:
                prompt_key = f"s01_zero_opp_buy_{trade_id}"
                self.logger.info(f"{self.name}: Zero-opposing for BUY trade {trade_id}. Sell(Open)Pos is 0.")

                intended_action = "CLOSE"
                if reverse_trade_active:
                    intended_action = "BUY"

                close_vars = self._get_common_entry_log_vars()
                close_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'buy', 'b0_sell_open_pos': 0})
                close_log_details = {'reason': "ZeroOpp_S01_Buy_Close", 'strategy_at_close': self.name, 'variables': close_vars}

                entry_vars = self._get_common_entry_log_vars()
                entry_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'buy', 'b0_sell_open_pos': 0})
                entry_log_details = {'strategy': self.name, 'event': "ZeroOpp_S01_Buy_NewBuy", 'variables': entry_vars}
                # 2025-07-24: Added for transcript feature
                tradeflow.info("s01_zero_opp_buy", {'variables': entry_vars})

                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if intended_action == "CLOSE":
                        if tm.execute_close_trade(
                                trade_info,
                                config=self.config,  # MODIFIED
                                close_log_details=close_log_details):
                            action_taken = True
                    elif intended_action == "BUY":
                        if tm.execute_automated_buy_trade(
                                config=self.config,  # MODIFIED
                                triggered_by=f"{self.name.lower()}_zeroopp_new_buy",
                                entry_log_details=entry_log_details):
                            action_taken = True
                else:
                    msg_action = "CLOSE existing BUY trade" if intended_action == "CLOSE" else "OPEN NEW BUY trade (due to global Reverse)"
                    if self.ui_proxy.request_user_confirmation("S01 Zero Opposing Sell",
                                                               f"Active BUY trade exists, but Sell(Open)Pos is 0.\n{msg_action}?"):
                        if intended_action == "CLOSE":
                            if tm.execute_close_trade(
                                    trade_info,
                                    config=self.config,  # MODIFIED
                                    close_log_details=close_log_details):
                                action_taken = True
                        elif intended_action == "BUY":
                            if tm.execute_automated_buy_trade(
                                    config=self.config,  # MODIFIED
                                    triggered_by=f"{self.name.lower()}_zeroopp_new_buy_manual",
                                    entry_log_details=entry_log_details):
                                action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

            elif trade_info['type'] == 'sell' and tm.block0_buy_open_positive_trades == 0:
                prompt_key = f"s01_zero_opp_sell_{trade_id}"
                self.logger.info(f"{self.name}: Zero-opposing for SELL trade {trade_id}. Buy(Open)Pos is 0.")

                intended_action = "CLOSE"
                if reverse_trade_active:
                    intended_action = "SELL"

                close_vars = self._get_common_entry_log_vars()
                close_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'sell', 'b0_buy_open_pos': 0})
                close_log_details = {'reason': "ZeroOpp_S01_Sell_Close", 'strategy_at_close': self.name, 'variables': close_vars}

                entry_vars = self._get_common_entry_log_vars()
                entry_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'sell', 'b0_buy_open_pos': 0})
                entry_log_details = {'strategy': self.name, 'event': "ZeroOpp_S01_Sell_NewSell", 'variables': entry_vars}
                # 2025-07-24: Added for transcript feature
                tradeflow.info("s01_zero_opp_sell", {'variables': entry_vars})

                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if intended_action == "CLOSE":
                        if tm.execute_close_trade(
                                trade_info,
                                config=self.config,  # MODIFIED
                                close_log_details=close_log_details):
                            action_taken = True
                    elif intended_action == "SELL":
                        if tm.execute_automated_sell_trade(
                                config=self.config,  # MODIFIED
                                triggered_by=f"{self.name.lower()}_zeroopp_new_sell",
                                entry_log_details=entry_log_details):
                            action_taken = True
                else:
                    msg_action = "CLOSE existing SELL trade" if intended_action == "CLOSE" else "OPEN NEW SELL trade (due to global Reverse)"
                    if self.ui_proxy.request_user_confirmation("S01 Zero Opposing Buy",
                                                               f"Active SELL trade exists, but Buy(Open)Pos is 0.\n{msg_action}?"):
                        if intended_action == "CLOSE":
                            if tm.execute_close_trade(
                                    trade_info,
                                    config=self.config,  # MODIFIED
                                    close_log_details=close_log_details):
                                action_taken = True
                        elif intended_action == "SELL":
                            if tm.execute_automated_sell_trade(
                                    config=self.config,  # MODIFIED
                                    triggered_by=f"{self.name.lower()}_zeroopp_new_sell_manual",
                                    entry_log_details=entry_log_details):
                                action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True
        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s01_limit_breach = {
            "note_on_limit_breach": "S01/S02: Action is based on intended counter-trade. Global 'Reverse Trade' applied.",
            "scenario_buy_limit_exceeded": {
                "triggering_conditions": [ "block0_buy_open_positive > threshold" ],
                "intended_action_pre_global_reverse_trade": "SELL",
                "outcome": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            },
            "scenario_sell_limit_exceeded": {
                "triggering_conditions": [ "block0_sell_open_positive > threshold" ],
                "intended_action_pre_global_reverse_trade": "BUY",
                "outcome": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC}
            }
        }
        s01_zero_opposing = {
            "note_on_zero_opposing": "S01: If existing trade & no opposing activity, action depends on global 'Reverse Trade'.",
            "scenario_active_buy_no_positive_sells": {
                "triggering_condition": "block0_sell_open_positive_trades == 0",
                "action_if_reverse_off": "CLOSE_TRADE",
                "action_if_reverse_on_intended_trade": "BUY",
                "outcome_close": {"action_type": "EXECUTE_CLOSE_TRADE"},
                "outcome_open": {"action_type": "EXECUTE_BUY_TRADE (New)", "execution_prerequisites": PREREQ_BUY_DESC}
            },
            "scenario_active_sell_no_positive_buys": {
                "triggering_condition": "block0_buy_open_positive_trades == 0",
                "action_if_reverse_off": "CLOSE_TRADE",
                "action_if_reverse_on_intended_trade": "SELL",
                "outcome_close": {"action_type": "EXECUTE_CLOSE_TRADE"},
                "outcome_open": {"action_type": "EXECUTE_SELL_TRADE (New)", "execution_prerequisites": PREREQ_SELL_DESC}
            }
        }
        s01_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s01_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"] = s01_limit_breach
        s01_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"] = s01_zero_opposing
        s01_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S01: Limit breach (subject to global Reverse). Zero-opposing: if Reverse OFF -> Close; if Reverse ON -> Open new trade (subject to global Reverse). Stop-loss. (Profit Target section shown but not active for S01)."
        if "actions_due_to_profit_target_trigger" in s01_dict["automated_trade_execution_criteria"]:
            s01_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is NOT active for Strategy 01. Trailing Stop logic (if globally enabled) would not activate via PT for S01."
        return json.dumps(s01_dict, indent=2)