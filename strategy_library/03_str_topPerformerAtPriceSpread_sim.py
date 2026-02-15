import requests
import time
import logging
import json,os
from datetime import datetime
from typing import Any, Dict, Optional, Tuple, Final

VERSION: Final[str] = "1.0.0"  # 2025-08-12: Initial versioning for strategy files.

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_URL              = "http://127.0.0.1:8000/api"
DB_NAME               = "tradedb_sim"
API_ENDPOINT          = f"{BASE_URL}/vw_106_ModelPerformance_alt"
OPEN_TRADES_ENDPOINT  = f"{BASE_URL}/vwCombined_trades_open"
EXECUTE_TRADE_ENDPOINT= f"{BASE_URL}/execute_trade"
EXECUTE_SIM_TRADE_ENDPOINT= f"{BASE_URL}/execute_trade_sim/"
PRODUCT_TO_TRADE      = "gbp"
LOG_FILE              = os.path.join(STRATEGY_DIR, "logs", f"{os.path.splitext(os.path.basename(__file__))[0]}.log")
POLL_INTERVAL_SEC     = 10    # sleep between cycles
ALT_NET_RETURN_THRESHOLD: Final[int] = -100 # Threshold for alt_net_return to trigger a trade
TOP_N_MODELS: Final[int] = 3 # Number of top models to consider


# Dynamically derive the script's filename (without path) for use in trade reason
try:
    SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]  # e.g., "trade_executor"
except NameError:
    # Fallback when __file__ is not available (e.g., interactive sessions)
    SCRIPT_NAME = "unknown_script"


# 2025-08-17: Start of refined changes for daily log rotation fix
def setup_daily_log_file(log_file_path):
    """Set up log file with daily rotation based on file creation date."""
    # Ensure the logs directory exists
    log_dir = os.path.dirname(log_file_path)
    os.makedirs(log_dir, exist_ok=True)

    # Check if log file exists and needs renaming (from previous day)
    if os.path.exists(log_file_path):
        creation_time = os.path.getctime(log_file_path)
        creation_date = datetime.fromtimestamp(creation_time).date()
        current_date = datetime.now().date()
        
        if creation_date < current_date:
            # Construct the new name with timestamp
            timestamp = creation_date.strftime("%Y%m%d")
            base_name = os.path.splitext(log_file_path)[0]
            extension = os.path.splitext(log_file_path)[1]
            new_name = f"{base_name}_{timestamp}{extension}"
            
            try:
                # Attempt to rename the old log file
                # First, try to remove the destination if it exists, to prevent FileExistsError
                if os.path.exists(new_name):
                    os.remove(new_name)
                os.rename(log_file_path, new_name)
                # If successful, a new log file will be created when logging starts
            except (PermissionError, FileExistsError) as e:
                # If renaming fails (e.g., file is still in use),
                # we'll just log to the existing file for this run.
                # This prevents the script from crashing on startup.
                # The old log will be overwritten or appended to, depending on handler mode.
                # For now, we'll just let it continue and log the error.
                logging.warning(f"Could not rename old log file {log_file_path} to {new_name}. Error: {e}. It might be in use or the destination already exists.")
                # We might want to add a more robust fallback here, like logging to a temp file.
                # For simplicity, we'll proceed with the existing log_file_path.

    # Configure logging for the current run
    # Get the root logger
    root_logger = logging.getLogger()
    
    # Clear existing handlers to prevent duplicates, especially on restarts
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
        handler.close() # Close the handler to release file locks

    # Add new handlers
    file_handler = logging.FileHandler(log_file_path)
    file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    root_logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    root_logger.addHandler(stream_handler)

    root_logger.setLevel(logging.DEBUG)
# 2025-08-17: End of refined changes for daily log rotation fix

# --- Setup Logging ---
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", f"{SCRIPT_NAME}.log")
setup_daily_log_file(LOG_FILE)

# ---------- Helpers --------------------------------------------------------- #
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


