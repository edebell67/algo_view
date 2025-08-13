# FILE: tradepanel/strategies/s07.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel import constants, utils
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy07(BaseStrategy):
    name = "Strategy 07"

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)
        
        # --- NEW: Get the threshold from the UI, with a fallback to the constant ---
        try:
            s07_threshold = int(self.config.get('s07_pos_trade_threshold_var', constants.DEFAULT_S07_UI_THRESHOLD))
        except (ValueError, TypeError):
            s07_threshold = constants.DEFAULT_S07_UI_THRESHOLD
        
        # S07 Close Logic (Preserved but updated to match new entry logic)
        for trade_info in list(tm.active_trades_list):
            trade_id = trade_info['id']
            entry_strategy = trade_info.get('entry_log_details', {}).get('strategy')
            if entry_strategy != self.name: continue

            close_vars_base = self._get_common_entry_log_vars()
            close_vars_base.update({
                'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
                'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
                'orig_trade_id': trade_id,
                'orig_trade_guid': trade_info.get('guid', 'NOGUID')
            })

            # Close an active S07 BUY if it no longer meets the dominance condition
            if trade_info['type'] == 'buy' and (
                tm.block0_buy_open_positive_trades <= tm.block0_sell_open_positive_trades and
                tm.block0_buy_open_total_trades > 0 and tm.block0_sell_open_total_trades > 0
            ):
                prompt_key = f"s07_close_buy_imb_{trade_id}_{tm.block0_buy_open_positive_trades}_{tm.block0_sell_open_positive_trades}"
                self.logger.info(f"{self.name}: DOMINANCE LOST for active BUY {trade_id} (BuyPos <= SellPos).")
                # 2025-07-24: Sending pre-trade execution event to UI transcript
                tradeflow.info("s07_dominance_lost_buy", {
                    "strategy_name": self.name,
                    "trade_id": trade_id,
                    "buy_pos": tm.block0_buy_open_positive_trades,
                    "sell_pos": tm.block0_sell_open_positive_trades
                })
                log_details_close = {'reason': "S07_DominanceLost_Buy", 'strategy_at_close': self.name, 'variables': close_vars_base.copy()}
                
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close):
                        action_taken = True
                else:
                    if self.ui_proxy.request_user_confirmation("S07 Dominance Lost (BUY)",
                                                               f"S07 Dominance Lost: BuyPos ({tm.block0_buy_open_positive_trades}) <= SellPos ({tm.block0_sell_open_positive_trades}).\nClose active S07 BUY trade {trade_id}?"):
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close):
                            action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

            # Close an active S07 SELL if it no longer meets the dominance condition
            elif trade_info['type'] == 'sell' and (
                tm.block0_buy_open_positive_trades >= tm.block0_sell_open_positive_trades and
                tm.block0_buy_open_total_trades > 0 and tm.block0_sell_open_total_trades > 0
            ):
                prompt_key = f"s07_close_sell_imb_{trade_id}_{tm.block0_buy_open_positive_trades}_{tm.block0_sell_open_positive_trades}"
                self.logger.info(f"{self.name}: DOMINANCE LOST for active SELL {trade_id} (BuyPos >= SellPos).")
                log_details_close = {'reason': "S07_DominanceLost_Sell", 'strategy_at_close': self.name, 'variables': close_vars_base.copy()}
                
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close):
                        action_taken = True
                else:
                    if self.ui_proxy.request_user_confirmation("S07 Dominance Lost (SELL)",
                                                               f"S07 Dominance Lost: BuyPos ({tm.block0_buy_open_positive_trades}) >= SellPos ({tm.block0_sell_open_positive_trades}).\nClose active S07 SELL trade {trade_id}?"):
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close):
                            action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

        # S07 Entry Logic (Modified)
        tradeflow.info("s07_evaluation_start", {})
        entry_vars_base = self._get_common_entry_log_vars()
        entry_vars_base.update({
            'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
            'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
            's07_pos_trade_threshold': s07_threshold
        })

        # --- MODIFIED: Buy entry condition no longer checks for SellPos == 0 ---
        cond1_buy = tm.block0_buy_open_positive_trades > s07_threshold
        cond2_buy = tm.block0_buy_open_positive_trades > tm.block0_sell_open_positive_trades
        cond3_buy = tm.block0_buy_open_total_trades > 0 and tm.block0_sell_open_total_trades > 0
        s07_buy_entry_cond = cond1_buy and cond2_buy and cond3_buy

        tradeflow.info("s07_buy_check", {
            "cond1_buy_pass": cond1_buy,
            "cond2_buy_pass": cond2_buy,
            "cond3_buy_pass": cond3_buy,
            "buy_pos": tm.block0_buy_open_positive_trades,
            "sell_pos": tm.block0_sell_open_positive_trades,
            "threshold": s07_threshold
        })

        if s07_buy_entry_cond:
            prompt_key = f"s07_entry_buy_{tm.block0_buy_open_positive_trades}_{tm.block0_sell_open_positive_trades}"
            self.logger.info(f"{self.name}: BUY entry condition met (BuyPos > {s07_threshold} AND BuyPos > SellPos).")
            # 2025-07-23: Added for transcript feature
            tradeflow.info("s07_buy_entry", {"variables": entry_vars_base.copy()})
            log_details_entry = {'strategy': self.name, 'event': "s07_buy_entry", 'variables': entry_vars_base.copy()}
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_entry", entry_log_details=log_details_entry):
                    action_taken = True
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S07 BUY Entry Signal",
                                                           f"S07 BUY Entry: BuyPos ({tm.block0_buy_open_positive_trades}) > {s07_threshold} & > SellPos ({tm.block0_sell_open_positive_trades}).\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_entry_manual", entry_log_details=log_details_entry):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: 
                tradeflow.info("s07_buy_executed", {})
                return True

        # --- MODIFIED: Sell entry condition no longer checks for BuyPos == 0 ---
        s07_sell_entry_cond = (
            tm.block0_sell_open_positive_trades > s07_threshold and
            tm.block0_sell_open_positive_trades > tm.block0_buy_open_positive_trades and
            tm.block0_buy_open_total_trades > 0 and tm.block0_sell_open_total_trades > 0
        )
        tm.block0_sell_open_positive_trades > tm.block0_buy_open_positive_trades

        if s07_sell_entry_cond:
            prompt_key = f"s07_entry_sell_{tm.block0_buy_open_positive_trades}_{tm.block0_sell_open_positive_trades}"
            self.logger.info(f"{self.name}: SELL entry condition met (SellPos > {s07_threshold} AND SellPos > BuyPos).")
            # 2025-07-23: Added for transcript feature
            tradeflow.info("s07_sell_entry", {"variables": entry_vars_base.copy()})
            log_details_entry = {'strategy': self.name, 'event': "s07_sell_entry", 'variables': entry_vars_base.copy()}
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_entry", entry_log_details=log_details_entry):
                    action_taken = True
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S07 SELL Entry Signal",
                                                           f"S07 SELL Entry: SellPos ({tm.block0_sell_open_positive_trades}) > {s07_threshold} & > BuyPos ({tm.block0_buy_open_positive_trades}).\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_entry_manual", entry_log_details=log_details_entry):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s07_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        
        # --- MODIFIED: Updated JSON definition to reflect new logic ---
        s07_custom_criteria = {
            "note_on_s07_actions": "S07 is a relative momentum strategy. It enters trades when the number of positive open trades on one side is both above a threshold and greater than the number on the opposing side.",
            "entry_criteria": {
                "buy_conditions": [
                    "block0_buy_open_positive_trades > S07_Thld (from UI)",
                    "block0_buy_open_positive_trades > block0_sell_open_positive_trades"
                ],
                "outcome_buy": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC},
                "sell_conditions": [
                    "block0_sell_open_positive_trades > S07_Thld (from UI)",
                    "block0_sell_open_positive_trades > block0_buy_open_positive_trades"
                ],
                "outcome_sell": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            },
            "close_criteria_specific_to_s07_imbalance": {
                "note_on_s07_imbalance_close": "If an active S07 trade exists, it can be closed if its momentum dominance is lost.",
                "close_active_s07_buy_if": {
                    "condition": "block0_buy_open_positive_trades <= block0_sell_open_positive_trades",
                    "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active S07 BUY)"}
                },
                "close_active_s07_sell_if": {
                    "condition": "block0_sell_open_positive_trades <= block0_buy_open_positive_trades",
                    "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active S07 SELL)"}
                }
            }
        }
        s07_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_07_custom_criteria"] = s07_custom_criteria
        s07_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S07: Entry on relative momentum (e.g., BuyPos > Thld AND BuyPos > SellPos), subject to global Reverse. S07-specific dominance-lost close for its own trades. Standard SL/PT also apply."
        s07_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is ACTIVE for Strategy 07. If 'Use Trailing Stop' is enabled, hitting Profit Target activates trailing. 'Protect %' is the percentage of peak profit to protect."
        
        return json.dumps(s07_dict, indent=2)