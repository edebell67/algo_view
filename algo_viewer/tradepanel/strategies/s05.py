# FILE: tradepanel/strategies/s05.py

import json
from typing import Dict, Any, Optional
from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel.constants import DEFAULT_S05_CLOSED_TRADE_THRESHOLD # Assuming this constant exists and is correctly imported
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

@BaseStrategy.register_strategy()
class Strategy05(BaseStrategy):
    name = "Strategy 05"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            self.s05_threshold = int(config.get('s05_closed_trade_threshold_var', DEFAULT_S05_CLOSED_TRADE_THRESHOLD))
            if self.s05_threshold < 0: self.s05_threshold = 0
        except ValueError:
            self.s05_threshold = int(DEFAULT_S05_CLOSED_TRADE_THRESHOLD) # Default if parsing fails
            self.logger.warning(f"Invalid S05 threshold, using default {self.s05_threshold}.")


    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # --- MODIFICATION START: 2025-07-24 ---
        # Added detailed tradeflow logging for transcript
        tradeflow.info("s05_evaluation_start", {
            'sell_closed_total': tm.block0_sell_closed_total_trades,
            'buy_closed_positive': tm.block0_buy_closed_positive_trades,
            'sell_closed_positive': tm.block0_sell_closed_positive_trades,
            'buy_closed_total': tm.block0_buy_closed_total_trades,
            's05_threshold': self.s05_threshold
        })
        # --- MODIFICATION END: 2025-07-24 ---

        # S05 Entry: SellClosedTotal > threshold AND BuyClosedPos == 0 AND SellClosedPos == 0 -> BUY
        buy_cond_s05 = (tm.block0_sell_closed_total_trades > self.s05_threshold and
                        tm.block0_buy_closed_positive_trades == 0 and
                        tm.block0_sell_closed_positive_trades == 0)

        if buy_cond_s05:
            prompt_key = f"s05_buy_entry_{tm.block0_sell_closed_total_trades}_{self.s05_threshold}"
            self.logger.info(f"{self.name}: BUY condition met. SellClosedTot({tm.block0_sell_closed_total_trades}) > Thresh({self.s05_threshold}), BothPosClosed=0.")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                's05_thresh_cfg': self.s05_threshold,
                'b0_sell_cl_tot': tm.block0_sell_closed_total_trades,
                'b0_buy_cl_pos': tm.block0_buy_closed_positive_trades,
                'b0_sell_cl_pos': tm.block0_sell_closed_positive_trades
            })
            log_details = {'strategy': self.name, 'event': "s05_buy_criteria", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s05_buy_entry", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_buy_criteria",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S05 BUY Signal",
                                                           f"S05 BUY: SellClosed({tm.block0_sell_closed_total_trades}) > Thld({self.s05_threshold}) & BothPosClosed=0.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_buy_criteria_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # S05 Entry: BuyClosedTotal > threshold AND BuyClosedPos == 0 AND SellClosedPos == 0 -> SELL
        sell_cond_s05 = (tm.block0_buy_closed_total_trades > self.s05_threshold and
                         tm.block0_buy_closed_positive_trades == 0 and
                         tm.block0_sell_closed_positive_trades == 0)

        if sell_cond_s05:
            prompt_key = f"s05_sell_entry_{tm.block0_buy_closed_total_trades}_{self.s05_threshold}"
            self.logger.info(f"{self.name}: SELL condition met. BuyClosedTot({tm.block0_buy_closed_total_trades}) > Thresh({self.s05_threshold}), BothPosClosed=0.")

            entry_vars = self._get_common_entry_log_vars()
            entry_vars.update({
                's05_thresh_cfg': self.s05_threshold,
                'b0_buy_cl_tot': tm.block0_buy_closed_total_trades,
                'b0_buy_cl_pos': tm.block0_buy_closed_positive_trades,
                'b0_sell_cl_pos': tm.block0_sell_closed_positive_trades
            })
            log_details = {'strategy': self.name, 'event': "s05_sell_criteria", 'variables': entry_vars}
            # 2025-07-24: Added for transcript feature
            tradeflow.info("s05_sell_entry", {'variables': entry_vars})

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(
                        config=self.config,  # MODIFIED
                        triggered_by=f"{self.name.lower()}_sell_criteria",
                        entry_log_details=log_details):
                    action_taken = True
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S05 SELL Signal",
                                                           f"S05 SELL: BuyClosed({tm.block0_buy_closed_total_trades}) > Thld({self.s05_threshold}) & BothPosClosed=0.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(
                            config=self.config,  # MODIFIED
                            triggered_by=f"{self.name.lower()}_sell_criteria_manual",
                            entry_log_details=log_details):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        return action_taken

    @classmethod
    def get_definition_json(cls) -> str:
        s05_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL)) # Deep copy
        s05_custom_criteria = {
            "note_on_s05_entry": "S05: Uses unique entry criteria based on block0 closed trade stats vs fixed threshold (s05_closed_trade_threshold_var). Intended action IS subject to global 'Reverse Trade'.",
            "buy_criteria": {
                "conditions": ["sell_closed_total_block0 > s05_threshold_value", "buy_closed_positive_block0 == 0", "sell_closed_positive_block0 == 0"],
                "intended_action_pre_global_reverse_trade": "BUY",
                "outcome": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC}
            },
            "sell_criteria": {
                "conditions": ["buy_closed_total_block0 > s05_threshold_value", "buy_closed_positive_block0 == 0", "sell_closed_positive_block0 == 0"],
                "intended_action_pre_global_reverse_trade": "SELL",
                "outcome": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            }
        }
        s05_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_05_custom_criteria"] = s05_custom_criteria
        s05_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S05: Unique entry based on closed stats vs fixed threshold (subject to global Reverse). Close on Stop-loss OR Profit Target (can be trailing if enabled)."
        s05_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is ACTIVE for Strategy 05. If 'Use Trailing Stop' is enabled, hitting Profit Target activates trailing. 'Protect %' is the percentage of peak profit to protect."

        # S05 does not use limit breach or zero-opposing, remove if copied from BASE_STRATEGY_DICT_SHELL
        if "actions_due_to_limit_breach" in s05_dict["automated_trade_execution_criteria"]:
            del s05_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s05_dict["automated_trade_execution_criteria"]:
            del s05_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]

        return json.dumps(s05_dict, indent=2)