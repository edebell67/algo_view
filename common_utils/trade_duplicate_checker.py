# trade_duplicate_checker.py
# v1.0.0 (2025-08-25)
# Reusable duplicate-trade detection utility extracted from the logic used in
# 04_str_topPerformerByCount_live.py (has_open_trade + in-memory "recently placed" cache).
#
# Core idea:
#   1) Fast-path cache: if (model, signal) was placed in this process recently, treat as duplicate.
#   2) Server probe: query /vwCombined_trades_open for an open trade with same (model, signal)
#      and tradeable != 0. Optional extra scoping: product and trade_reason.
#
# Usage:
#   from trade_duplicate_checker import DuplicateTradeChecker
#   checker = DuplicateTradeChecker(base_url="http://127.0.0.1:8000/api", db="tradedb")
#   if checker.is_duplicate(model="100004", signal="buy", product="gbp", trade_reason="08_strategy"):
#       # skip placing trade
#   else:
#       # place trade then...
#       checker.mark_just_placed("100004", "buy")
#
#   # Or use the stateless helper:
#   from trade_duplicate_checker import is_duplicate_trade
#   dup = is_duplicate_trade("100004", "buy", base_url="http://127.0.0.1:8000/api", db="tradedb")
#
# Notes:
# - Endpoints align with your existing ones:
#     OPEN_TRADES_ENDPOINT = f"{base_url}/vwCombined_trades_open"
# - Comparisons for model/signal/product are case-sensitive on the server, so we filter client-side
#   in a case-insensitive manner to be safe.
# - tradeable!=0 is enforced client-side to avoid coupling to query-string specifics.
# - Optional trade_reason filter mirrors how 04 filtered by its own SCRIPT_NAME; here it's configurable.
#
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import requests


DEFAULT_BASE_URL = "http://127.0.0.1:8000/api"
OPEN_TRADES_PATH = "/vwCombined_trades_open"


def _decode_possible_double_json(obj: Any) -> Any:
    """Some adapters double-encode JSON; unwrap until it's a dict/list or fails."""
    data = obj
    try:
        while isinstance(data, str):
            data = json.loads(data)
    except json.JSONDecodeError:
        return obj
    return data


