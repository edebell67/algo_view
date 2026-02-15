import time
import logging
import os
import sys
import requests
import json
from datetime import datetime
from typing import Final, Optional, Tuple, List, Dict, Any

# --- Make ../ importable so common_utils resolves when run directly -----------
CURRENT_DIR = os.path.dirname(__file__)
PARENT_DIR = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if PARENT_DIR not in sys.path:
    sys.path.insert(0, PARENT_DIR)

# Import the shared duplicate checker from your fixed path layout
from common_utils.trade_duplicate_checker import DuplicateTradeChecker

VERSION: Final[str] = "1.3.1"  # 2025-08-25: stable import path + duplicate-guard

# --- Configuration Constants --------------------------------------------------
POLL_INTERVAL_SEC = int(os.getenv("POLL_INTERVAL_SEC", "5"))
PRODUCT_TO_TRADE = os.getenv("PRODUCT_TO_TRADE", "GBP").upper()

CLOSED_TRADES_ENDPOINT = os.getenv("CLOSED_TRADES_ENDPOINT", "http://127.0.0.1:8000/api/vwCombined_trades_closed")
API_ENDPOINT_OPEN_TRADES = os.getenv("API_ENDPOINT_OPEN_TRADES", "http://127.0.0.1:8000/api/vwCombined_trades_open")
API_ENDPOINT_PRICES = os.getenv("API_ENDPOINT_PRICES", "http://127.0.0.1:8000/api/vw_000_fx_quotes")

EXECUTE_TRADE_ENDPOINT = os.getenv("EXECUTE_TRADE_ENDPOINT", "http://127.0.0.1:8000/api/execute_trade/")
EXECUTE_TRADE_SIM_ENDPOINT = os.getenv("EXECUTE_TRADE_SIM_ENDPOINT", "http://127.0.0.1:8000/api/execute_trade_sim/")

# Toggle which executor to call (live vs sim) and which DB query param to use
USE_SIM_EXECUTOR = os.getenv("USE_SIM_EXECUTOR", "0") == "1"  # set "1" to call /api/execute_trade_sim/
EXECUTION_DB = "tradedb_sim" if USE_SIM_EXECUTOR else "tradedb"

# Fixed model id
FIXED_MODEL_ID = os.getenv("MODEL_ID", "100004")

# Where to log
LOG_DIR = os.getenv("LOG_DIR", "logs")
LOG_FILE = os.path.join(LOG_DIR, f"08_str_AltNetTradeCount_{'sim' if USE_SIM_EXECUTOR else 'live'}.log")

SQL_DT_FMT = "%Y-%m-%d %H:%M:%S"

# Duplicate checker: prevent placing same-signal trade if one already exists
DUP_CHK = DuplicateTradeChecker(
    base_url="http://127.0.0.1:8000/api",
    db=EXECUTION_DB,
    default_product=PRODUCT_TO_TRADE,
    default_trade_reason="08_strategy",
)
# If your checker class exposes TTL, set it (harmless if missing)
try:
    DUP_CHK.cache_ttl_sec = int(os.getenv("DUP_CACHE_TTL", "120"))
except Exception:
    pass


# --- Logging -----------------------------------------------------------------
def setup_daily_log_file(log_path: str) -> None:
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler()
        ]
    )


# --- Utility -----------------------------------------------------------------
def to_sql_created(dt: str | datetime) -> str:
    if isinstance(dt, datetime):
        return dt.strftime(SQL_DT_FMT)
    try:
        _ = datetime.strptime(dt, SQL_DT_FMT)
        return dt
    except Exception:
        try:
            parsed = datetime.fromisoformat(dt.replace("Z", ""))
            return parsed.strftime(SQL_DT_FMT)
        except Exception:
            return datetime.now().strftime(SQL_DT_FMT)


