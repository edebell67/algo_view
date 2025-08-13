# FILE: tradepanel/strategies/base.py

import json
import logging
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, List, Callable, Literal, Type

from tradepanel.models import TradeData
# --- THIS IS THE CORRECTED IMPORT STATEMENT ---
from tradepanel.constants import (
    DEFAULT_STOP_LOSS, DEFAULT_PROFIT_TARGET, DEFAULT_S05_CLOSED_TRADE_THRESHOLD,
    DEFAULT_S06_MIN_DIFF, DEFAULT_PROTECTION_PERCENTAGE, DEFAULT_AVG_TRADEABLE_RANGE
)
# --- END CORRECTION ---

logger = logging.getLogger(__name__)

StrategyRegistry: Dict[str, Type['BaseStrategy']] = {}
_STRATEGY_DEFINITIONS: Dict[str, str] = {}
StrategyRestriction = Literal["BUY_ONLY", "SELL_ONLY"]


class UIProxyInterface(ABC):
    @abstractmethod
    def request_user_confirmation(self, title: str, message: str) -> bool:
        pass


class TradeManagerInterface(ABC):
    active_gbp_trades_list: List[TradeData]
    block0_buy_open_positive_trades: int
    block0_sell_open_positive_trades: int
    block0_buy_open_total_trades: int
    block0_sell_open_total_trades: int
    block0_buy_closed_total_trades: int
    block0_sell_closed_total_trades: int
    block0_buy_closed_positive_trades: int
    block0_sell_closed_positive_trades: int

    @abstractmethod
    def execute_automated_buy_trade(self, config: Dict[str, Any], triggered_by: str, entry_log_details: Optional[Dict[str, Any]] = None, _is_recursive_reverse_call: bool = False) -> bool:
        pass

    @abstractmethod
    def execute_automated_sell_trade(self, config: Dict[str, Any], triggered_by: str, entry_log_details: Optional[Dict[str, Any]] = None, _is_recursive_reverse_call: bool = False) -> bool:
        pass

    @abstractmethod
    def execute_close_trade(self, trade_to_close: TradeData, config: Dict[str, Any], close_log_details: Optional[Dict[str, Any]] = None) -> bool:
        pass
    
    @abstractmethod
    def get_current_forex_prices(self, product: str) -> Optional[Dict[str, Any]]:
        pass

    @abstractmethod
    def add_to_prompted_ids_this_cycle(self, prompt_key: str) -> None:
        pass
    
    @abstractmethod
    def was_prompted_this_cycle(self, prompt_key: str) -> bool:
        pass
    
    @abstractmethod
    def get_active_trades_for_product(self, product_name: str) -> List[Dict[str, Any]]:
        pass


class BaseStrategy(ABC):
    name: str = "BaseStrategy"
    logger: logging.Logger
    config: Dict[str, Any]
    trade_manager: 'TradeManagerInterface'
    ui_proxy: 'UIProxyInterface'    
    trade_restriction: Optional[StrategyRestriction] = None

    def __init__(self, trade_manager: TradeManagerInterface, ui_proxy: UIProxyInterface, config: Dict[str, Any]):
        self.trade_manager = trade_manager
        self.ui_proxy = ui_proxy
        self.config = config
        self.logger = logging.getLogger(f"tradepanel.strategies.{self.__class__.__name__}")
        if self.trade_restriction:
            self.logger.info(f"Strategy '{self.name}' initialized with trade restriction: {self.trade_restriction}")

    @abstractmethod
    def evaluate(self) -> bool:
        pass

    @staticmethod
    def register_strategy(arg=None):
        def decorator(cls):
            strategy_name = arg if isinstance(arg, str) else getattr(cls, 'name', cls.__name__)
            
            if not issubclass(cls, BaseStrategy):
                raise TypeError("Only BaseStrategy subclasses can be registered.")
            
            if strategy_name in StrategyRegistry:
                logger.warning(f"Strategy {strategy_name} already registered. Overwriting.")

            StrategyRegistry[strategy_name] = cls
            
            try:
                definition_json = cls.get_definition_json()
                if definition_json:
                    _STRATEGY_DEFINITIONS[strategy_name] = definition_json
            except Exception as e:
                _STRATEGY_DEFINITIONS[strategy_name] = f"Error loading definition for {strategy_name}: {e}"

            logger.info(f"Registered strategy: {strategy_name}")
            return cls

        if callable(arg):
            return decorator(arg)
        else:
            return decorator

    @classmethod
    @abstractmethod
    def get_definition_json(cls) -> Optional[str]:
        pass

    def _get_common_entry_log_vars(self) -> Dict[str, Any]:
        return {
            'reverse_active': self.config.get('reverse_trade_active', False),
            'flip_csv_active': self.config.get('flip_trade_csv_active', False),
            'trade_at_avg_active': self.config.get('trade_at_avg_price_active', False),
            'avg_tradeable_range': self.config.get('avg_tradeable_range', DEFAULT_AVG_TRADEABLE_RANGE),
        }

