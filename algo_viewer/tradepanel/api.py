"""tradepanel/api.py

Updated 2025‑06‑26

• In **simulation mode** (`self.is_simulation_mode == True`) the client now
  skips the low‑latency FastAPI gateway and fetches prices directly from the
  REST endpoint that supports `?db=tradedb_sim`.  
  Live mode behaviour (gateway → REST fallback) is unchanged.

The rest of the file is identical to the original except for the early‑exit
block at the top of *fetch_forex_prices()*.
"""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any

import pandas as pd
import requests
from urllib.parse import urlparse, parse_qs, urlunparse

from . import constants, utils  # local project modules

# tradepanel/api.py   (inside class APIClient, near the other helpers)
from urllib.parse import urlencode
from datetime import datetime, timezone                  # already in std-lib
logger = logging.getLogger(__name__)

# ───────────────────────── CONFIGURATION ─────────────────────────
DEFAULT_GATEWAY_URL = "http://127.0.0.1:8001"
PRICE_GATEWAY_URL   = "http://192.168.1.106:8001"  # live gateway address
# ---------------------------------------------------------------


# ──────────────────── generic GET/POST helpers ──────────────────
def _fetch_data_from_url(
    full_endpoint_url: str,
    *,
    is_forex_price: bool = False,
    timeout: int = 30,
    is_paginated: bool = True,
) -> pd.DataFrame:
    """Centralised GET helper used across TradePanel."""
    if is_forex_price:
        try:
            resp = requests.get(full_endpoint_url, timeout=timeout)
            resp.raise_for_status()
            jsn = resp.json()
            if isinstance(jsn, dict) and "data" in jsn and isinstance(jsn["data"], list):
                return pd.DataFrame(jsn["data"])
            logger.warning("Unexpected forex data structure from %s", full_endpoint_url)
            return pd.DataFrame()
        except (requests.RequestException, ValueError) as e:
            logger.error("Forex fetch error (%s): %s", full_endpoint_url, e)
            return pd.DataFrame()

    # non‑paginated simple endpoint
    if not is_paginated:
        try:
            resp = requests.get(full_endpoint_url, timeout=timeout)
            resp.raise_for_status()
            jsn = resp.json()
            if isinstance(jsn, dict) and "data" in jsn and isinstance(jsn["data"], list):
                return pd.DataFrame(jsn["data"])
            if isinstance(jsn, list):
                return pd.DataFrame(jsn)
            logger.warning("Unexpected content from %s: %.200s", full_endpoint_url, str(jsn))
            return pd.DataFrame()
        except (requests.RequestException, ValueError) as e:
            logger.error("Fetch error (%s): %s", full_endpoint_url, e)
            return pd.DataFrame()

    # paginated endpoint
    data: list[dict[str, Any]] = []
    page = 1
    page_size = getattr(constants, "API_PAGE_SIZE", 500)
    parsed = urlparse(full_endpoint_url)
    q = parse_qs(parsed.query)
    q.pop("page", None)
    q.pop("page_size", None)
    base_url = urlunparse(parsed._replace(query=""))

    while True:
        params = {k: v[0] if isinstance(v, list) and len(v) == 1 else v for k, v in q.items()}
        params.update({"page": page, "page_size": page_size})
        try:
            resp = requests.get(base_url, params=params, timeout=timeout)
            resp.raise_for_status()
            jsn = resp.json()
            chunk = jsn.get("data", []) if isinstance(jsn, dict) else []
            if not chunk:
                break
            data.extend(chunk)
            if len(chunk) < page_size:
                break
            page += 1
        except (requests.RequestException, ValueError) as e:
            logger.error("Paginated fetch error (%s): %s", base_url, e)
            return pd.DataFrame()

    return pd.DataFrame(data) if data else pd.DataFrame()


def _post_data_to_url(full_endpoint_url: str, data: dict[str, Any] | list[dict[str, Any]], *, timeout: int = 10) -> bool:
    try:
        resp = requests.post(full_endpoint_url, json=data, timeout=timeout)
        resp.raise_for_status()
        logger.info("POST %s OK (%s)", full_endpoint_url, resp.status_code)
        return True
    except requests.RequestException as e:
        logger.error("POST %s failed: %s", full_endpoint_url, e)
        if getattr(e, "response", None) is not None:
            logger.error("Response: %.300s", e.response.text)
        return False

def _put_data_to_url(full_endpoint_url: str, data: dict[str, Any] | list[dict[str, Any]], *, timeout: int = 10) -> bool:
    """Send JSON via HTTP PUT. Mirrors _post_data_to_url but uses PUT verb."""
    try:
        resp = requests.put(full_endpoint_url, json=data, timeout=timeout)
        resp.raise_for_status()
        logger.info("PUT %s OK (%s)", full_endpoint_url, resp.status_code)
        return True
    except requests.RequestException as e:
        logger.error("PUT %s failed: %s", full_endpoint_url, e)
        if getattr(e, "response", None) is not None:
            logger.error("Response: %.300s", e.response.text)
        return False


