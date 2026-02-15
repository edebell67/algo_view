import requests
import time
import logging
import json,os
from datetime import datetime
from datetime import timedelta
from typing import Final # Added for Final type hint

VERSION: Final[str] = "1.0.0"  # 2025-08-12: Initial versioning for strategy files.

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
CLOSED_TRADES_ENDPOINT = "http://127.0.0.1:8000/api/vwCombined_trades_closed"
EXECUTE_TRADE_ENDPOINT = "http://127.0.0.1:8000/api/execute_trade/"
PRODUCT_TO_TRADE = "gbp"
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", f"{os.path.splitext(os.path.basename(__file__))[0]}.log")

# --- Strategy Parameters ---
DURATION_THRESHOLD_MINUTES: Final[int] = 10
POLL_INTERVAL_SEC: Final[int] = 30

# Dynamically derive the script's filename (without path) for use in trade reason
try:
    SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]  # e.g., "trade_executor"
except NameError:
    # Fallback when __file__ is not available (e.g., interactive sessions)
    SCRIPT_NAME = "unknown_script"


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

def get_closed_trades():
    """Fetches closed trades from the CLOSED_TRADES_ENDPOINT."""
    closed_trades_data = fetch_data(CLOSED_TRADES_ENDPOINT)
    if not closed_trades_data or 'data' not in closed_trades_data:
        logging.warning("Closed trades API response is missing the 'data' key or is empty.")
        return []

    trade_list = closed_trades_data['data']
    try:
        # Ensure all items are parsed if they are JSON strings
        if all(isinstance(item, str) for item in trade_list):
            trade_list = [json.loads(item) for item in trade_list]
        return trade_list
    except json.JSONDecodeError as e:
        logging.error(f"Error decoding JSON from closed trades data: {e}")
        return []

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
    """Main execution loop for 06_str_topPerformerShortDuration_live.py."""
    logging.info(f"Starting 06_str_topPerformerShortDuration_live.py (Version: {VERSION}) at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}...")
    logging.info(f"Configuration: PRODUCT_TO_TRADE={PRODUCT_TO_TRADE}, DURATION_THRESHOLD_MINUTES={DURATION_THRESHOLD_MINUTES}")
    while True:
        logging.info("--- New Cycle ---")
        
        closed_trades = get_closed_trades()
        logging.info(f"Fetched {len(closed_trades)} closed trades.")
        if not closed_trades:
            logging.info("No closed trades data found. Ending cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # Step 1: Get Most Recent Close
        most_recent_trade = None
        if closed_trades:
            # Sort by 'last_update' to find the most recent one
            for trade in closed_trades:
                if 'last_update' in trade and isinstance(trade['last_update'], str):
                    try:
                        trade['last_update_dt'] = datetime.fromisoformat(trade['last_update'].replace('Z', '+00:00'))
                    except ValueError:
                        logging.warning(f"Could not parse last_update: {trade['last_update']}")
                        trade['last_update_dt'] = datetime.min
                else:
                    trade['last_update_dt'] = datetime.min

            most_recent_trade = max(closed_trades, key=lambda x: x.get('last_update_dt', datetime.min))
            logging.info(f"Most recent closed trade: {most_recent_trade.get('model')} {most_recent_trade.get('signal')} at {most_recent_trade.get('last_update')}")

        if not most_recent_trade:
            logging.info("No valid most recent trade found. Ending cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # Step 2: Evaluate Trade Criteria
        trade_signal = most_recent_trade.get('signal')
        trade_duration = most_recent_trade.get('age') # User confirmed 'age' is the duration column

        if trade_signal and trade_duration is not None:
            logging.info(f"Evaluating most recent trade: Signal={trade_signal}, Duration={trade_duration} mins (Threshold: {DURATION_THRESHOLD_MINUTES} mins)")
            
            trade_generated = False
            # Buy Path
            if trade_signal == 'buy' and trade_duration <= DURATION_THRESHOLD_MINUTES:
                logging.info(f"BUY condition met: Duration ({trade_duration}) <= {DURATION_THRESHOLD_MINUTES}")
                execute_trade('buy', None, most_recent_trade.get('model'))
                trade_generated = True
                logging.info("OUTCOME: BUY TRADE GENERATED.")
            elif trade_signal == 'buy' and trade_duration > DURATION_THRESHOLD_MINUTES:
                logging.info(f"OUTCOME: BUY SKIPPED - Duration ({trade_duration}) > {DURATION_THRESHOLD_MINUTES}.")

            # Sell Path
            elif trade_signal == 'sell' and trade_duration <= DURATION_THRESHOLD_MINUTES:
                logging.info(f"SELL condition met: Duration ({trade_duration}) <= {DURATION_THRESHOLD_MINUTES}")
                execute_trade('sell', None, most_recent_trade.get('model'))
                trade_generated = True
                logging.info("OUTCOME: SELL TRADE GENERATED.")
            elif trade_signal == 'sell' and trade_duration > DURATION_THRESHOLD_MINUTES:
                logging.info(f"OUTCOME: SELL SKIPPED - Duration ({trade_duration}) > {DURATION_THRESHOLD_MINUTES}.")
            
            if not trade_generated:
                logging.info("OUTCOME: No trade generated in this cycle.")
        else:
            logging.warning(f"Most recent trade is missing 'signal' or 'age' field. Trade: {most_recent_trade}")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    setup_daily_log_file(LOG_FILE)
    main()