def _safe_rows(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not data or "data" not in data:
        return []
    rows = data["data"]
    if isinstance(rows, list) and rows and all(isinstance(x, str) for x in rows):
        try:
            rows = [json.loads(x) for x in rows]
        except json.JSONDecodeError:
            return []
    return rows if isinstance(rows, list) else []


@dataclass
class DuplicateTradeChecker:
    """
    Reusable duplicate-trade detection.
    Mirrors the 04-file behavior: an in-memory cache + server probe for existing open trades.
    """
    base_url: str = DEFAULT_BASE_URL
    db: Optional[str] = "tradedb"
    session: requests.Session = field(default_factory=requests.Session)
    recent_cache: Set[Tuple[str, str]] = field(default_factory=set)  # (model, signal)

    # Optional defaults (can be overridden per-call):
    default_product: Optional[str] = None
    default_trade_reason: Optional[str] = None

    # logging
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("dup_checker"))

    def _endpoint(self, path: str) -> str:
        return f"{self.base_url.rstrip('/')}{path}"

    def _log_setup_once(self) -> None:
        if not self.logger.handlers:
            logging.basicConfig(
                level=logging.INFO,
                format="%(asctime)s - %(levelname)s - %(message)s"
            )

    def mark_just_placed(self, model: str, signal: str) -> None:
        """Add (model, signal) to in-memory cache for this process instance."""
        self.recent_cache.add((str(model), str(signal)))

    def clear_cache(self) -> None:
        self.recent_cache.clear()

    # ----------------------- Core duplicate check ---------------------------

    def is_duplicate(
        self,
        model: str,
        signal: str,
        *,
        product: Optional[str] = None,
        trade_reason: Optional[str] = None,
        require_tradeable_nonzero: bool = True,
        extra_filters: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        True if there's likely an existing open trade with the same (model, signal).
        Steps:
          1) In-memory cache (fast-path) — treats (model, signal) seen this process as duplicate.
          2) Server probe — GET /vwCombined_trades_open and filter client-side:
             - model == model
             - signal == signal
             - (optional) product == product
             - (optional) trade_reason == trade_reason
             - (optional) extra_filters exact match on keys
             - (optional) tradeable != 0 (default True)
        """
        self._log_setup_once()

        m = str(model)
        s = str(signal)

        if (m, s) in self.recent_cache:
            self.logger.info(f"Duplicate (cache): model={m}, signal={s}")
            return True

        # Server probe
        params: Dict[str, Any] = {}
        if self.db:
            params["db"] = self.db

        url = self._endpoint(OPEN_TRADES_PATH)
        try:
            resp = self.session.get(url, params=params, timeout=10)
            resp.raise_for_status()
            payload = _decode_possible_double_json(resp.json())
        except requests.RequestException as exc:
            self.logger.error(f"Error probing open trades: {exc}")
            # Fail-safe: if we cannot verify, return False (not duplicate) to avoid blocking trading.
            return False

        rows = _safe_rows(payload)
        if not rows:
            return False

        p = (product or self.default_product)
        tr = (trade_reason or self.default_trade_reason)

        # Case-insensitive compare for product; others exact compare
        p_lower = p.lower() if isinstance(p, str) else None

        for r in rows:
            # Extract fields
            r_model = str(r.get("model", ""))
            r_signal = str(r.get("signal", ""))
            r_tradeable = r.get("tradeable", 0)
            r_product = r.get("product", None)
            r_reason = r.get("trade_reason", None)

            # Base matches
            if r_model != m or r_signal != s:
                continue

            # product match (case-insensitive) if provided
            if p_lower is not None:
                if not isinstance(r_product, str) or r_product.lower() != p_lower:
                    continue

            # trade_reason match if provided
            if tr is not None and r_reason != tr:
                continue

            # extra exact-matches
            if extra_filters:
                skip = False
                for k, v in extra_filters.items():
                    if r.get(k) != v:
                        skip = True
                        break
                if skip:
                    continue

            # tradeable criteria
            if require_tradeable_nonzero and (int(r_tradeable or 0) == 0):
                continue

            # If we reached here, we found an existing open trade that qualifies as a duplicate
            self.logger.info(f"Duplicate (server): model={m}, signal={s}, product={r_product}, trade_reason={r_reason}")
            return True

        return False

    # ----------------------- Bulk utilities ---------------------------------

    def find_open_duplicates(
        self,
        group_by: Sequence[str] = ("model", "signal"),
        require_tradeable_nonzero: bool = True,
        product: Optional[str] = None,
        trade_reason: Optional[str] = None,
    ) -> Dict[Tuple[Any, ...], List[Dict[str, Any]]]:
        """
        Scan the open-trades endpoint and return groups that contain 2+ rows based on group_by keys.
        Useful for housekeeping/diagnostics.
        """
        params: Dict[str, Any] = {}
        if self.db:
            params["db"] = self.db

        url = self._endpoint(OPEN_TRADES_PATH)
        try:
            resp = self.session.get(url, params=params, timeout=10)
            resp.raise_for_status()
            payload = _decode_possible_double_json(resp.json())
        except requests.RequestException as exc:
            self.logger.error(f"Error fetching open trades for bulk scan: {exc}")
            return {}

        rows = _safe_rows(payload)
        if not rows:
            return {}

        p_lower = product.lower() if isinstance(product, str) else None
        out: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}

        for r in rows:
            # Optional filters
            if require_tradeable_nonzero and int(r.get("tradeable", 0) or 0) == 0:
                continue
            if p_lower is not None:
                rp = r.get("product")
                if not isinstance(rp, str) or rp.lower() != p_lower:
                    continue
            if trade_reason is not None and r.get("trade_reason") != trade_reason:
                continue

            # Build key
            key_vals = []
            for k in group_by:
                key_vals.append(r.get(k))
            key = tuple(key_vals)

            out.setdefault(key, []).append(r)

        # Keep only groups with 2+
        return {k: v for k, v in out.items() if len(v) >= 2}


# -------------------- Stateless helper ---------------------------------------

def is_duplicate_trade(
    model: str,
    signal: str,
    *,
    product: Optional[str] = None,
    trade_reason: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    db: Optional[str] = "tradedb",
    session: Optional[requests.Session] = None,
    require_tradeable_nonzero: bool = True,
    extra_filters: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Quick stateless version using a temporary DuplicateTradeChecker.
    """
    sess = session or requests.Session()
    checker = DuplicateTradeChecker(base_url=base_url, db=db, session=sess)
    return checker.is_duplicate(
        model=model,
        signal=signal,
        product=product,
        trade_reason=trade_reason,
        require_tradeable_nonzero=require_tradeable_nonzero,
        extra_filters=extra_filters,
    )


if __name__ == "__main__":
    # Minimal self-test (non-fatal if server not running).
    chk = DuplicateTradeChecker()
    # These calls won't raise even if the API isn't reachable; they'll log and return False.
    print("Duplicate test (example):", chk.is_duplicate("100004", "buy", product="gbp", trade_reason=None))
