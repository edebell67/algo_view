# FILE: tradepanel/strategies/s012.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL, StrategyRestriction
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy012(BaseStrategy):
    name = "Strategy 012"
    trade_restriction: Optional[StrategyRestriction] = "BUY_ONLY"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            # Use different config keys for S012 if its target ratios are meant to be distinct from S01's limits
            # For now, assuming they might use the same UI elements 'buy_response_limit_var' but with different defaults.
            self.buy_target_ratio_pct = float(config.get('buy_response_limit_var', "15")) / 100.0
            self.sell_target_ratio_pct = float(config.get('sell_response_limit_var', "15")) / 100.0
        except ValueError:
            self.buy_target_ratio_pct = 0.15
            self.sell_target_ratio_pct = 0.15
            self.logger.warning(f"Invalid target ratio percentage in config for {self.name}, using default 15%.")

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # Ratio Below Target Logic (S012)
        if tm.block0_buy_open_total_trades > 0:
            if tm.block0_buy_open_positive_trades > 0:
                current_buy_ratio = tm.block0_buy_open_positive_trades / tm.block0_buy_open_total_trades
                if current_buy_ratio < self.buy_target_ratio_pct:
                    prompt_key = f"s012_buy_ratio_target_range_{tm.block0_buy_open_positive_trades}_{tm.block0_buy_open_total_trades}"
                    self.logger.info(f"{self.name}: Buy ratio in target range. Pos: {tm.block0_buy_open_positive_trades}, Tot: {tm.block0_buy_open_total_trades}, Ratio: {current_buy_ratio*100:.2f}% (0% < Ratio < {self.buy_target_ratio_pct*100:.0f}%)")
                    # 2025-07-24: Sending pre-trade execution event to UI transcript
                    tradeflow.info("s012_buy_ratio_in_target_range", {
                        "strategy_name": self.name,
                        "buy_pos": tm.block0_buy_open_positive_trades,
                        "buy_tot": tm.block0_buy_open_total_trades,
                        "current_buy_ratio": current_buy_ratio * 100,
                        "target_ratio": self.buy_target_ratio_pct * 100
                    })
                    entry_vars = self._get_common_entry_log_vars()
                    entry_vars.update({
                        'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
                        'b0_buy_open_tot': tm.block0_buy_open_total_trades,
                        'buy_target_ratio_cfg': self.buy_target_ratio_pct * 100,
                        'current_buy_ratio': current_buy_ratio * 100
                    })
                    log_details = {'strategy': self.name, 'event': "s012_buy_ratio_in_target_range", 'variables': entry_vars}
                    if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                        if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_ratio_range", entry_log_details=log_details): # MODIFIED
                            action_taken = True
                    else:
                        final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                        if self.ui_proxy.request_user_confirmation(f"{self.name} Buy Ratio Low",
                                                                   f"Buy(Open)Pos ratio ({current_buy_ratio*100:.1f}%) is > 0% and < {self.buy_target_ratio_pct*100:.0f}% threshold.\nExecute {final_action_desc} trade?"):
                            if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_buy_ratio_range_manual", entry_log_details=log_details): # MODIFIED
                                action_taken = True
                    tm.add_to_prompted_ids_this_cycle(prompt_key)
                    if action_taken: return True

        if tm.block0_sell_open_total_trades > 0:
            if tm.block0_sell_open_positive_trades > 0:
                current_sell_ratio = tm.block0_sell_open_positive_trades / tm.block0_sell_open_total_trades
                if current_sell_ratio < self.sell_target_ratio_pct:
                    prompt_key = f"s012_sell_ratio_target_range_{tm.block0_sell_open_positive_trades}_{tm.block0_sell_open_total_trades}"
                    self.logger.info(f"{self.name}: Sell ratio in target range. Pos: {tm.block0_sell_open_positive_trades}, Tot: {tm.block0_sell_open_total_trades}, Ratio: {current_sell_ratio*100:.2f}% (0% < Ratio < {self.sell_target_ratio_pct*100:.0f}%)")
                    # 2025-07-24: Sending pre-trade execution event to UI transcript
                    tradeflow.info("s012_sell_ratio_in_target_range", {
                        "strategy_name": self.name,
                        "sell_pos": tm.block0_sell_open_positive_trades,
                        "sell_tot": tm.block0_sell_open_total_trades,
                        "current_sell_ratio": current_sell_ratio * 100,
                        "target_ratio": self.sell_target_ratio_pct * 100
                    })
                    entry_vars = self._get_common_entry_log_vars()
                    entry_vars.update({
                        'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
                        'b0_sell_open_tot': tm.block0_sell_open_total_trades,
                        'sell_target_ratio_cfg': self.sell_target_ratio_pct * 100,
                        'current_sell_ratio': current_sell_ratio * 100
                    })
                    log_details = {'strategy': self.name, 'event': "s012_sell_ratio_in_target_range", 'variables': entry_vars}
                    if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                        if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_ratio_range", entry_log_details=log_details): # MODIFIED
                            action_taken = True
                    else:
                        final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                        if self.ui_proxy.request_user_confirmation(f"{self.name} Sell Ratio Low",
                                                                   f"Sell(Open)Pos ratio ({current_sell_ratio*100:.1f}%) is > 0% and < {self.sell_target_ratio_pct*100:.0f}% threshold.\nExecute {final_action_desc} trade?"):
                            if final_action_desc == "BUY":
                                if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_ratio_range_manual", entry_log_details=log_details): # MODIFIED
                                    action_taken = True
                            elif final_action_desc == "SELL": # This branch might be blocked by BUY_ONLY if not handled by TM
                                if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_sell_ratio_range_manual_reversed", entry_log_details=log_details): # MODIFIED
                                    action_taken = True
                    tm.add_to_prompted_ids_this_cycle(prompt_key)
                    if action_taken: return True

        # Zero-Opposing Logic (S01 / S012)
        for trade_info in list(tm.active_gbp_trades_list):
            trade_id = trade_info['id']
            if trade_info['type'] == 'buy' and tm.block0_sell_open_positive_trades == 0:
                prompt_key = f"s012_zero_opp_buy_{trade_id}"
                self.logger.info(f"{self.name}: Zero-opposing for BUY trade {trade_id}. Sell(Open)Pos is 0.")
                intended_action = "CLOSE"
                if reverse_trade_active: intended_action = "BUY"
                close_vars = self._get_common_entry_log_vars(); close_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'buy', 'b0_sell_open_pos': 0})
                close_log_details = {'reason': f"ZeroOpp_{self.name}_Buy_Close", 'strategy_at_close': self.name, 'variables': close_vars}
                entry_vars = self._get_common_entry_log_vars(); entry_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'buy', 'b0_sell_open_pos': 0})
                entry_log_details = {'strategy': self.name, 'event': f"ZeroOpp_{self.name}_Buy_NewBuy", 'variables': entry_vars}
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if intended_action == "CLOSE":
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=close_log_details): action_taken = True # MODIFIED
                    elif intended_action == "BUY":
                        if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_zeroopp_new_buy", entry_log_details=entry_log_details): action_taken = True # MODIFIED
                else:
                    msg_action = "CLOSE existing BUY trade" if intended_action == "CLOSE" else "OPEN NEW BUY trade (due to global Reverse)"
                    if self.ui_proxy.request_user_confirmation(f"{self.name} Zero Opposing Sell", f"Active BUY trade exists, but Sell(Open)Pos is 0.\n{msg_action}?"):
                        if intended_action == "CLOSE":
                            if tm.execute_close_trade(trade_info, config=self.config, close_log_details=close_log_details): action_taken = True # MODIFIED
                        elif intended_action == "BUY":
                            if tm.execute_automated_buy_trade(config=self.config, triggered_by=f"{self.name.lower()}_zeroopp_new_buy_manual", entry_log_details=entry_log_details): action_taken = True # MODIFIED
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True

            elif trade_info['type'] == 'sell' and tm.block0_buy_open_positive_trades == 0:
                prompt_key = f"s012_zero_opp_sell_{trade_id}"
                self.logger.info(f"{self.name}: Zero-opposing for SELL trade {trade_id}. Buy(Open)Pos is 0.")
                intended_action = "CLOSE"
                if reverse_trade_active: intended_action = "SELL"
                close_vars = self._get_common_entry_log_vars(); close_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'sell', 'b0_buy_open_pos': 0})
                close_log_details = {'reason': f"ZeroOpp_{self.name}_Sell_Close", 'strategy_at_close': self.name, 'variables': close_vars}
                entry_vars = self._get_common_entry_log_vars(); entry_vars.update({'orig_trade_id': trade_id, 'orig_trade_type': 'sell', 'b0_buy_open_pos': 0})
                entry_log_details = {'strategy': self.name, 'event': f"ZeroOpp_{self.name}_Sell_NewSell", 'variables': entry_vars}
                if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                    if intended_action == "CLOSE":
                        if tm.execute_close_trade(trade_info, config=self.config, close_log_details=close_log_details): action_taken = True # MODIFIED
                    elif intended_action == "SELL": # This branch might be blocked by BUY_ONLY if not handled by TM
                        if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_zeroopp_new_sell", entry_log_details=entry_log_details): action_taken = True # MODIFIED
                else:
                    msg_action = "CLOSE existing SELL trade" if intended_action == "CLOSE" else "OPEN NEW SELL trade (due to global Reverse)"
                    if self.ui_proxy.request_user_confirmation(f"{self.name} Zero Opposing Buy", f"Active SELL trade exists, but Buy(Open)Pos is 0.\n{msg_action}?"):
                        if intended_action == "CLOSE":
                            if tm.execute_close_trade(trade_info, config=self.config, close_log_details=close_log_details): action_taken = True # MODIFIED
                        elif intended_action == "SELL": # This branch might be blocked by BUY_ONLY if not handled by TM
                            if tm.execute_automated_sell_trade(config=self.config, triggered_by=f"{self.name.lower()}_zeroopp_new_sell_manual", entry_log_details=entry_log_details): action_taken = True # MODIFIED
                tm.add_to_prompted_ids_this_cycle(prompt_key)
                if action_taken: return True
        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s012_ratio_in_target_range = {
            "note_on_ratio_in_target_range": f"{cls.name}: Action is based on intended counter-trade when trade type's positive ratio is > 0% AND BELOW the configured target. Global 'Reverse Trade' applied. THIS STRATEGY IS BUY-ONLY.",
            "scenario_buy_ratio_in_target_range": {
                "triggering_conditions": [ "0% < block0_buy_open_positive_ratio < configured_buy_target_ratio_pct" ],
                "intended_action_pre_global_reverse_trade": "SELL (Will be blocked if BUY_ONLY restriction active)",
                "outcome": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            },
            "scenario_sell_ratio_in_target_range": {
                "triggering_conditions": [ "0% < block0_sell_open_positive_ratio < configured_sell_target_ratio_pct" ],
                "intended_action_pre_global_reverse_trade": "BUY",
                "outcome": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC}
            }
        }
        s012_zero_opposing = {
            "note_on_zero_opposing": f"{cls.name}: If existing trade & no opposing activity, action depends on global 'Reverse Trade'. BUY_ONLY restriction applies to new trades.",
            "scenario_active_buy_no_positive_sells": { "triggering_condition": "block0_sell_open_positive_trades == 0", "action_if_reverse_off": "CLOSE_TRADE", "action_if_reverse_on_intended_trade": "BUY", "outcome_close": {"action_type": "EXECUTE_CLOSE_TRADE"}, "outcome_open": {"action_type": "EXECUTE_BUY_TRADE (New)", "execution_prerequisites": PREREQ_BUY_DESC}},
            "scenario_active_sell_no_positive_buys": { "triggering_condition": "block0_buy_open_positive_trades == 0", "action_if_reverse_off": "CLOSE_TRADE", "action_if_reverse_on_intended_trade": "SELL (Will be blocked if BUY_ONLY restriction active)", "outcome_close": {"action_type": "EXECUTE_CLOSE_TRADE"}, "outcome_open": {"action_type": "EXECUTE_SELL_TRADE (New)", "execution_prerequisites": PREREQ_SELL_DESC}}
        }
        s012_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))
        s012_dict["strategy_name"] = cls.name
        s012_dict["strategy_id"] = cls.__name__
        s012_dict["trade_restriction"] = cls.trade_restriction
        s012_dict["automated_trade_execution_criteria"]["actions_due_to_ratio_in_target_range"] = s012_ratio_in_target_range
        s012_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"] = s012_zero_opposing
        s012_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = (
            f"{cls.name}: Positive ratio > 0% and < target (subject to global Reverse). "
            f"Zero-opposing: if Reverse OFF -> Close; if Reverse ON -> Open new trade (subject to global Reverse). "
            f"Stop-loss. (Profit Target section shown but not active for {cls.name}). "
            f"IMPORTANT: This strategy operates in BUY-ONLY mode."
        )
        if "actions_due_to_profit_target_trigger" in s012_dict["automated_trade_execution_criteria"]:
            s012_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = f"Profit Target is NOT active for {cls.name}. Trailing Stop logic (if globally enabled) would not activate via PT for {cls.name}."
        # S012 does not use S01/S02 limit breach logic, remove if copied
        if "actions_due_to_limit_breach" in s012_dict["automated_trade_execution_criteria"]:
            del s012_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]

        return json.dumps(s012_dict, indent=2)