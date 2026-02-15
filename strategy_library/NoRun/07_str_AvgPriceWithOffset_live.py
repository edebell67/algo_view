import time
import logging
import os
import requests
import json
from datetime import datetime, timedelta
from typing import Final # Added for Final type hint

VERSION: Final[str] = "1.0.0"  # 2025-08-19: Initial versioning for strategy files.

# --- Configuration Constants ---
POLL_INTERVAL_SEC = 5  # How often to check for new trades/prices
PRODUCT_TO_TRADE = "GBP"  # The product this strategy will trade
PRICE_OFFSET = 0.0001  # The offset from the average entry price
AVG_PRICE_WINDOW_HOURS = 2 # Window in hours to consider trades for average price calculation
API_ENDPOINT_OPEN_TRADES = "http://127.0.0.1:8000/api/vwCombined_trades_open"
API_ENDPOINT_PRICES = "http://127.0.0.1:8000/api/vw_000_fx_quotes"  # Updated to the correct prices endpoint
EXECUTE_TRADE_ENDPOINT = "http://127.0.0.1:8000/api/execute_trade/"
# --- End Configuration Constants ---

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", f"{os.path.splitext(os.path.basename(__file__))[0]}.log")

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

def get_open_trades():
    """Fetches open trades from the API endpoint."""
    open_trades_data = fetch_data(API_ENDPOINT_OPEN_TRADES)
    if not open_trades_data or 'data' not in open_trades_data:
        logging.warning("Open trades API response is missing the 'data' key or is empty.")
        return []

    trade_list = open_trades_data['data']

    try:
        if all(isinstance(item, str) for item in trade_list):
            logging.info("Detected list of JSON strings in open trades, parsing each item...")
            trade_list = [json.loads(item) for item in trade_list]

        return trade_list
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logging.error(f"Error processing open trades data: {e}")
        return []

def get_live_prices():
    """Fetches live prices from the API endpoint."""
    prices_data = fetch_data(API_ENDPOINT_PRICES)
    if not prices_data or 'data' not in prices_data:
        logging.warning("Prices API response is missing the 'data' key or is empty.")
        return {}

    prices_list = prices_data['data']

    try:
        if all(isinstance(item, str) for item in prices_list):
            logging.info("Detected list of JSON strings in prices, parsing each item...")
            prices_list = [json.loads(item) for item in prices_list]

        # Find prices for our product
        for price_data in prices_list:
            # Updated to match the actual data structure from the endpoint
            if price_data.get('code', '').upper() == PRODUCT_TO_TRADE and price_data.get('type') == 'F':
                return {
                    'bid_price': float(price_data.get('bid', 0)),
                    'ask_price': float(price_data.get('ask', 0))
                }
        
        logging.warning(f"No price data found for product: {PRODUCT_TO_TRADE}")
        return {}
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logging.error(f"Error processing prices data: {e}")
        return {}

def execute_trade(signal_type, price, strategy_name):
    """Calls the FastAPI server to execute the trade stored procedure."""
    try:
        payload = {
            "signal": signal_type,
            "price": price,
            "strategy": strategy_name
        }
        response = requests.post(EXECUTE_TRADE_ENDPOINT, json=payload)
        response.raise_for_status()  # Raise exception for HTTP error codes
        logging.info(f"Successfully called trade execution endpoint for signal '{signal_type}' at price {price}.")
        logging.info(f"Response: {response.json()}")
        return True
    except requests.exceptions.RequestException as e:
        logging.error(f"Error calling trade execution endpoint: {e}")
        return False

