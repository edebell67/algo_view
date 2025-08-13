# FILE: tradepanel/strategies/s061.py
"""Strategy 061 – Min‑diff *plus* range‑bound version of Strategy 06.

2025‑06‑30  – Adds the new *S061 Range* guard.  The strategy will **only**
open a trade when the absolute difference between BUY and SELL open totals
is **≤ `s061_open_trade_range`** (a UI field backed by
`DEFAULT_S061_OPEN_TRADE_RANGE`).  Everything else – prompts, reverse trade
handling, logging – is unchanged.
"""

from __future__ import annotations

import json
from typing import Dict, Any, Optional

from tradepanel.constants import DEFAULT_S061_OPEN_TRADE_RANGE  # NEW
from .base import (
    BaseStrategy,
    TradeManagerInterface,
    UIProxyInterface,
    PREREQ_BUY_DESC,
    PREREQ_SELL_DESC,
    BASE_STRATEGY_DICT_SHELL,
)
from .s06 import Strategy06Base
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow


@BaseStrategy.register_strategy()
class Strategy061(Strategy06Base):
    name = "Strategy 061"

    # ──────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────
    def _get_range_limit(self) -> int:
        """Return the *integer* open‑trade range limit.

        Falls back to the project‑level default if the UI hasn’t supplied a
        value or it cannot be parsed.
        """
        raw_val = self.config.get("s061_open_trade_range_var", str(DEFAULT_S061_OPEN_TRADE_RANGE))
        try:
            return int(float(raw_val))  # accepts "50", "50.0", etc.
        except (TypeError, ValueError):
            self.logger.warning(
                f"S061: Bad range value '{raw_val}'. Using default {DEFAULT_S061_OPEN_TRADE_RANGE}."
            )
            return int(DEFAULT_S061_OPEN_TRADE_RANGE)

    # ──────────────────────────────────────────────────────────────────────
    # Core evaluation
    # ──────────────────────────────────────────────────────────────────────
    def evaluate(self) -> bool:  # noqa: C901 – complex but flat, readable
        tm: TradeManagerInterface = self.trade_manager
        auto_responder_on: bool = self.config.get("auto_responder_var", False)
        silent_prompts: bool = self.config.get("silent_prompts_var", False)
        reverse_trade_active: bool = self.config.get("reverse_trade_active", False)

        # ── NEW: range guard ──────────────────────────────────────────────
        range_limit = self._get_range_limit()
        buy_sell_gap = abs(tm.block0_buy_open_total_trades - tm.block0_sell_open_total_trades)
        within_range = buy_sell_gap <= range_limit

        # ── Original min‑diff tests, now gated by *within_range* ──────────
        s061_buy_cond = (
            within_range
            and tm.block0_buy_open_total_trades > (tm.block0_sell_open_total_trades + self.s06_min_diff)
        )
        s061_sell_cond = (
            within_range
            and tm.block0_sell_open_total_trades > (tm.block0_buy_open_total_trades + self.s06_min_diff)
        )

        # No custom close logic – exits handled globally by SL/PT.

        entry_vars_base: Dict[str, Any] = self._get_common_entry_log_vars()
        entry_vars_base.update(
            {
                "b0_buy_open_tot": tm.block0_buy_open_total_trades,
                "b0_sell_open_tot": tm.block0_sell_open_total_trades,
                "s06_min_diff_cfg": self.s06_min_diff,
                "s061_range_cfg": range_limit,
                "b_vs_s_gap": buy_sell_gap,
                "gap_within_range": within_range,
            }
        )

        action_taken = False

        # ─────────────────────────────────────────────────────────── BUY ──
        if s061_buy_cond:
            prompt_key = f"s061_entry_buy_{tm.block0_buy_open_total_trades}_{tm.block0_sell_open_total_trades}"
            self.logger.info("S061: BUY entry condition met (min‑diff + range).")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s061_buy_entry_condition_met", {
                "strategy_name": self.name,
                "min_diff": self.s06_min_diff,
                "range_limit": range_limit,
                "buy_sell_gap": buy_sell_gap
            })
            log_details_entry = {
                "strategy": self.name,
                "event": "s061_buy_entry",
                "variables": entry_vars_base.copy(),
            }

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                action_taken = tm.execute_automated_buy_trade(
                    config=self.config,
                    triggered_by="s061_buy_entry",
                    entry_log_details=log_details_entry,
                )
            else:
                final_action_desc = "BUY" if not reverse_trade_active else "SELL (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation(
                    "S061 BUY Entry Signal",
                    (
                        "S061 BUY Entry: BuyOpenTotal > (SellOpenTotal + MinDiff) "
                        f"AND gap≤{range_limit}.\nExecute {final_action_desc} trade?"
                    ),
                ):
                    action_taken = tm.execute_automated_buy_trade(
                        config=self.config,
                        triggered_by="s061_buy_entry_manual",
                        entry_log_details=log_details_entry,
                    )
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken:
                return True

        # ────────────────────────────────────────────────────────── SELL ──
        if s061_sell_cond:
            prompt_key = f"s061_entry_sell_{tm.block0_sell_open_total_trades}_{tm.block0_buy_open_total_trades}"
            self.logger.info("S061: SELL entry condition met (min‑diff + range).")
            # 2025-07-24: Sending pre-trade execution event to UI transcript
            tradeflow.info("s061_sell_entry_condition_met", {
                "strategy_name": self.name,
                "min_diff": self.s06_min_diff,
                "range_limit": range_limit,
                "buy_sell_gap": buy_sell_gap
            })
            log_details_entry = {
                "strategy": self.name,
                "event": "s061_sell_entry",
                "variables": entry_vars_base.copy(),
            }

            if auto_responder_on or silent_prompts or tm.was_prompted_this_cycle(prompt_key):
                action_taken = tm.execute_automated_sell_trade(
                    config=self.config,
                    triggered_by="s061_sell_entry",
                    entry_log_details=log_details_entry,
                )
            else:
                final_action_desc = "SELL" if not reverse_trade_active else "BUY (due to global Reverse)"
                if self.ui_proxy.request_user_confirmation(
                    "S061 SELL Entry Signal",
                    (
                        "S061 SELL Entry: SellOpenTotal > (BuyOpenTotal + MinDiff) "
                        f"AND gap≤{range_limit}.\nExecute {final_action_desc} trade?"
                    ),
                ):
                    action_taken = tm.execute_automated_sell_trade(
                        config=self.config,
                        triggered_by="s061_sell_entry_manual",
                        entry_log_details=log_details_entry,
                    )
            tm.add_to_prompted_ids_this_cycle(prompt_key)
            if action_taken:
                return True

        return action_taken

    # ──────────────────────────────────────────────────────────────────────
    # Strategy definition JSON (for the help/agents panel)
    # ──────────────────────────────────────────────────────────────────────
    @classmethod
    def get_definition_json(cls) -> str:
        s061_dict = json.loads(json.dumps(BASE_STRATEGY_DICT_SHELL))

        s06_custom_criteria = {
            "note_on_s06_actions": (
                "S061: Entry when BUY vs SELL imbalance exceeds *MinDiff* "
                "**AND** the absolute gap is within *S061 Range*. "
                "Intended ENTRY action is subject to global 'Reverse Trade'. "
                "There is NO custom close logic; closure is by SL/PT only."
            ),
            "entry_criteria": {
                "buy_conditions": [
                    "gap = |buy_open_total − sell_open_total| ≤ s061_range_value",
                    "buy_open_total > (sell_open_total + s06_min_diff_value)",
                ],
                "intended_buy_action_pre_global_reverse_trade": "BUY",
                "outcome_buy": {
                    "action_type": "EXECUTE_BUY_TRADE",
                    "execution_prerequisites": PREREQ_BUY_DESC,
                },
                "sell_conditions": [
                    "gap = |buy_open_total − sell_open_total| ≤ s061_range_value",
                    "sell_open_total > (buy_open_total + s06_min_diff_value)",
                ],
                "intended_sell_action_pre_global_reverse_trade": "SELL",
                "outcome_sell": {
                    "action_type": "EXECUTE_SELL_TRADE",
                    "execution_prerequisites": PREREQ_SELL_DESC,
                },
            },
        }

        auto_dict = s061_dict["automated_trade_execution_criteria"]
        auto_dict["actions_due_to_strategy_06_custom_criteria"] = s06_custom_criteria
        auto_dict["note_on_strategy_overview"] = (
            "S061: Entry on min‑diff imbalance **within** configured range. "
            "Close ONLY on Stop‑loss OR Profit Target (trailing if enabled)."
        )
        auto_dict["actions_due_to_profit_target_trigger"]["note"] = (
            "Profit Target is ACTIVE for Strategy 061.  If 'Use Trailing Stop' is "
            "enabled, hitting the Profit Target activates trailing; 'Protect %' "
            "dictates the portion of profit to lock in."
        )

        # Trim irrelevant generic sections inherited from the shell
        auto_dict.pop("actions_due_to_limit_breach", None)
        auto_dict.pop("actions_due_to_zero_opposing_trades_condition", None)

        return json.dumps(s061_dict, indent=2)
