import requests
import json
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Constants
API_ENDPOINT_OPEN_TRADES = "http://127.0.0.1:8000/api/vwCombined_trades_open"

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

if __name__ == "__main__":
    print("Getting sample open trades data:")
    open_trades = get_open_trades()
    if open_trades:
        # Print the first trade to see its structure
        print("Sample trade data:")
        print(json.dumps(open_trades[0], indent=2))