# FILE: tradepanel/strategies/s06.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel.constants import DEFAULT_S06_MIN_DIFF # Assuming this constant exists and is correctly imported
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

class Strategy06Base(BaseStrategy):
    """Base for S06 and S062, handles common logic like min_diff."""
    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            self.s06_min_diff = int(config.get('s06_min_diff_var', DEFAULT_S06_MIN_DIFF))
            if self.s06_min_diff < 0: self.s06_min_diff = 0
        except ValueError:
            self.s06_min_diff = int(DEFAULT_S06_MIN_DIFF)
            self.logger.warning(f"Invalid S06 min_diff, using default {self.s06_min_diff}.")

@BaseStrategy.register_strategy()
class Strategy06(Strategy06Base):
    name = "Strategy 06"

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        s06_buy_entry_cond = tm.block0_buy_open_total_trades > (tm.block0_sell_open_total_trades + self.s06_min_diff)
        s06_sell_entry_cond = tm.block0_sell_open_total_trades > (tm.block0_buy_open_total_trades + self.s06_min_diff)

        # S06 Close Logic
        for trade_info in list(tm.active_trades_list):
            trade_id = trade_info['id']
            entry_strategy = trade_info.get('entry_log_details', {}).get('strategy')
            if entry_strategy != self.name: continue

            if trade_info['type'] == 'buy' and s06_sell_entry_cond:
                prompt_key = f"s06_close_buy_{trade_id}_{tm.block0_sell_open_total_trades}_{tm.block0_buy_open_total_trades}"
                self.logger.info(f"{self.name}: CLOSE active BUY {trade_id} (S06 Sell entry cond met).")
                # 2025-07-24: Sending pre-trade execution event to UI transcript
                tradeflow.info("s06_close_buy_reversal", {
                    "strategy_name": self.name,
                    "trade_id": trade_id,
                    "sell_open_total": tm.block0_sell_open_total_trades,
                    "buy_open_total": tm.block0_buy_open_total_trades,
                    "min_diff": self.s06_min_diff
                })
                close_vars = self._get_common_entry_log_vars()
                close_vars.update({
                    'b0_buy_open_tot': tm.block0_buy_open_total_trades, 'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                    's06_min_diff_cfg': self.s06_min_diff, 'orig_trade_id': trade_id
                })
                log_details_close = {'reason': "S06_ReversalClose_Buy", 'strategy_at_close': self.name, 'variables': close_vars}
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                        action_taken = True
                else:
                    if self.ui_proxy.request_user_confirmation("S06 Close BUY Signal",
                                                               f"S06 Close BUY: SellOpenTotal > (BuyOpenTotal + MinDiff).\nClose active S06 BUY trade {trade_id}?"):
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                            action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

            elif trade_info['type'] == 'sell' and s06_buy_entry_cond:
                prompt_key = f"s06_close_sell_{trade_id}_{tm.block0_buy_open_total_trades}_{tm.block0_sell_open_total_trades}"
                self.logger.info(f"{self.name}: CLOSE active SELL {trade_id} (S06 Buy entry cond met).")
                # 2025-07-24: Sending pre-trade execution event to UI transcript
                tradeflow.info("s06_close_sell_reversal", {
                    "strategy_name": self.name,
                    "trade_id": trade_id,
                    "buy_open_total": tm.block0_buy_open_total_trades,
                    "sell_open_total": tm.block0_sell_open_total_trades,
                    "min_diff": self.s06_min_diff
                })
                close_vars = self._get_common_entry_log_vars()
                close_vars.update({
                    'b0_buy_open_tot': tm.block0_buy_open_total_trades, 'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                    's06_min_diff_cfg': self.s06_min_diff, 'orig_trade_id': trade_id
                })
                log_details_close = {'reason': "S06_ReversalClose_Sell", 'strategy_at_close': self.name, 'variables': close_vars}
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                        action_taken = True
                else:
                    if self.ui_proxy.request_user_confirmation("S06 Close SELL Signal",
                                                               f"S06 Close SELL: BuyOpenTotal > (SellOpenTotal + MinDiff).\nClose active S06 SELL trade {trade_id}?"):
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                            action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

        # S06 Entry Logic
        entry_vars_base = self._get_common_entry_log_vars()
        entry_vars_base.update({
            'b0_buy_open_tot': tm.block0_buy_open_total_trades, 'b0_sell_open_tot': tm.block0_sell_open_total_trades,
            's06_min_diff_cfg': self.s06_min_diff
        })

        if s06_buy_entry_cond:
            prompt_key = f"s06_entry_buy_{tm.block0_buy_open_total_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info(f"{self.name}: BUY entry condition met.")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s06_buy_entry_condition_met", {
                "strategy_name": self.name,
                "buy_open_total": tm.block0_buy_open_total_trades,
                "sell_open_total": tm.block0_sell_open_total_trades,
                "min_diff": self.s06_min_diff
            })
            log_details_entry = {'strategy': self.name, 'event': "s06_buy_entry", 'variables': entry_vars_base.copy()}
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_entry", entry_log_details=log_details_entry): # MODIFIED
                    action_taken = True
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S06 BUY Entry Signal",
                                                           f"S06 BUY Entry: BuyOpenTotal > (SellOpenTotal + MinDiff).\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_entry_manual", entry_log_details=log_details_entry): # MODIFIED
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        if s06_sell_entry_cond:
            prompt_key = f"s06_entry_sell_{tm.block0_sell_open_total_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info(f"{self.name}: SELL entry condition met.")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s06_sell_entry_condition_met", {
                "strategy_name": self.name,
                "sell_open_total": tm.block0_sell_open_total_trades,
                "buy_open_total": tm.block0_buy_open_total_trades,
                "min_diff": self.s06_min_diff
            })
            log_details_entry = {'strategy': self.name, 'event': "s06_sell_entry", 'variables': entry_vars_base.copy()}
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_entry", entry_log_details=log_details_entry): # MODIFIED
                    action_taken = True
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S06 SELL Entry Signal",
                                                           f"S06 SELL Entry: SellOpenTotal > (BuyOpenTotal + MinDiff).\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_entry_manual", entry_log_details=log_details_entry): # MODIFIED
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s06_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s06_custom_criteria = {
            "note_on_s06_actions": "S06: Entry based on block0_open_buy_total vs (block0_sell_open_total + s06_min_diff_value) or vice-versa. Intended ENTRY action IS subject to global 'Reverse Trade'. Close conditions include reversal of entry signal, Stop-loss, or Profit Target (can be trailing if enabled).",
            "entry_criteria": {
                "buy_conditions": ["block0_buy_open_total > (block0_sell_open_total + s06_min_diff_value)"],
                "intended_buy_action_pre_global_reverse_trade": "BUY",
                "outcome_buy": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC},
                "sell_conditions": ["block0_sell_open_total > (block0_buy_open_total + s06_min_diff_value)"],
                "intended_sell_action_pre_global_reverse_trade": "SELL",
                "outcome_sell": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            },
            "close_criteria_specific_to_s06": {
                "note_on_s06_close": "If an active S06 trade exists, it can be closed if the opposing S06 entry condition (with min_diff) is met. This is checked BEFORE new S06 entries. SL/PT also apply. These CLOSE actions are NOT subject to global 'Reverse Trade' or 'Flip Trade'.",
                "close_active_buy_if": {
                    "condition": "S06 Sell Entry condition is met (block0_sell_open_total > (block0_buy_open_total + s06_min_diff_value))",
                    "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active BUY)", "note_on_global_modifiers": "NOT altered by Reverse Trade or Flip Trade."}
                },
                "close_active_sell_if": {
                    "condition": "S06 Buy Entry condition is met (block0_buy_open_total > (block0_sell_open_total + s06_min_diff_value))",
                    "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active SELL)", "note_on_global_modifiers": "NOT altered by Reverse Trade or Flip Trade."}
                }
            }
        }
        s06_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_06_custom_criteria"] = s06_custom_criteria
        s06_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S06: Entry based on open trade counts vs min_diff (subject to global Reverse for entry). Close on S06 entry reversal (with min_diff), Stop-loss, OR Profit Target (can be trailing if enabled). CLOSE actions are NOT subject to global Reverse/Flip."
        s06_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is ACTIVE for Strategy 06. If 'Use Trailing Stop' is enabled, hitting Profit Target activates trailing. 'Protect %' is the percentage of peak profit to protect."
        # S06 does not use limit breach or zero-opposing, remove if copied
        if "actions_due_to_limit_breach" in s06_dict["automated_trade_execution_criteria"]:
            del s06_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s06_dict["automated_trade_execution_criteria"]:
            del s06_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]
        return json.dumps(s06_dict, indent=2)


