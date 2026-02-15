import requests
import logging
from typing import Dict, Any, Optional

from ..tradepanel import constants # V64.2.5: Added for simulation mode

# It's good practice to define a logger for the module/function
# The caller can configure this logger or pass their own.
reusable_trade_logger = logging.getLogger(__name__)

def execute_trade_reusable(
    execute_trade_endpoint: str,
    script_name: str,
    signal_type: str,
    model_name: str,
    price: Optional[float] = None, # Keep for compatibility, but note its non-use in current payload
    logger: Optional[logging.Logger] = None # Allow caller to pass their logger
) -> bool:
    """
    Calls a FastAPI server to execute a trade stored procedure.

    Args:
        execute_trade_endpoint (str): The URL of the trade execution API endpoint.
        script_name (str): The name of the script initiating the trade (for trade_reason).
        signal_type (str): The type of trade to execute (e.g., 'buy', 'sell').
        model_name (str): The name of the model associated with the trade.
        price (Optional[float]): The price at which the trade is to be executed.
                                 (Note: Currently not used in the API payload).
        logger (Optional[logging.Logger]): A logger instance to use for messages.
                                           If None, uses the module's default logger.

    Returns:
        bool: True if the trade execution API call was successful (HTTP 2xx), False otherwise.
    """
    log = logger if logger else reusable_trade_logger
    
    try:
        payload = {
            "model": model_name,
            "signal": signal_type,
            "trade_reason": script_name
        }
        
        # V64.2.5: Use simulation endpoint and pass db parameter
        sim_endpoint = constants.EXTERNAL_TRADE_EXECUTION_ENDPOINT_SIM
        db_param = constants.SIM_DB_SUFFIX.split('=')[1] # Extracts 'tradedb_sim'

        # Log the payload being sent for debugging
        log.debug(f"Sending trade execution payload: {payload} to {sim_endpoint} with db={db_param}")

        response = requests.post(sim_endpoint, json=payload, params={"db": db_param})
        response.raise_for_status() # Raise an exception for bad status codes (4xx or 5xx)
        
        log.info(f"Successfully called SIM trade execution endpoint for model '{model_name}', signal '{signal_type}'.")
        log.info(f"Response: {response.json()}")
        return True
    except requests.exceptions.RequestException as e:
        log.error(f"Error calling SIM trade execution endpoint: {e}")
        if e.response is not None:
            log.error(f"API Response Content: {e.response.text}")
        return False
    except Exception as e:
        log.error(f"An unexpected error occurred during SIM trade execution: {e}", exc_info=True)
        return False
