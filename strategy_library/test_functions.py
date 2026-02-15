import requests
import json
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Constants
API_ENDPOINT_OPEN_TRADES = "http://127.0.0.1:8000/api/vwCombined_trades_open"
API_ENDPOINT_PRICES = "http://127.0.0.1:8000/api/vw_000_fx_quotes"
PRODUCT_TO_TRADE = "GBP"

def fetch_data(url):
    """Fetches and recursively decodes JSON data from a given API endpoint."""
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()

        # Recursively parse the data if it's a string (handles multiple layers of encoding)
        while isinstance(data, str):
            logger.info("Detected nested JSON string, parsing again...")
            data = json.loads(data)

        return data

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching data from {url}: {e}")
        return None
    except json.JSONDecodeError as e:
        logger.error(f"Error decoding JSON from {url}: {e}")
        return None

def get_open_trades():
    """Fetches open trades from the API endpoint."""
    open_trades_data = fetch_data(API_ENDPOINT_OPEN_TRADES)
    if not open_trades_data or 'data' not in open_trades_data:
        logger.warning("Open trades API response is missing the 'data' key or is empty.")
        return []

    trade_list = open_trades_data['data']

    try:
        if all(isinstance(item, str) for item in trade_list):
            logger.info("Detected list of JSON strings in open trades, parsing each item...")
            trade_list = [json.loads(item) for item in trade_list]

        return trade_list
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logger.error(f"Error processing open trades data: {e}")
        return []

def get_live_prices():
    """Fetches live prices from the API endpoint."""
    prices_data = fetch_data(API_ENDPOINT_PRICES)
    if not prices_data or 'data' not in prices_data:
        logger.warning("Prices API response is missing the 'data' key or is empty.")
        return {}

    prices_list = prices_data['data']

    try:
        if all(isinstance(item, str) for item in prices_list):
            logger.info("Detected list of JSON strings in prices, parsing each item...")
            prices_list = [json.loads(item) for item in prices_list]

        # Find prices for our product
        for price_data in prices_list:
            # Updated to match the actual data structure from the endpoint
            if price_data.get('code', '').upper() == PRODUCT_TO_TRADE and price_data.get('type') == 'F':
                return {
                    'bid_price': float(price_data.get('bid', 0)),
                    'ask_price': float(price_data.get('ask', 0))
                }
        
        logger.warning(f"No price data found for product: {PRODUCT_TO_TRADE}")
        return {}
    except (TypeError, KeyError, json.JSONDecodeError) as e:
        logger.error(f"Error processing prices data: {e}")
        return {}

if __name__ == "__main__":
    print("Testing get_open_trades function:")
    open_trades = get_open_trades()
    print(f"Found {len(open_trades)} open trades")
    
    print("\nTesting get_live_prices function:")
    prices = get_live_prices()
    print(f"Prices: {prices}")