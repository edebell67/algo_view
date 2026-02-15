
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
OPEN_TRADES_ENDPOINT  = f"{BASE_URL}/vwCombined_trades_open"
CLOSED_TRADES_ENDPOINT= f"{BASE_URL}/vwCombined_trades_closed"
FOREX_PRICES_ENDPOINT = f"{BASE_URL}/vw_000_fx_quotes"
EXECUTE_SIM_TRADE_ENDPOINT= f"{BASE_URL}/execute_trade_sim/"
PRODUCT_TO_TRADE      = "gbp"
LOG_FILE              = os.path.join(STRATEGY_DIR, "logs", f"{os.path.splitext(os.path.basename(__file__))[0]}.log")
POLL_INTERVAL_SEC     = 10    # sleep between cycles
RECENT_TRADES_LIMIT: Final[int] = 50


# Dynamically derive the script's filename (without path) for use in trade reason
try:
    SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]  # e.g., "trade_executor"
except NameError:
    # Fallback when __file__ is not available (e.g., interactive sessions)
    SCRIPT_NAME = "unknown_script"


# 2025-08-17: Start of changes for daily log rotation fix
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
# 2025-08-17: End of changes for daily log rotation fix

# --- Setup Logging ---
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", f"{SCRIPT_NAME}.log")
setup_daily_log_file(LOG_FILE)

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



