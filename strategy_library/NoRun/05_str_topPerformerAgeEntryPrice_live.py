import requests
import time
import logging
import json,os
from datetime import datetime
from datetime import timedelta
from typing import Final # Added for Final type hint

VERSION: Final[str] = "1.0.1"  # 2025-08-20: Updated for new price endpoint format.

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
CLOSED_TRADES_ENDPOINT = "http://127.0.0.1:8000/api/vwCombined_trades_closed"
LIVE_PRICES_ENDPOINT = "http://127.0.0.1:8000/api/vw_000_fx_quotes"
EXECUTE_TRADE_ENDPOINT = "http://127.0.0.1:8000/api/execute_trade/"
PRODUCT_TO_TRADE = "gbp"
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", f"{os.path.splitext(os.path.basename(__file__))[0]}.log")

# --- Strategy Parameters ---
AGE_THRESHOLD_MINUTES: Final[int] = 30
AVG_PRICE_WINDOW_HOURS: Final[int] = 2
POLL_INTERVAL_SEC: Final[int] = 30

# Dynamically derive the script's filename (without path) for use in trade reason
try:
    SCRIPT_NAME = os.path.splitext(os.path.basename(__file__))[0]  # e.g., "trade_executor"
except NameError:
    # Fallback when __file__ is not available (e.g., interactive sessions)
    SCRIPT_NAME = "unknown_script"