def get_top_n_signals_and_prices(data: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[float]]:
    """Return (best-signal-dict, fx_midprice) for PRODUCT_TO_TRADE."""
    if not data or "data" not in data:
        logging.warning("API response missing 'data' key.")
        return []

    signals_raw = data["data"]

    # Parse any nested JSON strings
    if all(isinstance(item, str) for item in signals_raw):
        logging.info("Parsing list of JSON strings from signal list …")
        signals_raw = [json.loads(item) for item in signals_raw]
    # 2025-08-11 - Added debug logging for signals_raw after parsing.
    logging.debug(f"Signals raw after parsing: {signals_raw}")

    # Filter for product
    signals = [s for s in signals_raw if s.get("product") == PRODUCT_TO_TRADE]
    # 2025-08-11 - Added debug logging for signals before checking for emptiness.
    logging.debug(f"Signals after product filter: {signals}")
    if not signals:
        logging.info(f"No signals found for product: {PRODUCT_TO_TRADE}")
        return []

    # Sort by total_return in descending order and get the top N
    sorted_signals = sorted(signals, key=lambda x: x.get("total_return", 0), reverse=True)
    top_n_signals = []
    for i in range(min(TOP_N_MODELS, len(sorted_signals))):
        best_signal = sorted_signals[i]
        fx_midprice = best_signal.get("fx_midprice")
        top_n_signals.append((best_signal, fx_midprice))

    return top_n_signals


def has_open_trade(model_name: str, signal: str) -> bool:
    """
    True if an open, tradeable trade exists for (model, signal).
    Filtering for tradeable!=0 is done client-side to avoid ugly query strings.
    """
    logging.debug(f"has_open_trade called for Model='{model_name}', Signal='{signal}'")
    params = {"db": DB_NAME, "model": model_name, "signal": signal, "trade_reason": SCRIPT_NAME}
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
        logging.info(f"Sending payload to {EXECUTE_SIM_TRADE_ENDPOINT}?db={DB_NAME}: {payload}") # 2025-08-11 - Added payload logging for debugging.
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


# ---------- Main loop ------------------------------------------------------- #
def main() -> None:
    logging.info("Standalone trade executor started.")
    while True:
        logging.info("— New cycle —")
        model_data = fetch_data(API_ENDPOINT, params={"db": DB_NAME})
        top_n_signals = get_top_n_signals_and_prices(model_data)

        if not top_n_signals:
            logging.info("No valid signals found; sleeping.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        for best, price in top_n_signals:
            model_name = best.get("model")
            signal     = best.get("signal")

            logging.info(f"Evaluating: Model='{model_name}'  Signal='{signal.upper()}'")

            if has_open_trade(model_name, signal):
                logging.info("Skipped — open trade already exists.")
                continue

            # New logic: Check for alt_net_return < ALT_NET_RETURN_THRESHOLD
            trade_triggered_by_alt_net_return = False
            # Fetch all open trades for the model/signal, regardless of tradeable status
            all_open_trades_url = f"{OPEN_TRADES_ENDPOINT}"
            all_open_trades_params = {"db": DB_NAME, "model": model_name, "signal": signal}
            all_open_trades_data = fetch_data(all_open_trades_url, params=all_open_trades_params)

            if all_open_trades_data and 'data' in all_open_trades_data:
                trade_list_for_alt_net_return_check = all_open_trades_data['data']
                if all(isinstance(item, str) for item in trade_list_for_alt_net_return_check):
                    trade_list_for_alt_net_return_check = [json.loads(item) for item in trade_list_for_alt_net_return_check]

                for trade in trade_list_for_alt_net_return_check:
                    alt_net_return = trade.get('alt_net_return', 0) # Default to 0 if not present
                    if alt_net_return < ALT_NET_RETURN_THRESHOLD:
                        logging.info(f"  Alt_net_return condition met: {alt_net_return} < {ALT_NET_RETURN_THRESHOLD}")
                        execute_trade_sim(signal, price, model_name)
                        trade_triggered_by_alt_net_return = True
                        break # Trigger only one trade per cycle based on this condition

            if trade_triggered_by_alt_net_return:
                logging.info("  OUTCOME: TRADE GENERATED - Alt_net_return condition met.\n")
            else:
                logging.info("  OUTCOME: SKIPPED - Alt_net_return condition not met.\n")

        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    main()