def analyze_closed_trades(limit: int) -> Tuple[int, int, float, float, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Analyzes recently closed trades for profitability by signal."""
    params = {"db": DB_NAME, "_limit": limit, "product": PRODUCT_TO_TRADE, "_sort": "created.desc"}
    closed_trades_data = fetch_data(CLOSED_TRADES_ENDPOINT, params=params)
    logging.info(f"Raw closed_trades_data from API: {closed_trades_data}")

    buy_profit_count = 0
    sell_profit_count = 0
    sum_buy_alt_net_return = 0.0
    sum_sell_alt_net_return = 0.0
    latest_profitable_buy_trade = None
    latest_profitable_sell_trade = None

    if not closed_trades_data or "data" not in closed_trades_data:
        logging.warning("Closed trades API response missing 'data'.")
        return buy_profit_count, sell_profit_count, sum_buy_alt_net_return, sum_sell_alt_net_return, latest_profitable_buy_trade, latest_profitable_sell_trade

    trades = closed_trades_data["data"]
    if all(isinstance(item, str) for item in trades):
        logging.info("Parsing list of JSON strings in closed trades …")
        trades = [json.loads(item) for item in trades]

    for trade in trades:
        logging.info(f"  Processing closed trade: Model='{trade.get('model')}', Signal='{trade.get('signal')}', AltNetReturn='{trade.get('alt_net_return')}', Timestamp='{trade.get('timestamp')}'")
        alt_net_return = trade.get("alt_net_return", 0.0)
        if alt_net_return > 0:
            if trade.get("signal") == "buy":
                buy_profit_count += 1
                sum_buy_alt_net_return += alt_net_return
                if latest_profitable_buy_trade is None:
                    latest_profitable_buy_trade = trade
                    logging.info(f"    Setting latest_profitable_buy_trade to: Model='{trade.get('model')}', Timestamp='{trade.get('timestamp')}'")
            elif trade.get("signal") == "sell":
                sell_profit_count += 1
                sum_sell_alt_net_return += alt_net_return
                if latest_profitable_sell_trade is None:
                    latest_profitable_sell_trade = trade
                    logging.info(f"    Setting latest_profitable_sell_trade to: Model='{trade.get('model')}', Timestamp='{trade.get('timestamp')}'")

    return buy_profit_count, sell_profit_count, sum_buy_alt_net_return, sum_sell_alt_net_return, latest_profitable_buy_trade, latest_profitable_sell_trade


def clean_recently_placed_trades(recently_placed_trades: set) -> None:
    """Removes trades from the in-memory cache if they are no longer open in the API."""
    trades_to_remove = set()
    for model_name, signal in recently_placed_trades:
        params = {"db": DB_NAME, "model": model_name, "signal": signal, "tradeable": 1, "trade_reason": SCRIPT_NAME}
        open_trades = fetch_data(OPEN_TRADES_ENDPOINT, params=params)
        if not open_trades or "data" not in open_trades or not open_trades["data"]:
            logging.info(f"  Trade (Model='{model_name}', Signal='{signal}') no longer open in API. Removing from cache.")
            trades_to_remove.add((model_name, signal))

    for trade in trades_to_remove:
        recently_placed_trades.remove(trade)


def has_open_trade(model_name: str, signal: str, recently_placed_trades: set) -> bool:
    """
    True if an open, tradeable trade exists for (model, signal).
    Filtering for tradeable!=0 is done client-side to avoid ugly query strings.
    """
    if (model_name, signal) in recently_placed_trades:
        logging.debug(f"  Trade (Model='{model_name}', Signal='{signal}') found in in-memory cache. Returning True.")
        return True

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

def execute_trade_sim(signal_type: str, model_name: str, price: float) -> None:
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
    recently_placed_trades = set() # In-memory cache for trades placed in this session
    while True:
        logging.info("— New cycle —")
        clean_recently_placed_trades(recently_placed_trades)

        forex_prices_data = fetch_data(FOREX_PRICES_ENDPOINT, params={"db": DB_NAME})
        live_forex_price = None
        if forex_prices_data and "data" in forex_prices_data:
            for item in forex_prices_data["data"]:
                if item.get("code") == PRODUCT_TO_TRADE:
                    bid_price = item.get("bid")
                    ask_price = item.get("ask")
                    if bid_price is not None and ask_price is not None:
                        live_forex_price = (bid_price + ask_price) / 2
                        break
        
        if live_forex_price is None:
            logging.warning(f"Could not fetch live forex price for {PRODUCT_TO_TRADE}. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        buy_profit_count, sell_profit_count, sum_buy_alt_net_return, sum_sell_alt_net_return, latest_profitable_buy_trade, latest_profitable_sell_trade = analyze_closed_trades(RECENT_TRADES_LIMIT)

        trade_executed = False
        model_to_trade = None
        signal_to_trade = None

        # Buy Criteria
        if buy_profit_count > sell_profit_count and sum_buy_alt_net_return > sum_sell_alt_net_return:
            if latest_profitable_buy_trade:
                model_to_trade = latest_profitable_buy_trade.get("model")
                signal_to_trade = "buy"
                logging.info(f"Buy criteria met. Latest profitable buy trade: Model='{model_to_trade}'")
            else:
                logging.info("Buy criteria met, but no latest profitable buy trade found.")

        # Sell Criteria
        elif sell_profit_count > buy_profit_count and sum_sell_alt_net_return > sum_buy_alt_net_return:
            if latest_profitable_sell_trade:
                model_to_trade = latest_profitable_sell_trade.get("model")
                signal_to_trade = "sell"
                logging.info(f"Sell criteria met. Latest profitable sell trade: Model='{model_to_trade}'")
            else:
                logging.info("Sell criteria met, but no latest profitable sell trade found.")

        if model_to_trade and signal_to_trade:
            open_trade_exists = has_open_trade(model_to_trade, signal_to_trade, recently_placed_trades)
            logging.info(f"  Check for existing open trade for Model='{model_to_trade}', Signal='{signal_to_trade}': {open_trade_exists}")

            if not open_trade_exists:
                logging.info(f"Conditions met — executing {signal_to_trade} trade for Model='{model_to_trade}'.")
                execute_trade_sim(signal_to_trade, model_to_trade, live_forex_price)
                trade_executed = True
                recently_placed_trades.add((model_to_trade, signal_to_trade))
                time.sleep(2) # Add a short delay to allow trade to reflect in API
            else:
                logging.info(f"Skipped — open trade already exists for Model='{model_to_trade}', Signal='{signal_to_trade}'.")
        else:
            logging.info("No trade criteria met or no suitable trade found.")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    main()

if __name__ == "__main__":
    main()