def setup_daily_log_file(log_file_path):
    """A simplified logging setup."""
    log_dir = os.path.dirname(log_file_path)
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        handlers=[
            logging.FileHandler(log_file_path),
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

def get_live_prices():
    """Fetches live bid and ask prices from the LIVE_PRICES_ENDPOINT."""
    live_prices_data = fetch_data(LIVE_PRICES_ENDPOINT)
    if not live_prices_data or 'data' not in live_prices_data:
        logging.warning("Live prices API response is missing the 'data' key or is empty.")
        return None

    # The API returns a list of price objects, find the one for PRODUCT_TO_TRADE
    price_list = live_prices_data['data']
    try:
        # Ensure all items are parsed if they are JSON strings (though unlikely with this new endpoint)
        if all(isinstance(item, str) for item in price_list):
            price_list = [json.loads(item) for item in price_list]

        for price_data in price_list:
            # Use 'code' instead of 'product' for the new endpoint
            if price_data.get('code') == PRODUCT_TO_TRADE:
                bid = float(price_data.get('bid'))
                ask = float(price_data.get('ask'))
                return {
                    'bid_price': bid,
                    'ask_price': ask,
                    'mid_price': (bid + ask) / 2  # Calculate mid_price
                }
        logging.warning(f"No live prices found for product: {PRODUCT_TO_TRADE}")
        return None
    except (json.JSONDecodeError, ValueError) as e:
        logging.error(f"Error decoding JSON or parsing price data from live prices: {e}")
        return None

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
    """Main execution loop for 05_str_topPerformerAgeEntryPrice_live.py."""
    logging.info(f"Starting 05_str_topPerformerAgeEntryPrice_live.py (Version: {VERSION}) at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}...")
    logging.info(f"Configuration: PRODUCT_TO_TRADE={PRODUCT_TO_TRADE}, AGE_THRESHOLD_MINUTES={AGE_THRESHOLD_MINUTES}, AVG_PRICE_WINDOW_HOURS={AVG_PRICE_WINDOW_HOURS}")
    while True:
        logging.info("--- New Cycle ---")
        
        # 1. Get Most Recent Closed Trade
        closed_trades = get_closed_trades()
        logging.info(f"Fetched {len(closed_trades)} closed trades.")
        if not closed_trades:
            logging.info("No closed trades found. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # Step 1: Get Most Recent Close
        # Assuming 'last_update' is the timestamp for recency
        # And it's a string that needs to be parsed to datetime object
        most_recent_trade = None
        if closed_trades:
            # Sort by 'last_update' to find the most recent one
            # Convert 'last_update' strings to datetime objects for proper sorting
            for trade in closed_trades:
                if 'last_update' in trade and isinstance(trade['last_update'], str):
                    try:
                        trade['last_update_dt'] = datetime.strptime(trade['last_update'], '%Y-%m-%d %H:%M:%S.%f')
                    except ValueError:
                        logging.warning(f"Could not parse last_update: {trade['last_update']}")
                        trade['last_update_dt'] = datetime.min # Assign a very old date
                else:
                    trade['last_update_dt'] = datetime.min # Assign a very old date

            most_recent_trade = max(closed_trades, key=lambda x: x.get('last_update_dt', datetime.min))
            logging.info(f"Most recent closed trade: {most_recent_trade.get('model')} {most_recent_trade.get('signal')} at {most_recent_trade.get('last_update')}")

        if not most_recent_trade:
            logging.info("No valid most recent trade found. Ending cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # 2. Check Age and Signal
        time_since_close = datetime.now() - most_recent_trade['last_update_dt']
        age_minutes = time_since_close.total_seconds() / 60

        logging.info(f"Most recent closed trade (ID: {most_recent_trade.get('trade_id')}) closed {age_minutes:.2f} minutes ago.")
        
        if age_minutes >= AGE_THRESHOLD_MINUTES:
            logging.info(f"Age of most recent close ({age_minutes:.2f} min) >= {AGE_THRESHOLD_MINUTES} min. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        recent_close_signal = most_recent_trade.get('signal')
        if not recent_close_signal:
            logging.warning("Most recent closed trade has no 'signal'. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        logging.info(f"Most recent closed trade signal: {recent_close_signal.upper()}")

        # 3. Get Live Prices
        live_prices = get_live_prices()
        if not live_prices:
            logging.warning("Could not fetch live prices. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue
        
        latest_bid_price = live_prices.get('bid_price')
        latest_ask_price = live_prices.get('ask_price')

        if latest_bid_price is None or latest_ask_price is None:
            logging.warning("Live prices missing bid_price or ask_price. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        logging.info(f"Live Prices: Bid={latest_bid_price}, Ask={latest_ask_price}")

        # Filter trades for AVG_PRICE_WINDOW_HOURS and alt_net_return > 0
        two_hours_ago = datetime.now() - timedelta(hours=AVG_PRICE_WINDOW_HOURS)
        
        relevant_trades = []
        for trade in closed_trades:
            try:
                trade_last_update_str = trade.get('last_update')
                if not trade_last_update_str: continue
                
                if '.' in trade_last_update_str:
                    trade_last_update_dt = datetime.strptime(trade_last_update_str, '%Y-%m-%d %H:%M:%S.%f')
                else:
                    trade_last_update_dt = datetime.strptime(trade_last_update_str, '%Y-%m-%d %H:%M:%S')

                if trade_last_update_dt >= two_hours_ago and trade.get('alt_net_return', 0) > 0:
                    relevant_trades.append(trade)
            except ValueError as e:
                logging.warning(f"Could not parse last_update for trade {trade.get('trade_id')}: {e}")
                continue

        logging.info(f"Found {len(relevant_trades)} relevant profitable trades in the last {AVG_PRICE_WINDOW_HOURS} hours.")
        if not relevant_trades:
            logging.info("No relevant profitable trades in the last 2 hours. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        # 4. Evaluate Buy/Sell Criteria
        trade_generated = False
        
        if recent_close_signal == 'buy':
            # Buy Criteria
            buy_trades_for_avg = [t for t in relevant_trades if t.get('signal') == 'buy']
            if buy_trades_for_avg:
                avg_entry_price_buy = sum(float(t.get('entry_price', 0)) for t in buy_trades_for_avg) / len(buy_trades_for_avg)
                logging.info(f"Buy: Avg profitable entry price (last {AVG_PRICE_WINDOW_HOURS}h): {avg_entry_price_buy:.5f}")
                logging.info(f"Buy: Condition: Is {latest_bid_price} > {avg_entry_price_buy:.5f}? -> {latest_bid_price > avg_entry_price_buy}")
                if latest_bid_price > avg_entry_price_buy:
                    execute_trade('buy', latest_bid_price, most_recent_trade.get('model')) # Using model from most recent trade
                    trade_generated = True
                    logging.info("OUTCOME: BUY TRADE GENERATED - Conditions met.")
                else:
                    logging.info("OUTCOME: BUY SKIPPED - Bid price not greater than avg entry price.")
            else:
                logging.info("No profitable buy trades in the last 2 hours for average calculation.")

        elif recent_close_signal == 'sell':
            # Sell Criteria
            sell_trades_for_avg = [t for t in relevant_trades if t.get('signal') == 'sell']
            if sell_trades_for_avg:
                avg_entry_price_sell = sum(float(t.get('entry_price', 0)) for t in sell_trades_for_avg) / len(sell_trades_for_avg)
                logging.info(f"Sell: Avg profitable entry price (last {AVG_PRICE_WINDOW_HOURS}h): {avg_entry_price_sell:.5f}")
                logging.info(f"Sell: Condition: Is {latest_ask_price} < {avg_entry_price_sell:.5f}? -> {latest_ask_price < avg_entry_price_sell}")
                if latest_ask_price < avg_entry_price_sell:
                    execute_trade('sell', latest_ask_price, most_recent_trade.get('model')) # Using model from most recent trade
                    trade_generated = True
                    logging.info("OUTCOME: SELL TRADE GENERATED - Conditions met.")
                else:
                    logging.info("OUTCOME: SELL SKIPPED - Ask price not less than avg entry price.")
            else:
                logging.info("No profitable sell trades in the last 2 hours for average calculation.")
        else:
            logging.info(f"Most recent trade signal '{most_recent_trade.get('signal')}' not 'buy' or 'sell'. Skipping cycle.")

        if not trade_generated:
            logging.info("OUTCOME: No trade generated in this cycle.")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    setup_daily_log_file(LOG_FILE)
    main()