# ───────────────────────────── API client ───────────────────────
class APIClient:
    """Thin wrapper around our REST API + FastAPI price‑gateway."""

    def __init__(self, is_simulation_mode: bool):
        self.is_simulation_mode = is_simulation_mode
        logger.info("APIClient init. Simulation=%s", is_simulation_mode)

    # -------------- internal helpers -----------------
    def _get_url_with_sim_mode(self, base_endpoint: str) -> str:
        if self.is_simulation_mode:
            return f"{base_endpoint}{constants.SIM_DB_SUFFIX}"
        return base_endpoint

    def _add_product_param_if_needed(self, base_url: str, product: Optional[str]) -> str:
        if product:
            sep = "&" if "?" in base_url else "?"
            return f"{base_url}{sep}product={product.lower()}"
        return base_url

    # -------------- public fetch methods --------------
    def fetch_open_trades(self, product: Optional[str] = None, fetch_all: bool = False, **kw) -> pd.DataFrame:
        url = self._add_product_param_if_needed(
            self._get_url_with_sim_mode(constants.ENDPOINT_OPEN_TRADES), product
        )
        return _fetch_data_from_url(url, is_paginated=not fetch_all, timeout=kw.get("timeout", 30))

    def fetch_closed_trades(self, product: Optional[str] = None, fetch_all: bool = False, **kw) -> pd.DataFrame:
        url = self._add_product_param_if_needed(
            self._get_url_with_sim_mode(constants.ENDPOINT_CLOSED_TRADES), product
        )
        return _fetch_data_from_url(url, is_paginated=not fetch_all, timeout=kw.get("timeout", 30))

    # 2025-07-03: Added for daily target feature
    def fetch_daily_target(self) -> Optional[float]:
        """Fetches the daily target from the API."""
        url = self._get_url_with_sim_mode(constants.ENDPOINT_DAILY_TARGET)
        df = _fetch_data_from_url(url, is_paginated=False, timeout=5)
        if not df.empty and "config_value" in df.columns:
            try:
                # Assuming the target is the first row with config_name 'DAILY_TARGET'
                target_value_str = df[df['config_name'] == 'DAILY_TARGET']['config_value'].iloc[0]
                return float(target_value_str)
            except (IndexError, ValueError, TypeError) as e:
                logger.error(f"Could not parse daily target from API response: {e}")
                return None
        return None

    # 2025-07-13: Added for Strategy10
    def fetch_trade_summary_log(self, s11_restricted: bool = False) -> pd.DataFrame:
        """Fetches the trade summary log from the API."""
        # 2025-07-14: Added ordering to get most recent data first.
        #base_url = self._get_url_with_sim_mode(constants.ENDPOINT_TRADE_SUMMARY_LOG)
        

        base_url_const = constants.ENDPOINT_TRADE_SUMMARY_LOG_S11 if s11_restricted else constants.ENDPOINT_TRADE_SUMMARY_LOG
        base_url = self._get_url_with_sim_mode(base_url_const)

        sep = "&" if "?" in base_url else "?"
        url = f"{base_url}{sep}ordering=-current_datetime"
        # This endpoint is not paginated and returns the full log
        return _fetch_data_from_url(url, is_paginated=False, timeout=15)
    


    # -------------- forex prices ----------------------
    def fetch_forex_prices(self, product: str, **kw) -> Optional[Dict[str, float]]:
        """Return {'bid': …, 'ask': …, 'timestamp': …} or None.

        • NEW: Handles synthetic spread (e.g. gbpeur_s) and combo (e.g. gbpeur_c) prices.
        • Simulation mode  → REST endpoint with ?db=tradedb_sim (no gateway)
        • Live mode        → gateway first, REST fallback on failure
        """
        sym = product.lower()

        # --- Synthetic Price Calculation ---
        if len(sym) == 8 and (sym.endswith('_s') or sym.endswith('_c')):
            sym1 = sym[:3]
            sym2 = sym[3:6]
            op = sym[-1]

            logger.info(f"Calculating synthetic price for {sym.upper()} ({sym1.upper()} {'-' if op == 's' else '+'} {sym2.upper()})")

            # Fetch prices for the two underlying symbols recursively
            prices1 = self.fetch_forex_prices(sym1, **kw)
            prices2 = self.fetch_forex_prices(sym2, **kw)

            if not prices1 or not prices2:
                logger.warning(f"Could not get one or both underlying prices for synthetic symbol {sym.upper()}.")
                return None

            ask1, bid1 = prices1.get('ask'), prices1.get('bid')
            ask2, bid2 = prices2.get('ask'), prices2.get('bid')
            # Use the latest timestamp of the two
            ts1 = prices1.get('timestamp', 0)
            ts2 = prices2.get('timestamp', 0)
            latest_ts = max(ts1, ts2) if ts1 and ts2 else (ts1 or ts2)


            if not all(isinstance(p, (int, float)) for p in [ask1, bid1, ask2, bid2]):
                 logger.warning(f"Missing bid/ask values for one or both underlying symbols of {sym.upper()}.")
                 return None

            new_ask, new_bid = None, None

            if op == 's':  # Spread: ask1 - bid2, bid1 - ask2
                new_ask = ask1 - bid2
                new_bid = bid1 - ask2
            elif op == 'c':  # Combo: ask1 + ask2, bid1 + bid2
                new_ask = ask1 + ask2
                new_bid = bid1 + bid2

            return {"bid": new_bid, "ask": new_ask, "timestamp": latest_ts}
        # --- End Synthetic Price Calculation ---

        # ─── Simulation: skip gateway entirely ───────────────────────────
        if self.is_simulation_mode:
            base_url = self._get_url_with_sim_mode(constants.ENDPOINT_FOREX_PRICES_APP)
            df = _fetch_data_from_url(
                base_url,
                is_forex_price=True,
                is_paginated=False,
                timeout=kw.get("timeout", 5),
            )
            return self._parse_legacy_price_df(df, sym)
        # -----------------------------------------------------------------

        # 1️⃣  live gateway
        gw_url = f"{PRICE_GATEWAY_URL}/price/{sym}"
        try:
            r = requests.get(gw_url, timeout=kw.get("timeout", 1.5))
            r.raise_for_status()
            js = r.json()
            return {"bid": js["bid"], "ask": js["ask"], "timestamp": js["timestamp"]}
        except Exception as e:
            logger.warning("Gateway %s unavailable (%s) – using fallback", gw_url, e)

        # 2️⃣ fallback REST
        base_url = self._get_url_with_sim_mode(constants.ENDPOINT_FOREX_PRICES_APP)
        df = _fetch_data_from_url(
            base_url,
            is_forex_price=True,
            is_paginated=False,
            timeout=kw.get("timeout", 5),
        )
        return self._parse_legacy_price_df(df, sym)

    # ------------ helper to parse legacy comma string -------------
    def _parse_legacy_price_df(self, df: pd.DataFrame, sym: str) -> Optional[Dict[str, float]]:
        if df.empty or "current_prices" not in df.columns:
            logger.warning("Legacy forex DF empty/missing for %s", sym)
            return None
        try:
            price_str = df["current_prices"].iloc[0]
        except IndexError:
            logger.warning("Legacy forex DF had no rows for %s", sym)
            return None
        if not isinstance(price_str, str):
            logger.warning("Invalid current_prices entry for %s: %s", sym, price_str)
            return None

        parts = price_str.split(",")
        if len(parts) % 2:
            logger.warning("Malformed price string for %s: %s", sym, price_str)
            return None

        data: dict[str, float] = {}
        for i in range(0, len(parts), 2):
            key, val = parts[i].strip(), parts[i + 1].strip()
            kp = key.split("_")
            if len(kp) < 2:
                continue
            prod_prefix, side = kp[0].lower(), kp[-1].lower()
            if prod_prefix == sym and side in {"bid", "ask"}:
                num = utils.parse_numeric_input(val, None)
                if num is not None:
                    data[side] = num
        if "bid" in data and "ask" in data:
            return data
        logger.warning("Could not extract bid+ask for %s", sym)
        return None

    # -------------- post helper -----------------------
    def post_data_to_endpoint(self, base_endpoint: str, data_payload: dict[str, Any] | list[dict[str, Any]], **kw) -> bool:
        url = self._get_url_with_sim_mode(base_endpoint)
        return _put_data_to_url(url, data_payload, timeout=kw.get("timeout", 10))

    # 2025-07-15: Added for S11 config updates
    # ──────────────────────────────────────────────────────────
    def post_config_update(self, config_name: str, config_value: str) -> bool:
        """
        Update a config entry using the same GET-with-query approach that the
        lifecycle update uses.  Works in both LIVE and SIM modes because
        _get_url_with_sim_mode() adds ?simulation=1 automatically.
        """
        query = {
            "config_name": config_name,
            "config_value": config_value,
        }

        base_url = self._get_url_with_sim_mode(constants.ENDPOINT_CONFIG_UPDATE)

        # Ensure the URL ends with a slash so DRF routes correctly
        #endpoint = constants.ENDPOINT_CONFIG_UPDATE.rstrip("/") + "/"
        #base_url = self._get_url_with_sim_mode(endpoint)

        sep      = "&" if "?" in base_url else "?"
        url      = f"{base_url}{sep}{urlencode(query)}"

        try:
            resp = requests.get(url, timeout=10)   # ← the server only allows GET
            resp.raise_for_status()
            logger.debug(
                "Config update OK: %s=%s  (status %s)",
                config_name, config_value, resp.status_code,
            )
            return True
        except requests.RequestException as e:
            logger.error(
                "Config update failed: %s\nResponse: %s",
                e,
                getattr(e, "response", None) and e.response.text,
            )
            return False
