
import requests
import time
import logging
import json,os
from typing import Final # Added for Final type hint

VERSION: Final[str] = "1.0.0"  # 2025-08-12: Initial versioning for strategy files.

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
API_ENDPOINT = "http://127.0.0.1:8000/api/vw_106_ModelPerformance_alt"
OPEN_TRADES_ENDPOINT = "http://127.0.0.1:8000/api/vwCombined_trades_open"
EXECUTE_TRADE_ENDPOINT = "http://127.0.0.1:8000/api/execute_trade/"
PRODUCT_TO_TRADE = "gbp"
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", "01_str_topPerformerAtAvgPrice.log")

SIM_DB_SUFFIX: Final[str] = "?db=tradedb_sim" # The suffix to be used by the client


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

def get_best_signal_and_price(data):
    """Filters data for the specified product and finds the signal with the highest total_return."""
    if not data or 'data' not in data:
        logging.warning("API response is missing the 'data' key.")
        return None, None

    signal_list = data['data']

    try:
        # If the API returns a list of JSON strings, parse each one.
        if all(isinstance(item, str) for item in signal_list):
            logging.info("Detected list of JSON strings, parsing each item...")
            signal_list = [json.loads(item) for item in signal_list]

        gbp_signals = [s for s in signal_list if s.get("product") == PRODUCT_TO_TRADE]
        if not gbp_signals:
            logging.info(f"No signals found for product: {PRODUCT_TO_TRADE}")
            return None, None

        best_signal = max(gbp_signals, key=lambda x: x.get("total_return", 0))
        fx_midprice = best_signal.get("fx_midprice")
        return best_signal, fx_midprice
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logging.error(f"Error processing signal data: {e}")
        return None, None

def has_open_trade(model_name, signal):
    """Checks if there is an open, tradeable trade for a given model and signal."""
    # Construct the URL with query parameters for model, signal, and tradeable status
    filtered_open_trades_url = f"{OPEN_TRADES_ENDPOINT}?model={model_name}&signal={signal}&tradeable!=0&trade_reason={SCRIPT_NAME}"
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
        best_signal_data, current_price = get_best_signal_and_price(model_data)

        if not best_signal_data or current_price is None:
            logging.info("No valid signal or price found. Ending cycle.")
            time.sleep(10)
            continue

        model_name = best_signal_data.get("model")
        signal = best_signal_data.get("signal")
        avg_profitable_price = best_signal_data.get("avg_profitable_entry_price")

        if not all([model_name, signal, avg_profitable_price]):
            logging.warning("Signal data is incomplete. Skipping. Data: %s", best_signal_data)
            time.sleep(10)
            continue

        # --- Detailed Evaluation Log ---
        logging.info("--- Evaluating Potential Trade ---")
        logging.info(f"  1. Model: '{model_name}' | Signal: '{signal.upper()}'")

        # Check for existing trades
        open_trade_exists = has_open_trade(model_name, signal)
        logging.info(f"  2. Check for existing open trade: {open_trade_exists}")

        if open_trade_exists:
            logging.info("  OUTCOME: SKIPPED - An active trade for this model and signal already exists.\n")
            time.sleep(10)
            continue

        # Evaluate trade logic
        try:
            current_price_float = float(current_price)
            avg_profitable_price_float = float(avg_profitable_price)
            trade_generated = False

            logging.info("  3. Evaluating price condition...")
            if signal == 'sell':
                condition_met = current_price_float < avg_profitable_price_float
                logging.info("     - Condition: Is %s < %s? -> %s", current_price_float, avg_profitable_price_float, condition_met)
                if condition_met:
                    execute_trade('sell', current_price_float, model_name)
                    trade_generated = True

            elif signal == 'buy':
                condition_met = current_price_float > avg_profitable_price_float
                logging.info("     - Condition: Is %s > %s? -> %s", current_price_float, avg_profitable_price_float, condition_met)
                if condition_met:
                    execute_trade('buy', current_price_float, model_name)
                    trade_generated = True

            # Final outcome log
            if trade_generated:
                logging.info("  OUTCOME: TRADE GENERATED - Conditions were met.\n")
            else:
                logging.info("  OUTCOME: SKIPPED - Price conditions were not met.\n")

        except (ValueError, TypeError) as e:
            logging.error(f"  OUTCOME: FAILED - Could not evaluate due to data error: {e}\n")

        time.sleep(10)

if __name__ == "__main__":
    main()
