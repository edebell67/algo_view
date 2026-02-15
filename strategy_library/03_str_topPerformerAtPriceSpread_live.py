
import requests
import time
import logging
import json,os
from datetime import datetime
from typing import Final # Added for Final type hint

VERSION: Final[str] = "1.0.0"  # 2025-08-12: Initial versioning for strategy files.

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
API_ENDPOINT = "http://127.0.0.1:8000/api/vw_106_ModelPerformance_alt"
OPEN_TRADES_ENDPOINT = "http://127.0.0.1:8000/api/vwCombined_trades_open"
EXECUTE_TRADE_ENDPOINT = "http://127.0.0.1:8000/api/execute_trade/"
PRODUCT_TO_TRADE = "gbp"
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", f"{os.path.splitext(os.path.basename(__file__))[0]}.log")

SIM_DB_SUFFIX: Final[str] = "?db=tradedb_sim" # The suffix to be used by the client
ALT_NET_RETURN_THRESHOLD: Final[int] = -100 # Threshold for alt_net_return to trigger a trade
TOP_N_MODELS: Final[int] = 3 # Number of top models to consider
POLL_INTERVAL_SEC=30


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

def fetch_data(url):
    """Fetches and recursively decodes JSON data from a given API endpoint."""
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()

        # Recursively parse the data if it's a string (handles multiple layers of encoding)
        while isinstance(data, str):
            logging.info("Detected nested JSON string, parsing again...")
            data = json.loads(data)

        return data

    except requests.exceptions.RequestException as e:
        logging.error(f"Error fetching data from {url}: {e}")
        return None
    except json.JSONDecodeError as e:
        logging.error(f"Error decoding JSON from {url}: {e}")
        return None

def get_top_n_signals_and_prices(data):
    """Filters data for the specified product and finds the top N signals by total_return."""
    if not data or 'data' not in data:
        logging.warning("API response is missing the 'data' key.")
        return []

    signal_list = data['data']

    try:
        # If the API returns a list of JSON strings, parse each one.
        if all(isinstance(item, str) for item in signal_list):
            logging.info("Detected list of JSON strings, parsing each item...")
            signal_list = [json.loads(item) for item in signal_list]

        gbp_signals = [s for s in signal_list if s.get("product") == PRODUCT_TO_TRADE]
        if not gbp_signals:
            logging.info(f"No signals found for product: {PRODUCT_TO_TRADE}")
            return []

        # Sort by total_return in descending order and get the top N
        sorted_signals = sorted(gbp_signals, key=lambda x: x.get("total_return", 0), reverse=True)
        top_n_signals = []
        for i in range(min(TOP_N_MODELS, len(sorted_signals))):
            best_signal = sorted_signals[i]
            fx_midprice = best_signal.get("fx_midprice")
            top_n_signals.append((best_signal, fx_midprice))

        return top_n_signals
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logging.error(f"Error processing signal data: {e}")
        return []

def has_open_trade(model_name, signal):
    """Checks if there is an open, tradeable trade for a given model and signal."""
    # Construct the URL with query parameters for model, signal, and tradeable status
    filtered_open_trades_url = f"{OPEN_TRADES_ENDPOINT}?model={model_name}&signal={signal}&tradeable!=0"
    open_trades_data = fetch_data(filtered_open_trades_url)
    if not open_trades_data or 'data' not in open_trades_data:
        logging.warning("Open trades API response is missing the 'data' key or is empty.")
        return False

    trade_list = open_trades_data['data']

    try:
        if all(isinstance(item, str) for item in trade_list):
            logging.info("Detected list of JSON strings in open trades, parsing each item...")
            trade_list = [json.loads(item) for item in trade_list]

        for trade in trade_list:
            if (trade.get('model') == model_name and
                    trade.get('signal') == signal and
                    trade.get('tradeable') != 0 and
                    trade.get('trade_reason') == SCRIPT_NAME):
                return True # Found an active, matching trade
        return False # No active, matching trades found
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logging.error(f"Error processing open trades data: {e}")
        return False # Fail safe

def execute_trade(signal_type, price, model_name):
    """Calls the FastAPI server to execute the trade stored procedure."""
    try:
        payload = {
            "model": model_name,
            "signal": signal_type,
            "trade_reason": SCRIPT_NAME
        }
        response = requests.post(EXECUTE_TRADE_ENDPOINT, json=payload)
        response.raise_for_status() # Raise an exception for bad status codes
        logging.info(f"Successfully called trade execution endpoint for model '{model_name}', signal '{signal_type}'.")
        logging.info(f"Response: {response.json()}")
    except requests.exceptions.RequestException as e:
        logging.error(f"Error calling trade execution endpoint: {e}")

def main():
    """Main execution loop."""
    logging.info("Starting standalone trade executor...")
    while True:
        logging.info("--- New Cycle ---")
        model_data = fetch_data(API_ENDPOINT)
        top_n_signals = get_top_n_signals_and_prices(model_data)

        if not top_n_signals:
            logging.info("No valid signals found. Ending cycle.")
            time.sleep(10)
            continue

        for best_signal_data, current_price in top_n_signals:
            model_name = best_signal_data.get("model")
            signal = best_signal_data.get("signal")

            if not all([model_name, signal]):
                logging.warning("Signal data is incomplete for one of the top models. Skipping. Data: %s", best_signal_data)
                continue

            # --- Detailed Evaluation Log ---
            logging.info("--- Evaluating Potential Trade for Model: '%s' | Signal: '%s' ---", model_name, signal.upper())

            # Check for existing trades
            open_trade_exists = has_open_trade(model_name, signal)
            logging.info(f"  2. Check for existing open trade: {open_trade_exists}")

            if open_trade_exists:
                logging.info("  OUTCOME: SKIPPED - An active trade for this model and signal already exists.\n")
                continue

            # New logic: Check for alt_net_return < ALT_NET_RETURN_THRESHOLD
            trade_triggered_by_alt_net_return = False
            # Fetch all open trades for the model/signal, regardless of tradeable status
            all_open_trades_url = f"{OPEN_TRADES_ENDPOINT}?model={model_name}&signal={signal}"
            all_open_trades_data = fetch_data(all_open_trades_url)

            if all_open_trades_data and 'data' in all_open_trades_data:
                trade_list_for_alt_net_return_check = all_open_trades_data['data']
                if all(isinstance(item, str) for item in trade_list_for_alt_net_return_check):
                    trade_list_for_alt_net_return_check = [json.loads(item) for item in trade_list_for_alt_net_return_check]

                for trade in trade_list_for_alt_net_return_check:
                    alt_net_return = trade.get('alt_net_return', 0) # Default to 0 if not present
                    if alt_net_return < ALT_NET_RETURN_THRESHOLD:
                        logging.info(f"  3. Alt_net_return condition met: {alt_net_return} < {ALT_NET_RETURN_THRESHOLD}")
                        execute_trade(signal, current_price, model_name)
                        trade_triggered_by_alt_net_return = True
                        break # Trigger only one trade per cycle based on this condition

            if trade_triggered_by_alt_net_return:
                logging.info("  OUTCOME: TRADE GENERATED - Alt_net_return condition met.\n")
            else:
                logging.info("  OUTCOME: SKIPPED - Alt_net_return condition not met.\n")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    setup_daily_log_file(LOG_FILE)
    main()
