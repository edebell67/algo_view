
import requests
import time
import logging
import json,os
from typing import Any, Dict, Optional, Tuple, Final

VERSION: Final[str] = "1.0.0"  # 2025-08-12: Initial versioning for strategy files.

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_URL              = "http://127.0.0.1:8000/api"
DB_NAME               = "tradedb_sim"
API_ENDPOINT          = f"{BASE_URL}/vw_106_ModelPerformance_alt"
OPEN_TRADES_ENDPOINT  = f"{BASE_URL}/vwCombined_trades_open"
EXECUTE_SIM_TRADE_ENDPOINT= f"{BASE_URL}/execute_trade_sim/"
PRODUCT_TO_TRADE      = "gbp"
LOG_FILE              = os.path.join(STRATEGY_DIR, "logs", "01_str_topPerformerAtAvgPrice_sim.log")
POLL_INTERVAL_SEC     = 10    # sleep between cycles


# Dynamically derive the script's filename (without path) for use in trade reason
try:
    SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]  # e.g., "trade_executor"
except NameError:
    # Fallback when __file__ is not available (e.g., interactive sessions)
    SCRIPT_NAME = "unknown_script"


# --- Setup Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)

def fetch_data(url: str, *, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """GET `url` with query params and return fully-decoded JSON (recursive)."""
    try:
        logging.debug(f"Fetching {url} with params={params}")
        response = requests.get(url, params=params, timeout=10)
        response.raise_for_status()
        data = response.json()

        # Handle double-encoded JSON from some FastAPI SQL adapters
        while isinstance(data, str):
            logging.info("Detected nested JSON string, parsing again …")
            data = json.loads(data)

        return data

    except (requests.RequestException, json.JSONDecodeError) as exc:
        logging.error(f"Error fetching/decoding JSON from {url}: {exc}")
        return None

def get_best_signal_and_price(data: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[float]]:
    """Return (best-signal-dict, fx_midprice) for PRODUCT_TO_TRADE."""
    if not data or "data" not in data:
        logging.warning("API response missing 'data' key.")
        return None, None

    signals_raw = data["data"]

    # Parse any nested JSON strings
    if all(isinstance(item, str) for item in signals_raw):
        logging.info("Parsing list of JSON strings from signal list …")
        signals_raw = [json.loads(item) for item in signals_raw]

    # Filter for product
    signals = [s for s in signals_raw if s.get("product") == PRODUCT_TO_TRADE]
    if not signals:
        logging.info(f"No signals found for product: {PRODUCT_TO_TRADE}")
        return None, None

    best = max(signals, key=lambda x: x.get("total_return", 0))
    return best, best.get("fx_midprice")

def has_open_trade(model_name: str, signal: str) -> bool:
    """
    True if an open, tradeable trade exists for (model, signal).
    Filtering for tradeable!=0 is done client-side to avoid ugly query strings.
    """
    logging.debug(f"has_open_trade called for Model='{model_name}', Signal='{signal}'")
    params = {"db": DB_NAME, "model": model_name, "signal": signal, "trade_reason": SCRIPT_NAME} # 2025-08-11 - Removed 'tradeable' filter for client-side check.
    open_trades = fetch_data(OPEN_TRADES_ENDPOINT, params=params)
    logging.debug(f"API call to {OPEN_TRADES_ENDPOINT} with params={params} returned: {open_trades}")

    if not open_trades or "data" not in open_trades:
        logging.warning("Open-trades response missing 'data'.")
        return False

    trades = open_trades["data"]
    if all(isinstance(item, str) for item in trades):
        logging.info("Parsing list of JSON strings in open trades …")
        trades = [json.loads(item) for item in trades]

    for t in trades:
        trade_model = t.get("model")
        trade_signal = t.get("signal")
        trade_tradeable = t.get("tradeable", 0)
        # trade_reason is now filtered by API, no need to check here

        logging.debug(f"  Checking trade: Model='{trade_model}', Signal='{trade_signal}', Tradeable='{trade_tradeable}'")
        model_match = (trade_model == model_name)
        signal_match = (trade_signal == signal)
        tradeable_match = (trade_tradeable != 0)

        logging.debug(f"    Conditions: Model Match={model_match}, Signal Match={signal_match}, Tradeable Match={tradeable_match}")

        if (
            model_match
            and signal_match
            and tradeable_match
        ):
            logging.debug(f"  Match found for Model='{model_name}', Signal='{signal}'. Returning True.")
            return True
    logging.debug(f"  No matching open trade found for Model='{model_name}', Signal='{signal}'. Returning False.")
    return False

def execute_trade_sim(signal_type: str, price: float, model_name: str) -> None:
    """Invoke trade-execution endpoint (POST)."""
    payload = {
        "model": model_name,
        "signal": signal_type,
        "trade_reason": SCRIPT_NAME, # 2025-08-11 - Changed 'reason' to 'trade_reason' as per API expectation.
        # price is informational; backend may ignore it
        "price": price
    }
    try:
        logging.debug(f"POST {EXECUTE_SIM_TRADE_ENDPOINT}?db={DB_NAME}  payload={payload}")
        resp = requests.post(
            EXECUTE_SIM_TRADE_ENDPOINT,
            params={"db": DB_NAME},
            json=payload,
            timeout=10,
        )
        resp.raise_for_status()
        logging.info(f"Trade executed for model='{model_name}', signal='{signal_type}'. Response: {resp.json()}")
    except requests.RequestException as exc:
        logging.error(f"Error calling trade-execution endpoint: {exc}")

def main() -> None:
    logging.info("Standalone trade executor started.")
    while True:
        logging.info("— New cycle —")
        model_data = fetch_data(API_ENDPOINT, params={"db": DB_NAME})
        best, price = get_best_signal_and_price(model_data)

        if not best or price is None:
            logging.info("No valid signal found; sleeping.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        model_name = best.get("model")
        signal     = best.get("signal")

        if not all([model_name, signal]):
            logging.warning("Signal data is incomplete. Skipping. Data: %s", best)
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # --- Detailed Evaluation Log ---
        logging.info("--- Evaluating Potential Trade ---")
        logging.info(f"  1. Model: '{model_name}' | Signal: '{signal.upper()}'")

        # Check for existing trades
        open_trade_exists = has_open_trade(model_name, signal)
        logging.info(f"  2. Check for existing open trade: {open_trade_exists}")

        if open_trade_exists:
            logging.info("  OUTCOME: SKIPPED - An active trade for this model and signal already exists.\n")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # Evaluate trade logic
        current_price_float = float(price)
        avg_profitable_price_float = float(best.get("avg_profitable_entry_price"))
        trade_generated = False

        logging.info("  3. Evaluating price condition...")
        if signal == 'sell':
            condition_met = current_price_float < avg_profitable_price_float
            logging.info("     - Condition: Is %s < %s? -> %s", current_price_float, avg_profitable_price_float, condition_met)
            if condition_met:
                execute_trade_sim('sell', price, model_name)
                trade_generated = True

        elif signal == 'buy':
            condition_met = current_price_float > avg_profitable_price_float
            logging.info("     - Condition: Is %s > %s? -> %s", current_price_float, avg_profitable_price_float, condition_met)
            if condition_met:
                execute_trade_sim('buy', price, model_name)
                trade_generated = True

        # Final outcome log
        if trade_generated:
            logging.info("  OUTCOME: TRADE GENERATED - Conditions were met.\n")
        else:
            logging.info("  OUTCOME: SKIPPED - Price conditions were not met.\n")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    main()