def _parse_created_maybe(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.strptime(s, SQL_DT_FMT)
    except Exception:
        try:
            return datetime.fromisoformat(s.replace("Z", ""))
        except Exception:
            return None


# --- HTTP helpers ------------------------------------------------------------
def fetch_data_with_params(url: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """GET with query params and safe double-JSON decode handling."""
    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        while isinstance(data, str):
            data = json.loads(data)
        return data
    except requests.exceptions.RequestException as e:
        logging.error(f"GET {url} failed: {e}")
        return None


def _extract_rows(payload: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not payload:
        return []
    rows = payload.get("data", [])
    if isinstance(rows, list) and rows and all(isinstance(x, str) for x in rows):
        try:
            rows = [json.loads(x) for x in rows]
        except json.JSONDecodeError:
            return []
    return rows if isinstance(rows, list) else []


# --- Data fetchers -----------------------------------------------------------
def get_closed_trades(created_gt: str, product: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Return closed trades where created > created_gt (server-side param) and product matches."""
    params = {"db": EXECUTION_DB, "created_gt": created_gt, "product": product}
    payload = fetch_data_with_params(CLOSED_TRADES_ENDPOINT, params)
    rows = _extract_rows(payload)

    out: List[Dict[str, Any]] = []
    batch_max_created: Optional[str] = None
    for r in rows:
        rp = r.get("product")
        if isinstance(rp, str) and rp.upper() != product.upper():
            continue
        out.append(r)
        c = r.get("created")
        if isinstance(c, str):
            if batch_max_created is None:
                batch_max_created = c
            else:
                cur = _parse_created_maybe(batch_max_created)
                new = _parse_created_maybe(c)
                if cur is None or (new and new > cur):
                    batch_max_created = c
    return out, batch_max_created


def get_open_trades(product: str) -> List[Dict[str, Any]]:
    params = {"db": EXECUTION_DB, "product": product}
    payload = fetch_data_with_params(API_ENDPOINT_OPEN_TRADES, params)
    rows = _extract_rows(payload)
    out: List[Dict[str, Any]] = []
    for r in rows:
        rp = r.get("product")
        if isinstance(rp, str) and rp.upper() != product.upper():
            continue
        out.append(r)
    return out


def get_prices(product: str) -> Dict[str, float]:
    payload = fetch_data_with_params(API_ENDPOINT_PRICES, {"db": EXECUTION_DB})
    rows = _extract_rows(payload)
    for r in rows:
        code = r.get("code") or r.get("product") or r.get("symbol")
        if isinstance(code, str) and code.upper() == product.upper():
            ask = r.get("ask") or r.get("askPrice") or r.get("ask_price")
            bid = r.get("bid") or r.get("bidPrice") or r.get("bid_price")
            mid = r.get("mid") or r.get("midPrice") or r.get("mid_price")
            latest = r.get("latest_price")
            return {
                "ask": float(ask) if ask is not None else (float(latest) if latest is not None else None),
                "bid": float(bid) if bid is not None else (float(latest) if latest is not None else None),
                "mid": float(mid) if mid is not None else None,
            }
    logging.warning(f"No price row found for {PRODUCT_TO_TRADE}.")
    return {}


# --- Trade execution ---------------------------------------------------------
def execute_trade(signal_type: str, price: float, strategy_name: str) -> bool:
    """
    POST to executor with the payload:
      model=100004, signal=<buy|sell>, trade_reason=<strategy_name>, product, price
    """
    endpoint = EXECUTE_TRADE_SIM_ENDPOINT if USE_SIM_EXECUTOR else EXECUTE_TRADE_ENDPOINT
    params = {"db": EXECUTION_DB}
    payload = {
        "model": FIXED_MODEL_ID,
        "signal": signal_type,
        "trade_reason": strategy_name,
        "product": PRODUCT_TO_TRADE,
        "price": price,
    }
    try:
        resp = requests.post(endpoint, params=params, json=payload, timeout=10)
        resp.raise_for_status()
        logging.info(f"EXECUTE {signal_type.upper()} @{price} -> {resp.status_code}")
        return True
    except requests.exceptions.RequestException as e:
        logging.error(f"POST {endpoint} failed: {e}")
        return False


# --- Latest 'created' probe --------------------------------------------------
def get_latest_created(product: str) -> Optional[str]:
    """Probe newest closed trade for product to seed/repair created_gt watermark."""
    params = {"db": EXECUTION_DB, "product": product, "limit": 1, "order": "desc"}
    payload = fetch_data_with_params(CLOSED_TRADES_ENDPOINT, params)
    rows = _extract_rows(payload)
    if rows:
        c = rows[0].get("created")
        if isinstance(c, str):
            try:
                dt = _parse_created_maybe(c) or datetime.now()
                return dt.strftime(SQL_DT_FMT)
            except Exception:
                return c
    return None


# --- Main loop ---------------------------------------------------------------
def main() -> None:
    prices = get_prices(PRODUCT_TO_TRADE)
    ask = prices.get("ask")
    bid = prices.get("bid")
    if ask is None or bid is None:
        logging.warning("Price feed missing bid/ask; will retry with each loop.")

    logging.info(f"Starting 08_str_AltNetTradeCount (v{VERSION})…")
    logging.info(f"Executor: {'SIM' if USE_SIM_EXECUTOR else 'LIVE'} | DB: {EXECUTION_DB} | MODEL_ID: {FIXED_MODEL_ID}")

    created_gt = get_latest_created(PRODUCT_TO_TRADE) or datetime.now().strftime(SQL_DT_FMT)
    logging.info(f"Initial created_gt: {created_gt}")

    while True:
        logging.info('--- New Cycle ---')

        prices = get_prices(PRODUCT_TO_TRADE)
        ask = prices.get("ask", ask)
        bid = prices.get("bid", bid)

        # 1) Pull closed trades since watermark
        closed_trades, batch_max_created = get_closed_trades(created_gt, PRODUCT_TO_TRADE)
        logging.info(f"Fetched {len(closed_trades)} closed trades since {created_gt}.")

        # 2) Count totals & profitable by side
        buys = sells = pos_buys = pos_sells = 0
        for t in closed_trades:
            sig = t.get("signal")
            alt = t.get("alt_net_return", 0) or 0
            if sig == "buy":
                buys += 1
                if alt > 0:
                    pos_buys += 1
            elif sig == "sell":
                sells += 1
                if alt > 0:
                    pos_sells += 1
        logging.info(f"Counts — buys:{buys}, sells:{sells}, pos_buys:{pos_buys}, pos_sells:{pos_sells}")

        # 3) Criteria
        buy_ok = (sells > buys) and (pos_sells > pos_buys)
        sell_ok = (buys > sells) and (pos_buys > pos_sells)
        logging.info(f"Criteria — buy:{buy_ok}, sell:{sell_ok}")

        # 4) Position management (product-scoped)
        open_trades = get_open_trades(PRODUCT_TO_TRADE)
        flipped = False

        if buy_ok:
            if any(t.get("signal") == "sell" for t in open_trades):
                logging.info("Flip: close sell -> open buy")
                # Guard: do not open buy if a buy already exists (duplicate)
                if not DUP_CHK.is_duplicate(model=FIXED_MODEL_ID, signal="buy"):
                    if ask is not None and execute_trade("buy", float(ask), "08_strategy"):
                        DUP_CHK.mark_just_placed(FIXED_MODEL_ID, "buy")
                        flipped = True
                else:
                    logging.info("Duplicate (buy) detected -> skip open")
            elif not any(t.get("signal") == "buy" for t in open_trades):
                logging.info("Open buy (no existing buy)")
                if not DUP_CHK.is_duplicate(model=FIXED_MODEL_ID, signal="buy"):
                    if ask is not None and execute_trade("buy", float(ask), "08_strategy"):
                        DUP_CHK.mark_just_placed(FIXED_MODEL_ID, "buy")
                else:
                    logging.info("Duplicate (buy) detected -> skip open")

        if sell_ok:
            if any(t.get("signal") == "buy" for t in open_trades):
                logging.info("Flip: close buy -> open sell")
                if not DUP_CHK.is_duplicate(model=FIXED_MODEL_ID, signal="sell"):
                    if bid is not None and execute_trade("sell", float(bid), "08_strategy"):
                        DUP_CHK.mark_just_placed(FIXED_MODEL_ID, "sell")
                        flipped = True
                else:
                    logging.info("Duplicate (sell) detected -> skip open")
            elif not any(t.get("signal") == "sell" for t in open_trades):
                logging.info("Open sell (no existing sell)")
                if not DUP_CHK.is_duplicate(model=FIXED_MODEL_ID, signal="sell"):
                    if bid is not None and execute_trade("sell", float(bid), "08_strategy"):
                        DUP_CHK.mark_just_placed(FIXED_MODEL_ID, "sell")
                else:
                    logging.info("Duplicate (sell) detected -> skip open")

        # 5) Advance watermark deterministically
        if batch_max_created:
            new_sql_safe = to_sql_created(batch_max_created)
            cur_dt = _parse_created_maybe(created_gt)
            new_dt = _parse_created_maybe(new_sql_safe)
            if new_dt and (cur_dt is None or new_dt > cur_dt):
                created_gt = new_sql_safe
                logging.info(f"Advanced created_gt -> {created_gt}")
        elif flipped:
            latest = get_latest_created(PRODUCT_TO_TRADE)
            if latest:
                created_gt = latest
                logging.info(f"Advanced created_gt via latest probe -> {created_gt}")

        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    setup_daily_log_file(LOG_FILE)
    main()
