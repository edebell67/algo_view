# FILE: tradepanel/strategies/s08sr.py
# rev‑B 2025‑07‑24  —  Strategy 08SR now:
#   1. Runs the normal Strategy08S trade‑decision logic FIRST.
#   2. When the book is flat, recalculates and rewrites S07/S08 for the next cycle.
#   3. Includes a fallback so the module can be run directly in an IDE: if the
#      parent package (tradepanel) isn’t on sys.path we append the project root.

import json
import logging
import os
import sys
from typing import Optional

# ── make the parent package importable when debugging the file stand‑alone ──
try:
    from tradepanel import constants  # type: ignore
except ModuleNotFoundError:  # pragma: no cover
    ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if ROOT not in sys.path:
        sys.path.append(ROOT)
    from tradepanel import constants  # re‑try after patching sys.path  # type: ignore

from .base import BaseStrategy
from .s08s import Strategy08S
# 2025-07-24: Added for transcript feature
from tradepanel.floating_log import tradeflow


@BaseStrategy.register_strategy("Strategy 08SR")
class Strategy08SR(Strategy08S):
    """Self‑regulating variant of Strategy 08S.

    • Executes *exactly* the same open/close rules as 08S on each tick.
    • When (and only when) there are **no active trades**, it recalculates the
      S07/S08 entry threshold from the latest two snapshots so the next block
      starts with a band that reflects current volatility.
    """

    name = "Strategy 08SR"

    # ---------------------------------------------------------------------
    # Public API
    # ---------------------------------------------------------------------
    def evaluate(self) -> bool:  # noqa: C901 — single point of entry is clearer
        """Main entry called by the scheduler.

        Returns **True** if either a trade was opened/closed *or* the UI
        threshold was updated; otherwise **False**.
        """
        tm = self.trade_manager
        action_taken = super().evaluate()  # run vanilla 08S logic first

        if tm.active_trades_list:
            # Still positions on — self‑regulation waits until flat
            return action_taken

        # Book is flat → recalc band for *next* cycle
        snapshots = tm.snapshot_system.get_latest_snapshots(2)
        if len(snapshots) < 2:
            self.logger.debug("S08SR: <2 snapshots; skipping band reset.")
            return action_taken

        latest, prev = (snapshots[-1].get("open_diff", 0),
                        snapshots[-2].get("open_diff", 0))
        if latest == prev:
            return action_taken  # no change → nothing to do

        new_thld = abs(latest - 1) if latest > prev else abs(latest + 1)

        if self.ui_proxy:
            self.logger.info(
                "S08SR: Book flat — updating S07/S08 threshold to %s", new_thld
            )
            self.ui_proxy.set_config_value(
                "s07_pos_trade_threshold_var", str(new_thld)
            )
            return True  # config change counts as an action

        return action_taken

    # ------------------------------------------------------------------
    # Meta‑data (JSON definition for UI)
    # ------------------------------------------------------------------
    @classmethod
    def get_definition_json(cls) -> Optional[str]:
        parent_def = Strategy08S.get_definition_json()
        if not parent_def:
            return None

        data = json.loads(parent_def)
        data["strategy_name"] = cls.name
        data["strategy_id"] = cls.__name__
        data["automated_trade_execution_criteria"].update({
            "note_on_s08sr": (
                "08SR recentres its threshold only when the blotter is flat; "
                "otherwise it trades exactly like 08S."
            )
        })
        return json.dumps(data, indent=2)