def main():
    """Main execution loop for 07_str_AvgPriceWithOffset_live.py."""
    logging.info(f"Starting 07_str_AvgPriceWithOffset_live.py (Version: {VERSION}) at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}...")
    logging.info(f"Configuration: PRODUCT_TO_TRADE={PRODUCT_TO_TRADE}, PRICE_OFFSET={PRICE_OFFSET}, AVG_PRICE_WINDOW_HOURS={AVG_PRICE_WINDOW_HOURS}")
    while True:
        logging.info("--- New Cycle ---")
        
        # Step 1: Get Open Trades & Prices
        open_trades = get_open_trades()
        logging.info(f"Fetched {len(open_trades)} open trades.")
        live_prices = get_live_prices()

        if not open_trades or not live_prices:
            logging.info("No open trades or live prices found. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue
        
        latest_bid_price = live_prices.get('bid_price')
        latest_ask_price = live_prices.get('ask_price')

        if latest_bid_price is None or latest_ask_price is None:
            logging.warning("Live prices missing bid/ask. Skipping cycle.")
            time.sleep(POLL_INTERVAL_SEC)
            continue

        logging.info(f"Live Prices: Bid={latest_bid_price}, Ask={latest_ask_price}")

        # Filter trades for AVG_PRICE_WINDOW_HOURS and alt_net_return > 0
        two_hours_ago = datetime.now() - timedelta(hours=AVG_PRICE_WINDOW_HOURS)
        
        # Buy Path Evaluation
        buy_trades_for_avg = []
        for t in open_trades:
            if (t.get('signal') == 'buy' and 
                t.get('product', '').upper() == PRODUCT_TO_TRADE and
                t.get('alt_net_return', 0) > 0 and
                t.get('created')):
                try:
                    entry_time_dt = datetime.fromisoformat(t.get('created').replace('Z', '+00:00'))
                    if entry_time_dt >= two_hours_ago:
                        buy_trades_for_avg.append(t)
                except (ValueError, TypeError):
                    logging.warning(f"Could not parse created time for trade: {t}")
                    continue

        if buy_trades_for_avg:
            avg_entry_price_buy = sum(float(t.get('entry_price', 0)) for t in buy_trades_for_avg) / len(buy_trades_for_avg)
            buy_target_price = avg_entry_price_buy - PRICE_OFFSET
            logging.info(f"Buy: Avg profitable entry price (last {AVG_PRICE_WINDOW_HOURS}h): {avg_entry_price_buy:.5f}")
            logging.info(f"Buy: Target price (avg - offset): {buy_target_price:.5f}")
            logging.info(f"Buy: Condition: Is {latest_ask_price} > {buy_target_price:.5f}? -> {latest_ask_price > buy_target_price}")

            if latest_ask_price > buy_target_price:
                execute_trade('buy', latest_ask_price, '07_strategy')
                logging.info("OUTCOME: BUY TRADE GENERATED.")
            else:
                logging.info(f"OUTCOME: BUY SKIPPED - Ask price ({latest_ask_price}) not greater than target price ({buy_target_price:.5f}).")
        else:
            logging.info("No recent profitable buy trades found for average calculation.")

        # Sell Path Evaluation
        sell_trades_for_avg = []
        for t in open_trades:
            if (t.get('signal') == 'sell' and 
                t.get('product', '').upper() == PRODUCT_TO_TRADE and
                t.get('alt_net_return', 0) > 0 and
                t.get('created')):
                try:
                    entry_time_dt = datetime.fromisoformat(t.get('created').replace('Z', '+00:00'))
                    if entry_time_dt >= two_hours_ago:
                        sell_trades_for_avg.append(t)
                except (ValueError, TypeError):
                    logging.warning(f"Could not parse created time for trade: {t}")
                    continue

        if sell_trades_for_avg:
            avg_entry_price_sell = sum(float(t.get('entry_price', 0)) for t in sell_trades_for_avg) / len(sell_trades_for_avg)
            sell_target_price = avg_entry_price_sell + PRICE_OFFSET
            logging.info(f"Sell: Avg profitable entry price (last {AVG_PRICE_WINDOW_HOURS}h): {avg_entry_price_sell:.5f}")
            logging.info(f"Sell: Target price (avg + offset): {sell_target_price:.5f}")
            logging.info(f"Sell: Condition: Is {latest_bid_price} < {sell_target_price:.5f}? -> {latest_bid_price < sell_target_price}")

            if latest_bid_price < sell_target_price:
                execute_trade('sell', latest_bid_price, '07_strategy')
                logging.info("OUTCOME: SELL TRADE GENERATED.")
            else:
                logging.info(f"OUTCOME: SELL SKIPPED - Bid price ({latest_bid_price}) not less than target price ({sell_target_price:.5f}).")
        else:
            logging.info("No recent profitable sell trades found for average calculation.")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    setup_daily_log_file(LOG_FILE)
    main()