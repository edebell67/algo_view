# FILE: tradepanel/strategies/s08.py

import json
import logging
from typing import Dict, Any, Optional

# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow

from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface, PREREQ_BUY_DESC, PREREQ_SELL_DESC, BASE_STRATEGY_DICT_SHELL
from tradepanel import constants # Import constants for default threshold

@BaseStrategy.register_strategy()
class Strategy08(BaseStrategy):
    name = "Strategy 08"

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        super().__init__(trade_manager, ui_proxy, config)
        try:
            # Fetch the threshold from config, defaulting to the constant
            # Note: The constant itself is named `DEFAULT_S07_UI_THRESHOLD` as per your prompt's reference.
            # If a new constant is desired for S08, it would be defined in constants.py.
            self.entry_threshold = int(config.get('s07_pos_trade_threshold_var', constants.DEFAULT_S07_UI_THRESHOLD))
            if self.entry_threshold < 0:
                self.entry_threshold = 0 # Ensure threshold is non-negative
        except (ValueError, TypeError):
            self.entry_threshold = int(constants.DEFAULT_S07_UI_THRESHOLD)
            self.logger.warning(f"Invalid entry threshold for Strategy08, using default {self.entry_threshold}.")

    def evaluate(self) -> bool:
        action_taken = False
        tm = self.trade_manager
        auto_responder_on = self.config.get('auto_responder_var', False)
        silent_prompts = self.config.get('silent_prompts_var', False)
        reverse_trade_active = self.config.get('reverse_trade_active', False)

        # --- S08 Entry Logic based on Momentum Difference ---
        # Buy Entry Condition: BuyPosOpen > (SellPosOpen + Threshold)
        s08_buy_entry_cond = (tm.block0_buy_open_positive_trades > (tm.block0_sell_open_positive_trades + self.entry_threshold))

        # Sell Entry Condition: SellPosOpen > (BuyPosOpen + Threshold)
        s08_sell_entry_cond = (tm.block0_sell_open_positive_trades > (tm.block0_buy_open_positive_trades + self.entry_threshold))

        entry_vars_base = self._get_common_entry_log_vars()
        entry_vars_base.update({
            'b0_buy_open_pos': tm.block0_buy_open_positive_trades,
            'b0_sell_open_pos': tm.block0_sell_open_positive_trades,
            's07_pos_trade_threshold': self.entry_threshold # Referencing the threshold used
        })

        # --- BUY Entry Execution ---
        if s08_buy_entry_cond:
            prompt_key = f"s08_entry_buy_{tm.block0_buy_open_positive_trades}_{tm.block0_sell_open_positive_trades}"
            self.logger.info(f"{self.name}: BUY entry condition met. BuyPos ({tm.block0_buy_open_positive_trades}) > SellPos ({tm.block0_sell_open_positive_trades}) + Threshold ({self.entry_threshold}).")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s08_buy_entry_condition_met", {
                "strategy_name": self.name,
                "buy_pos": tm.block0_buy_open_positive_trades,
                "sell_pos": tm.block0_sell_open_positive_trades,
                "threshold": self.entry_threshold
            })
            log_details_entry = {'strategy': self.name, 'event': "s08_buy_entry", 'variables': entry_vars_base.copy()}

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_buy_trade(
                        config=self.config,
                        triggered_by=f"{self.name.lower()}_buy_entry",
                        entry_log_details=log_details_entry):
                    action_taken = True
            else:
                # Determine the actual action considering global reversal
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S08 BUY Entry Signal",
                                                           f"S08 BUY Entry: BuyPos ({tm.block0_buy_open_positive_trades}) > SellPos ({tm.block0_sell_open_positive_trades}) + {self.entry_threshold}.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_buy_trade(
                            config=self.config,
                            triggered_by=f"{self.name.lower()}_buy_entry_manual",
                            entry_log_details=log_details_entry):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True # Exit if action was taken

        # --- SELL Entry Execution ---
        if s08_sell_entry_cond:
            prompt_key = f"s08_entry_sell_{tm.block0_sell_open_positive_trades}_{tm.block0_buy_open_positive_trades}"
            self.logger.info(f"{self.name}: SELL entry condition met. SellPos ({tm.block0_sell_open_positive_trades}) > BuyPos ({tm.block0_buy_open_positive_trades}) + Threshold ({self.entry_threshold}).")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s08_sell_entry_condition_met", {
                "strategy_name": self.name,
                "sell_pos": tm.block0_sell_open_positive_trades,
                "buy_pos": tm.block0_buy_open_positive_trades,
                "threshold": self.entry_threshold
            })
            log_details_entry = {'strategy': self.name, 'event': "s08_sell_entry", 'variables': entry_vars_base.copy()}

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                if tm.execute_automated_sell_trade(
                        config=self.config,
                        triggered_by=f"{self.name.lower()}_sell_entry",
                        entry_log_details=log_details_entry):
                    action_taken = True
            else:
                # Determine the actual action considering global reversal
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation("S08 SELL Entry Signal",
                                                           f"S08 SELL Entry: SellPos ({tm.block0_sell_open_positive_trades}) > BuyPos ({tm.block0_buy_open_positive_trades}) + {self.entry_threshold}.\nExecute {final_action_desc} trade?"):
                    if tm.execute_automated_sell_trade(
                            config=self.config,
                            triggered_by=f"{self.name.lower()}_sell_entry_manual",
                            entry_log_details=log_details_entry):
                        action_taken = True
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken: return True

        # --- S08 Specific Close Logic: REMOVED ---
        # Strategy08 relies solely on global SL/PT and doesn't have custom close logic
        # based on momentum shifts.

        return action_taken # Return whether any action was taken

    @classmethod
    def get_definition_json(cls) -> str:
        # Start with the base definition shell
        s08_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))

        # Define S08's custom criteria
        s08_custom_criteria = {
            "note_on_s08_actions": "S08: Enters trades based on the difference in positive open trades. It does NOT have custom close logic for momentum shifts; relies on global Stop-Loss/Profit Target.",
            "entry_criteria": {
                "buy_conditions": [
                    "block0_buy_open_positive_trades > (block0_sell_open_positive_trades + S07_Thld [from config])"
                ],
                "outcome_buy": {"action_type": "EXECUTE_BUY_TRADE", "execution_prerequisites": PREREQ_BUY_DESC},
                "sell_conditions": [
                    "block0_sell_open_positive_trades > (block0_buy_open_positive_trades + S07_Thld [from config])"
                ],
                "outcome_sell": {"action_type": "EXECUTE_SELL_TRADE", "execution_prerequisites": PREREQ_SELL_DESC}
            },
            # --- REMOVED: Custom close criteria section ---
            # "close_criteria_specific_to_s08_imbalance": { ... }
        }

        # Inject S08's custom criteria into the base structure
        s08_dict["automated_trade_execution_criteria"]["actions_due_to_strategy_08_custom_criteria"] = s08_custom_criteria
        s08_dict["automated_trade_execution_criteria"]["note_on_strategy_overview"] = "S08: Entry based on difference in positive open trades (subject to global Reverse). No custom close logic; relies on global SL/PT. Uses 's07_pos_trade_threshold_var' for entry."

        # Clean up sections not applicable to S08 (inherited from base, but not used by S08)
        if "actions_due_to_limit_breach" in s08_dict["automated_trade_execution_criteria"]:
            del s08_dict["automated_trade_execution_criteria"]["actions_due_to_limit_breach"]
        if "actions_due_to_zero_opposing_trades_condition" in s08_dict["automated_trade_execution_criteria"]:
            del s08_dict["automated_trade_execution_criteria"]["actions_due_to_zero_opposing_trades_condition"]
        if "actions_due_to_profit_target_trigger" in s08_dict["automated_trade_execution_criteria"]:
             s08_dict["automated_trade_execution_criteria"]["actions_due_to_profit_target_trigger"]["note"] = "Profit Target is ACTIVE for Strategy 08. If 'Use Trailing Stop' is enabled, hitting Profit Target activates trailing. 'Protect %' is the percentage of peak profit to protect."


        return json.dumps(s08_dict, indent=2)