# I'm omitting the large constant dictionaries for brevity, they should remain in your file.
PREREQ_SELL_DESC = ["Prod sel.", "Qty>0", "Valid comm.", "Not exceed max_total_qty", "Bid avail.", "Trade restriction allows SELL", "Avg Price check allows SELL"]
PREREQ_BUY_DESC = ["Prod sel.", "Qty>0", "Valid comm.", "Not exceed max_total_qty", "Ask avail.", "Trade restriction allows BUY", "Avg Price check allows BUY"]
BASE_STRATEGY_DICT_SHELL = { "automated_trade_execution_criteria": { "note_on_auto_responder": "The following criteria apply when 'auto_responder_var' is True. If False, actions typically become user prompts (unless 'silent_prompts_var' is True).", "actions_due_to_stop_loss_trigger": { "initial_stop_loss_check_conditions": ["stop_loss_var is not 'None' and is valid negative number ('stop_loss_value')"], "scenario_for_any_active_trade_hitting_stop_loss": { "triggering_condition_for_action": "Trade's actual (non-flipped) net P/L <= stop_loss_value", "outcome": {"action_type": "EXECUTE_CLOSE_TRADE", "note_on_flip_trades": "'Flip Trades' does NOT alter this."} } }, "actions_due_to_profit_target_trigger": { "note": ("This is specific to Strategies (e.g. S05, S06, S07) that use Profit Target and checked alongside stop-loss. " "If 'Use Trailing Stop' is enabled, hitting the Profit Target activates a trailing stop instead of an immediate close; " "the Profit Target value is then used as the trailing distance from the peak profit achieved after activation."), "initial_profit_target_check_conditions": ["profit_target_var is valid positive number ('profit_target_value')"], "scenario_for_any_active_trade_hitting_profit_target": { "triggering_condition_for_action": "Trade's actual (non-flipped) net P/L >= profit_target_value", "outcome_if_trailing_stop_off": {"action_type": "EXECUTE_CLOSE_TRADE", "note_on_flip_trades": "'Flip Trades' does NOT alter this."}, "outcome_if_trailing_stop_on": {"action_type": "ACTIVATE_TRAILING_STOP", "details": "Trade converts to trailing stop mode. The Profit Target UI value acts as the trailing activation threshold. The 'Protect %' UI value acts as the percentage of profit to protect from the peak."} } }, "actions_due_to_trade_at_avg_price_indicator": { "note": "When 'Trade at Avg Price' is active, new trade execution is blocked if current market price is outside 'Avg Tradeable Range' of Block 0's Average Positive Entry Price for that trade type.", "blocking_conditions": [ "trade_at_avg_price_var is True", "Block 0 Average Positive Entry Price (for desired trade type) is available and positive (block0_avg_buy_positive_entry_price or block0_avg_sell_positive_entry_price)", "Current Market Price (ask for buy, bid for sell) is available", "abs(Current Market Price - Block 0 Average) > avg_tradeable_range" ], "outcome_if_blocked": "TRADE_BLOCKED", "outcome_if_allowed": "TRADE_PROCEEDS" } } }