@BaseStrategy.register_strategy()
class Strategy062(Strategy06Base): # S062 ("Strategy 06 reversed")
    name = "Strategy 062"

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        s06_buy_entry_cond = tm.block0_buy_open_total_trades > (tm.block0_sell_open_total_trades + self.s06_min_diff)
        s06_sell_entry_cond = tm.block0_sell_open_total_trades > (tm.block0_buy_open_total_trades + self.s06_min_diff)

        # S062 Close Logic
        for trade_info in list(tm.active_trades_list):
            trade_id = trade_info['id']
            entry_strategy = trade_info.get('entry_log_details', {}).get('strategy')
            if entry_strategy != self.name: continue

            if trade_info['type'] == 'buy' and s06_buy_entry_cond:
                prompt_key = f"s062_close_buy_{trade_id}_{tm.block0_buy_open_total_trades}_{tm.block0_sell_open_total_trades}"
                self.logger.info(f"{self.name}: CLOSE active BUY {trade_id} (S06 Buy entry cond met).")
                # 2025-07-24: Sending pre-trade execution event to UI transcript
                tradeflow.info("s062_close_buy_reversal", {
                    "strategy_name": self.name,
                    "trade_id": trade_id,
                    "buy_open_total": tm.block0_buy_open_total_trades,
                    "sell_open_total": tm.block0_sell_open_total_trades,
                    "min_diff": self.s06_min_diff
                })
                close_vars = self._get_common_entry_log_vars()
                close_vars.update({
                    'b0_buy_open_tot': tm.block0_buy_open_total_trades, 'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                    's06_min_diff_cfg': self.s06_min_diff, 'orig_trade_id': trade_id
                })
                log_details_close = {'reason': "S062_ReversalClose_Buy", 'strategy_at_close': self.name, 'variables': close_vars}
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                        action_taken = True
                else:
                    if self.ui_proxy.request_user_confirmation("S062 Close BUY Signal",
                                                               f"S062 Close BUY: BuyOpenTotal > (SellOpenTotal + MinDiff).\nClose active S062 BUY trade {trade_id}?"):
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                            action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

            elif trade_info['type'] == 'sell' and s06_sell_entry_cond:
                prompt_key = f"s062_close_sell_{trade_id}_{tm.block0_sell_open_total_trades}_{tm.block0_buy_open_total_trades}"
                self.logger.info(f"{self.name}: CLOSE active SELL {trade_id} (S06 Sell entry cond met).")
                close_vars = self._get_common_entry_log_vars()
                close_vars.update({
                    'b0_buy_open_tot': tm.block0_buy_open_total_trades, 'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                    's06_min_diff_cfg': self.s06_min_diff, 'orig_trade_id': trade_id
                })
                log_details_close = {'reason': "S062_ReversalClose_Sell", 'strategy_at_close': self.name, 'variables': close_vars}
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                        action_taken = True
                else:
                    if self.ui_proxy.request_user_confirmation("S062 Close SELL Signal",
                                                               f"S062 Close SELL: SellOpenTotal > (BuyOpenTotal + MinDiff).\nClose active S062 SELL trade {trade_id}?"):
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=log_details_close): # MODIFIED
                            action_taken = True
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

        # S062 Entry Logic
        entry_vars_base = self._get_common_entry_log_vars()
        entry_vars_base.update({
            'b0_buy_open_tot': tm.block0_buy_open_total_trades, 'b0_sell_open_tot': tm.block0_sell_open_total_trades,
            's06_min_diff_cfg': self.s06_min_diff
        })

        if s06_buy_entry_cond: # S06 Buy condition met -> S062 SELL
            prompt_key = f"s062_entry_sell_on_s06buy_{tm.block0_buy_open_total_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info(f"{self.name}: SELL entry condition (S06 Buy cond met).")
            log_details_entry = {'strategy': self.name, 'event': "s062_sell_entry_reversed_s06buy", 'variables': entry_vars_base.copy()}
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_entry_rev", entry_log_details=log_details_entry): # MODIFIED
                    action_taken = True
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S062 SELL Entry Signal (on S06 Buy cond)",
                                                           f"S062 SELL Entry: BuyOpenTotal > (SellOpenTotal + MinDiff).\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_entry_rev_manual", entry_log_details=log_details_entry): # MODIFIED
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        if s06_sell_entry_cond: # S06 Sell condition met -> S062 BUY
            prompt_key = f"s062_entry_buy_on_s06sell_{tm.block0_sell_open_total_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info(f"{self.name}: BUY entry condition (S06 Sell cond met).")
            log_details_entry = {'strategy': self.name, 'event': "s062_buy_entry_reversed_s06sell", 'variables': entry_vars_base.copy()}
            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_entry_rev", entry_log_details=log_details_entry): # MODIFIED
                    action_taken = True
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S062 BUY Entry Signal (on S06 Sell cond)",
                                                           f"S062 BUY Entry: SellOpenTotal > (BuyOpenTotal + MinDiff).\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_entry_rev_manual", entry_log_details=log_details_entry): # MODIFIED
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s062_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s062_custom_criteria = {
            "note_on_s062_actions": "S062: Reversed logic of S06. Entry is reversed (subject to global Reverse). Close conditions are based on S06's original entry signals (NOT subject to global Reverse/Flip for close).",
            "entry_criteria": { # S062 entries are inverse of S06
                "buy_conditions_s062_sell": ["block0_buy_open_total > (block0_sell_open_total + s06_min_diff_value)"], # S06 Buy cond
                "intended_s062_action_if_s06_buy_cond": "SELL",
                "sell_conditions_s062_buy": ["block0_sell_open_total > (block0_buy_open_total + s06_min_diff_value)"], # S06 Sell cond
                "intended_s062_action_if_s06_sell_cond": "BUY",
                "outcome_s062_sell": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC},
                "outcome_s062_buy": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC}
            },
            "close_criteria_specific_to_s062": {
                "note_on_s062_close": "If an active S062 trade exists, it can be closed if the original S06 entry condition for the *same direction* is met. This is checked BEFORE new S062 entries. SL/PT also apply. These CLOSE actions are NOT subject to global 'Reverse Trade' or 'Flip Trade'.",
                "close_active_s062_buy_if": { # Active S062 Buy
                    "condition": "S06 Buy Entry condition is met (block0_buy_open_total > (block0_sell_open_total + s06_min_diff_value))",
                    "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active S062 BUY)", "note_on_global_modifiers": "NOT altered by Reverse Trade or Flip Trade."}
                },
                "close_active_s062_sell_if": { # Active S062 Sell
                    "condition": "S06 Sell Entry condition is met (block0_sell_open_total > (block0_buy_open_total + s06_min_diff_value))",
                    "outcome": {"action_type": "EXECUTE_CLOSE_TRADE (active S062 SELL)", "note_on_global_modifiers": "NOT altered by Reverse Trade or Flip Trade."}
                }
            }
        }
        s062_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_062_custom_criteria"] = s062_custom_criteria
        s062_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S062: Reversed S06. Entry is reversed (subject to global Reverse). Close on original S06 entry condition for same direction (NOT subject to global Reverse/Flip). Stop-loss, OR Profit Target (can be trailing if enabled)."
        s062_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is ACTIVE for Strategy 062. If 'Use Trailing Stop' is enabled, hitting Profit Target activates trailing. 'Protect %' is the percentage of peak profit to protect."
        # S062 does not use limit breach or zero-opposing, remove if copied
        if "actions_due_to_limit_breach" in s062_dict["automated_trade_execution_criteria"]:
            del s062_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s062_dict["automated_trade_execution_criteria"]:
            del s062_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]
        return json.dumps(s062_dict, indent=2)