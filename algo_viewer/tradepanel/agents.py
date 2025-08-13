# FILE: tradepanel/agents.py
import json
import logging
import os
from typing import Dict, Any, Optional, List, TYPE_CHECKING

# This block is only processed by type checkers, not at runtime.
if TYPE_CHECKING:
    from .trade_engine import TradeManager

from .strategies.base import UIProxyInterface

logger = logging.getLogger(__name__)

class BaseAgent:
    """Abstract base class for an agent that manages UI configuration."""
    def __init__(self, config: Dict[str, Any]):
        self.name = config.get("name", "Unknown Agent")
        self.config = config
        logger.info(f"Initialized agent: {self.name}")

    def evaluate(self, manager: 'TradeManager', ui_proxy: Optional[UIProxyInterface]) -> None:
        """
        The core logic loop for the agent. This method is called on every refresh.
        It should evaluate its conditions and call the ui_proxy to set configs.
        """
        raise NotImplementedError

class Agent0001(BaseAgent):
    """
    Implements the balancing and pausing logic based on open trade counts.
    """
    def evaluate(self, manager: 'TradeManager', ui_proxy: Optional[UIProxyInterface]) -> None:
        if not ui_proxy:
            return  # Cannot function without a UI proxy to control

        current_config = manager.current_run_config
        try:
            tolerance_str = current_config.get('s07_pos_trade_threshold_var', '28')
            tolerance = int(tolerance_str)
        except (ValueError, TypeError):
            tolerance = 28  # Hardcoded default for safety
        
        buy_trades = manager.block0_buy_open_total_trades
        sell_trades = manager.block0_sell_open_total_trades
        
        logger.debug(f"Agent-0001 evaluating: Buys={buy_trades}, Sells={sell_trades}, Tolerance={tolerance}")

        # --- THIS IS THE CORRECTED LOGIC BLOCK ---
        if abs(buy_trades - sell_trades) <= tolerance:
            logger.debug("Agent-0001 condition: Equilibrium. Setting pause mode.")
            target_config = self.config.get("states", {}).get("equilibrium")
            if target_config:
                # This correctly sets the system to pause.
                ui_proxy.set_config_value("pause_mode_var", target_config.get("pause_mode"))

        elif buy_trades > sell_trades:
            logger.debug("Agent-0001 condition: Long Imbalance. Setting strategy and lifting pause.")
            target_config = self.config.get("states", {}).get("long_imbalance")
            if target_config:
                ui_proxy.set_config_value("selected_strategy_var", target_config.get("strategy"))
                ui_proxy.set_config_value("trade_restriction_var", target_config.get("trade_restriction"))
                # Explicitly set pause_mode back to "no_pause" as defined in the agent's config.
                ui_proxy.set_config_value("pause_mode_var", target_config.get("pause_mode"))

        elif sell_trades > buy_trades:
            logger.debug("Agent-0001 condition: Short Imbalance. Setting strategy and lifting pause.")
            target_config = self.config.get("states", {}).get("short_imbalance")
            if target_config:
                ui_proxy.set_config_value("selected_strategy_var", target_config.get("strategy"))
                ui_proxy.set_config_value("trade_restriction_var", target_config.get("trade_restriction"))
                # Explicitly set pause_mode back to "no_pause" as defined in the agent's config.
                ui_proxy.set_config_value("pause_mode_var", target_config.get("pause_mode"))
        # --- END OF CORRECTED LOGIC BLOCK ---


class AgentManager:
    """Manages the loading and evaluation of agents."""
    def __init__(self, ui_proxy: Optional[UIProxyInterface]):
        self.ui_proxy = ui_proxy
        self.agents: Dict[str, BaseAgent] = {}
        self.active_agent_name: Optional[str] = None
        self._load_agents()

    def _load_agents(self):
        """Loads agent configurations from the 'configs' subdirectory."""
        configs_dir = os.path.join(os.path.dirname(__file__), 'configs')
        
        if not os.path.isdir(configs_dir):
            logger.warning(f"Agent configs directory not found at: {configs_dir}")
            return

        for filename in os.listdir(configs_dir):
            if filename.endswith('.json'):
                filepath = os.path.join(configs_dir, filename)
                try:
                    with open(filepath, 'r') as f:
                        agent_config = json.load(f)
                    
                    agent_name = agent_config.get("name")
                    if not agent_name:
                        logger.warning(f"Skipping config file {filename}: missing 'name' field.")
                        continue
                    
                    if agent_name == "Agent-0001":
                        self.agents[agent_name] = Agent0001(agent_config)
                    else:
                        logger.warning(f"Unknown agent type for name '{agent_name}' in {filename}")

                except Exception as e:
                    logger.error(f"Failed to load agent configuration from {filename}: {e}")

    def get_available_agents(self) -> List[str]:
        return ["None"] + sorted(list(self.agents.keys()))

    def set_active_agent(self, agent_name: str):
        # This prevents spamming the log with the same message every refresh cycle.
        if agent_name in self.agents:
            if self.active_agent_name != agent_name:
                logger.info(f"Active agent set to: {agent_name}")
            self.active_agent_name = agent_name
        else:
            if self.active_agent_name is not None:
                logger.info("Agent disabled.")
            self.active_agent_name = None

    def evaluate_active_agent(self, manager: 'TradeManager') -> None:
        if self.active_agent_name and self.active_agent_name in self.agents:
            agent = self.agents[self.active_agent_name]
            try:
                agent.evaluate(manager, self.ui_proxy)
            except Exception as e:
                logger.error(f"Error evaluating agent '{agent.name}': {e}", exc_info=True)