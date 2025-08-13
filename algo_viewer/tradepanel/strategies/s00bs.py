
import logging
from typing import Dict, Any, List, Optional

from tradepanel.utils import parse_numeric_input

from .base import BaseStrategy, TradeManagerInterface, UIProxyInterface
# 2025-07-23: Added for transcript feature
from ..floating_log import tradeflow

logger = logging.getLogger(__name__)

@BaseStrategy.register_strategy("Strategy 00BS")
class Strategy00BS(BaseStrategy):
    """
    A state‑management strategy that ensures there is always one open BUY
    and one open SELL trade for the selected product. It replaces any closed
    trade with a new one of the same type.

    *2025‑07‑09 update*  
    • Added side‑aware add‑trade logic so **“All Trades”** truly means
      *no restriction* – the strategy now duplicates the side of the
      position that triggered the P&L rule.  
    • Back‑compatible: older call‑sites that pass only *trigger* still work.
    """

    # ───────────────────────────────────── Definition JSON ──
    @classmethod
    def get_definition_json(cls) -> Optional[str]:
        return """{
  "strategy_name": "Strategy 00BS",
  "description": "A portfolio‑balancing strategy that ensures there is always exactly one open BUY and one open SELL trade for the selected product. If any trade is closed, the strategy immediately opens a new one of the same type to replace it.",
  "parameters": [
    {
      "name": "N/A",
      "description": "This strategy does not use any strategy‑specific numerical parameters from the UI. It only uses the standard product, quantity, and commission settings."
    }
  ],
  "logic_flow": {
    "1._check_buy": "Is there at least one active BUY trade for the current product?",
    "2._if_no_buy": "Execute a new BUY trade.",
    "3._check_sell": "Is there at least one active SELL trade for the current product?",
    "4._if_no_sell": "Execute a new SELL trade.",
    "5._if_both_exist": "Do nothing this cycle."
  }
}"""

    # ─────────────────────────────────────── Evaluate ───────
    def evaluate(self) -> bool:
        product_name = self.config.get('selected_product', '').lower()
        if not product_name:
            self.logger.warning("No product selected in config. Cannot evaluate.")
            return False

        active_trades: List[Dict[str, Any]] = self.trade_manager.get_active_trades_for_product(product_name)
        trade_restriction = self.config.get('trade_restriction_var', 'All Trades')

        # –– Maintain one BUY & one SELL (respecting manual restrictions)
        has_open_buy = any(trade['type'] == 'buy' for trade in active_trades)
        has_open_sell = any(trade['type'] == 'sell' for trade in active_trades)

        if not has_open_buy and trade_restriction != 'Sell Only':
            self.logger.info(f"No open BUY trade found for {product_name.upper()}. Executing replacement BUY.")
            # 2025-07-23: Added for transcript feature
            tradeflow.info("s00bs_replace_buy", {"product": product_name.upper()})
            entry_log_details = {
                'strategy': self.name,
                'event': 'replace_missing_buy_position',
                'variables': self._get_common_entry_log_vars()
            }
            self.trade_manager.execute_automated_buy_trade(
                config=self.config, triggered_by=self.name, entry_log_details=entry_log_details
            )
            return True

        if not has_open_sell and trade_restriction != 'Buy Only':
            self.logger.info(f"No open SELL trade found for {product_name.upper()}. Executing replacement SELL.")
            # 2025-07-23: Added for transcript feature
            tradeflow.info("s00bs_replace_sell", {"product": product_name.upper()})
            entry_log_details = {
                'strategy': self.name,
                'event': 'replace_missing_sell_position',
                'variables': self._get_common_entry_log_vars()
            }
            self.trade_manager.execute_automated_sell_trade(
                config=self.config, triggered_by=self.name, entry_log_details=entry_log_details
            )
            return True

        # –– Additional‑trade scan if any directional bias is active
        if self.config.get('directional_bias_mode', 'No Directional Bias') != 'No Directional Bias':
            condition = self.config.get('additional_trade_condition', 'None')
            if condition != 'None':
                if self._evaluate_additional_trade_conditions(active_trades, condition):
                    return True

        self.logger.debug("Both BUY & SELL positions are in place. No action needed.")
        return False

    # ─────────────────────────── Add‑Trade Conditions ───────
    def _evaluate_additional_trade_conditions(
            self,
            active_trades: List[Dict[str, Any]],
            condition: str) -> bool:
        """Return True once an additional order is placed."""

        # ----- 1. Open 'C' Trade Net Return > 0 ----------------
        if condition == "Open 'C' Trade Net Return > 0":
            for trade in active_trades:
                if 'C' in trade.get('trade_signal', ''):
                    # 2025-07-28: Added check for valid prices before calculating PnL
                    prices = self.trade_manager.get_current_forex_prices(trade['product'])
                    if prices is None:
                        self.logger.warning(f"S00BS: No forex prices for {trade['product']}. Skipping PnL calculation for trade {trade.get('id')}.")
                        continue

                    pnl, _ = self.trade_manager._calculate_trade_pnl(
                        trade,
                        prices
                    )
                    if pnl is not None and pnl > 0:
                        side = 'BUY' if trade['type'] == 'buy' else 'SELL'
                        return self._execute_additional_trade(
                            trigger="c_trade_net_return_gt_0",
                            side=side
                        )

        # ----- 2. Total 'BNC'/'SNC' Net Return > 0 -------------
        elif condition == "Total 'BNC'/'SNC' Net Return > 0":
            buy_c_pnl = 0.0
            sell_c_pnl = 0.0
            for t in active_trades:
                if 'C' in t.get('trade_signal', ''):
                    # 2025-07-28: Added check for valid prices before calculating PnL
                    prices = self.trade_manager.get_current_forex_prices(t['product'])
                    if prices is None:
                        self.logger.warning(f"S00BS: No forex prices for {t['product']}. Skipping PnL calculation for trade {t.get('id')}.")
                        continue

                    pnl, _ = self.trade_manager._calculate_trade_pnl(
                        t,
                        prices
                    )
                    if t['type'] == 'buy':
                        buy_c_pnl += pnl or 0.0
                    else:
                        sell_c_pnl += pnl or 0.0

            action = False
            if buy_c_pnl > 0:
                action |= self._execute_additional_trade(
                    trigger="buy_c_net_return_positive",
                    side='BUY'
                )
            if sell_c_pnl > 0:
                action |= self._execute_additional_trade(
                    trigger="sell_c_net_return_positive",
                    side='SELL'
                )
            return action

        # ----- 3. Open Trade Net Return > X --------------------
        elif condition == "Open Trade Net Return > X":
            try:
                threshold = float(self.config.get('add_trade_threshold', '25'))
            except (ValueError, TypeError):
                threshold = 25.0

            for trade in active_trades:
                # 2025-07-28: Added check for valid prices before calculating PnL
                prices = self.trade_manager.get_current_forex_prices(trade['product'])
                if prices is None:
                    self.logger.warning(f"S00BS: No forex prices for {trade['product']}. Skipping PnL calculation for trade {trade.get('id')}.")
                    continue

                pnl, _ = self.trade_manager._calculate_trade_pnl(
                    trade,
                    prices
                )
                if pnl is not None and pnl > threshold:
                    side = 'BUY' if trade['type'] == 'buy' else 'SELL'
                    self.logger.info(
                        f"S00BS: Trade {trade.get('id')} PnL {pnl:.2f} "
                        f"> {threshold:.2f}. Triggering extra {side} leg."
                    )
                    if self._execute_additional_trade(
                            trigger=f"open_trade_pnl_gt_{threshold}",
                            side=side):
                        return True
        return False

    # ─────────────────────────── Execute Add‑Trade ───────────
    def _execute_additional_trade(
            self,
            trigger: str,
            side: Optional[str] = None) -> bool:
        """
        Place an additional leg after an add‑trade condition fires.

        Parameters
        ----------
        trigger : str
            A tag describing why the order is being placed.
        side : str | None
            'BUY' or 'SELL'. If *None* the legacy behaviour is used
            (“Buy Only” → buy, “Sell Only” → sell, “All Trades” → **no order**).
            Providing *side* enables the new no‑restriction logic.
        """
        trade_restriction = self.config.get('trade_restriction_var', 'All Trades')
        qty = parse_numeric_input(self.config.get('max_added_trade_qty', '0'))
        if qty <= 0:
            return False

        log_details = {
            'strategy': self.name,
            'event': f'additional_trade_{trigger}',
            'variables': self._get_common_entry_log_vars()
        }

        # ── Explicit one‑way restrictions
        if trade_restriction == 'Buy Only':
            return self.trade_manager.execute_automated_buy_trade(
                config=self.config,
                triggered_by=f"add_leg_{trigger}",
                entry_log_details=log_details,
                qty=qty,
                bypass_max_qty_check=True
            )
        if trade_restriction == 'Sell Only':
            return self.trade_manager.execute_automated_sell_trade(
                config=self.config,
                triggered_by=f"add_leg_{trigger}",
                entry_log_details=log_details,
                qty=qty,
                bypass_max_qty_check=True
            )

        # ── No restriction: must have a side to act
        if trade_restriction == 'All Trades':
            if side == 'BUY':
                return self.trade_manager.execute_automated_buy_trade(
                    config=self.config,
                    triggered_by=f"add_leg_{trigger}",
                    entry_log_details=log_details,
                    qty=qty,
                    bypass_max_qty_check=True
                )
            elif side == 'SELL':
                return self.trade_manager.execute_automated_sell_trade(
                    config=self.config,
                    triggered_by=f"add_leg_{trigger}",
                    entry_log_details=log_details,
                    qty=qty,
                    bypass_max_qty_check=True
                )
            else:
                self.logger.warning(
                    "All Trades restriction but no side specified – no order sent."
                )
                return False

        return False