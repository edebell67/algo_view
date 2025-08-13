import tkinter as tk
from tkinter import ttk
from tksheet import Sheet
import threading
import time
from datetime import datetime, timedelta
from queue import Queue, Empty
from collections import deque
import numpy as np

# This is a placeholder for your actual API client.
# You need to have a file named 'api.py' in a 'tradepanel' subfolder.
class APIClient:
    def __init__(self, is_simulation_mode=False):
        self.is_simulation_mode = is_simulation_mode
        self._sim_price = 1.3616

    def fetch_forex_prices(self, product):
        # In a real application, this would make an API call.
        # Here, we simulate price movement for demonstration.
        self._sim_price += np.random.uniform(-0.0002, 0.0002)
        spread = 0.0001
        return {'bid': self._sim_price, 'ask': self._sim_price + spread}

# --- Configuration ---
PRODUCT_TO_TRACK = "gbp"
PIP_SIZE = 0.0001
DECIMAL_PLACES = 4
COLOR_MAX_FREQ = "yellow"
COLOR_PRICE_ABOVE = "lightgreen"
COLOR_PRICE_BELOW = "lightcoral"
LEVELS_PER_SIDE = 10
TOTAL_LEVELS = (LEVELS_PER_SIDE * 2) + 1
RECENT_PRICE_WINDOW = 100
INITIAL_CENTER_FALLBACK = 1.3616
COL_INTERVAL = 1
DEFAULT_TRADE_QTY = 100000
COMMISSION = 20

class TradeManager:
    def __init__(self, app):
        self.app = app
        self.open_trades = []
        self.trade_history = []
        self.next_trade_id = 1

    def execute_trade(self, direction, price, signal):
        trade = {
            "id": self.next_trade_id,
            "direction": direction,
            "entry_time": datetime.now(),
            "entry_price": price,
            "qty": DEFAULT_TRADE_QTY,
            "pnl": 0,
            "signal": signal
        }
        self.open_trades.append(trade)
        self.next_trade_id += 1

    def close_trade(self, trade_id):
        trade_to_close = next((t for t in self.open_trades if t['id'] == trade_id), None)
        if trade_to_close:
            trade_to_close['exit_time'] = datetime.now()
            if trade_to_close['direction'] == 'BUY':
                trade_to_close['exit_price'] = self.app.current_bid
            else:
                trade_to_close['exit_price'] = self.app.current_ask
            self.trade_history.insert(0, trade_to_close)
            self.open_trades = [t for t in self.open_trades if t['id'] != trade_id]

    def close_all_trades(self):
        for trade in list(self.open_trades):
            self.close_trade(trade['id'])
        
    def clear_all_trades(self):
        self.open_trades = []
        self.trade_history = []

    def update_pnl(self, current_bid, current_ask):
        for trade in self.open_trades:
            if trade['direction'] == 'BUY':
                pnl = (current_bid - trade['entry_price']) * trade['qty'] - COMMISSION
            else: # SELL
                pnl = (trade['entry_price'] - current_ask) * trade['qty'] - COMMISSION
            trade['pnl'] = pnl
        return True

    def check_profit_target(self):
        try:
            profit_target = float(self.app.profit_target_var.get())
        except (ValueError, TypeError):
            return # Ignore if the value is not a valid number

        for trade in list(self.open_trades):
            if trade['pnl'] >= profit_target:
                self.close_trade(trade['id'])

    def check_auto_trade_condition(self):
        if len(self.app.historical_data) < 2:
            return

        latest_col = self.app.historical_data[0]
        prev_col = self.app.historical_data[1]

        latest_max_freq_key = latest_col[2]
        prev_max_freq_key = prev_col[2]

        if not latest_max_freq_key or not prev_max_freq_key:
            return

        latest_price = float(latest_max_freq_key)
        prev_price = float(prev_max_freq_key)

        # Close existing trades if reversal condition is met
        if self.open_trades:
            existing_trade = self.open_trades[0]
            if existing_trade['direction'] == 'BUY' and latest_price < prev_price:
                self.close_trade(existing_trade['id'])
            elif existing_trade['direction'] == 'SELL' and latest_price > prev_price:
                self.close_trade(existing_trade['id'])

        # Open new trade
        if latest_price > prev_price:
            self.execute_trade('BUY', self.app.current_ask, 'AUTO')
        elif latest_price < prev_price:
            self.execute_trade('SELL', self.app.current_bid, 'AUTO')


class PriceTrackerApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{PRODUCT_TO_TRACK.upper()} Price Tracker & Trader")
        self.root.geometry("1200x600")

        self.api_client = APIClient(is_simulation_mode=True) # Set to True for testing
        print("APIClient initialized in simulation mode.")

        self.trade_manager = TradeManager(self)

        self.recent_prices = deque(maxlen=RECENT_PRICE_WINDOW)
        self.current_center_price = self._get_initial_price()
        self.current_bid = 0
        self.current_ask = 0

        self.auto_trade_var = tk.BooleanVar(value=True)
        self.profit_target_var = tk.StringVar(value="25")

        # --- Main UI Structure ---
        self.paned_window = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        self.paned_window.pack(fill=tk.BOTH, expand=True)

        # --- Left Panel: Trading ---
        self.trade_panel_frame = ttk.Frame(self.paned_window, width=400)
        self.paned_window.add(self.trade_panel_frame, weight=1)
        self._setup_trade_panel()

        # --- Right Panel: Price Tracker ---
        self.sheet_frame = ttk.Frame(self.paned_window, width=800)
        self.paned_window.add(self.sheet_frame, weight=2)
        self.sheet = Sheet(self.sheet_frame)
        self.sheet.enable_bindings()
        self.sheet.pack(fill="both", expand=True)

        self.data_queue = Queue()
        self.grid_data_queue = Queue()
        self.current_counts = {}
        self.price_levels = []
        self.historical_data = []
        self.last_price_key = None
        self.highlighted_cells = {}

        self.is_grid_locked = False
        self.is_rebuilding = False
        self.needs_grid_rebuild = False

        now = datetime.now()
        self.interval_start_time = now - timedelta(minutes=now.minute % COL_INTERVAL,
                                                   seconds=now.second,
                                                   microseconds=now.microsecond)
        
        self.rebuild_grid()
        
        self.running = True
        self.fetch_thread = threading.Thread(target=self.price_fetcher, daemon=True)
        self.fetch_thread.start()

        self.update_gui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.update_clock()

    def prepare_grid_data_worker(self, center_price, historical_data, current_counts, interval_start_time):
        live_header = interval_start_time.strftime("%H:%M")
        historical_headers = [ts.strftime("%H:%M") for ts, _, _ in historical_data]
        headers = ["Price", live_header] + historical_headers

        center_rounded = round(center_price / PIP_SIZE) * PIP_SIZE
        start_price = center_rounded + (LEVELS_PER_SIDE * PIP_SIZE)
        price_levels = [f"{start_price - i * PIP_SIZE:.{DECIMAL_PLACES}f}" for i in range(TOTAL_LEVELS)]
        
        new_sheet_data = []
        for level in price_levels:
            row_data = [level, current_counts.get(level, "")]
            for _, hist_counts, _ in historical_data:
                row_data.append(hist_counts.get(level, ""))
            new_sheet_data.append(row_data)
        
        self.grid_data_queue.put((headers, price_levels, new_sheet_data))

    def update_clock(self):
        now = time.strftime("%H:%M:%S")
        self.time_label.config(text=now)
        self.root.after(1000, self.update_clock)

    def _setup_trade_panel(self):
        # Current time display
        self.time_label = ttk.Label(self.trade_panel_frame, text="", font=("Helvetica", 12))
        self.time_label.pack(pady=5, padx=5, anchor='e')

        # Auto-trade checkbox
        auto_trade_check = ttk.Checkbutton(self.trade_panel_frame, text="Auto Trade", variable=self.auto_trade_var, command=self.toggle_manual_controls)
        auto_trade_check.pack(pady=5, padx=5, anchor='w')

        pt_frame = ttk.Frame(self.trade_panel_frame)
        pt_frame.pack(pady=5, padx=5, anchor='w')
        ttk.Label(pt_frame, text="Profit Target:").pack(side=tk.LEFT)
        pt_entry = ttk.Entry(pt_frame, textvariable=self.profit_target_var, width=10)
        pt_entry.pack(side=tk.LEFT)

        # Trades display sheet
        self.trade_sheet = Sheet(self.trade_panel_frame, height=250)
        self.trade_sheet.headers(["ID", "Entry Time", "Direction", "Entry Price", "Qty", "P&L", "Close"])
        self.trade_sheet.pack(fill="both", expand=True, padx=5, pady=5)
        self.trade_sheet.column_width(0, 40)
        self.trade_sheet.column_width(1, 70)
        self.trade_sheet.column_width(4, 80)
        self.trade_sheet.column_width(5, 80)
        self.trade_sheet.column_width(6, 50)

        # History display sheet
        ttk.Label(self.trade_panel_frame, text="Trade History").pack(pady=(10,0))
        self.history_sheet = Sheet(self.trade_panel_frame, height=150)
        self.history_sheet.headers(["ID", "Exit Time", "Direction", "Entry Price", "Exit Price", "P&L"])
        self.history_sheet.pack(fill="both", expand=True, padx=5, pady=5)
        self.history_sheet.column_width(0, 40)
        self.history_sheet.column_width(1, 70)
        self.history_sheet.column_width(5, 80)


        # Manual controls frame
        self.manual_controls_frame = ttk.Frame(self.trade_panel_frame)
        self.manual_controls_frame.pack(fill='x', padx=5, pady=5)

        self.buy_button = ttk.Button(self.manual_controls_frame, text="Manual Buy", command=self.manual_buy)
        self.buy_button.pack(side=tk.LEFT, padx=2)

        self.sell_button = ttk.Button(self.manual_controls_frame, text="Manual Sell", command=self.manual_sell)
        self.sell_button.pack(side=tk.LEFT, padx=2)

        self.close_all_button = ttk.Button(self.manual_controls_frame, text="Close All", command=self.close_all_trades)
        self.close_all_button.pack(side=tk.RIGHT, padx=2)
        
        self.clear_all_button = ttk.Button(self.manual_controls_frame, text="Clear All", command=self.clear_all_trades)
        self.clear_all_button.pack(side=tk.RIGHT, padx=2)

        self.toggle_manual_controls()

    def manual_buy(self):
        self.trade_manager.execute_trade('BUY', self.current_ask, 'MANUAL')
        self.update_trade_sheet()

    def manual_sell(self):
        self.trade_manager.execute_trade('SELL', self.current_bid, 'MANUAL')
        self.update_trade_sheet()

    def close_all_trades(self):
        self.trade_manager.close_all_trades()
        self.update_trade_sheet()
        self.update_history_sheet()

    def clear_all_trades(self):
        self.trade_manager.clear_all_trades()
        self.update_trade_sheet()
        self.update_history_sheet()

    def update_history_sheet(self):
        self.history_sheet.set_sheet_data([["" for _ in range(6)] for _ in range(len(self.trade_manager.trade_history))], reset_col_positions=True, reset_row_positions=True)
        for i, trade in enumerate(self.trade_manager.trade_history):
            direction_arrow = '↑' if trade['direction'] == 'BUY' else '↓'
            self.history_sheet.set_row_data(i, [
                trade['id'],
                trade['exit_time'].strftime("%H:%M:%S"),
                direction_arrow,
                f"{trade['entry_price']:.5f}",
                f"{trade['exit_price']:.5f}",
                f"{trade['pnl']:.2f}"
            ])
        self.history_sheet.redraw()

    def toggle_manual_controls(self):
        if self.auto_trade_var.get():
            for widget in self.manual_controls_frame.winfo_children():
                widget.configure(state='disabled')
        else:
            for widget in self.manual_controls_frame.winfo_children():
                widget.configure(state='normal')

    def update_trade_sheet(self):
        self.trade_sheet.set_sheet_data([["" for _ in range(7)] for _ in range(len(self.trade_manager.open_trades))], reset_col_positions=True, reset_row_positions=True)
        for i, trade in enumerate(self.trade_manager.open_trades):
            direction_arrow = '↑' if trade['direction'] == 'BUY' else '↓'
            self.trade_sheet.set_row_data(i, [
                trade['id'],
                trade['entry_time'].strftime("%H:%M:%S"),
                direction_arrow,
                f"{trade['entry_price']:.5f}",
                trade['qty'],
                f"{trade['pnl']:.2f}",
                "Close"
            ])
            self.trade_sheet.create_button(i, 6, text="Close", command=lambda trade_id=trade['id']: self.close_trade(trade_id))
        self.trade_sheet.redraw()

    def close_trade(self, trade_id):
        self.trade_manager.close_trade(trade_id)
        self.update_trade_sheet()
        self.update_history_sheet()

    def _get_initial_price(self) -> float:
        print("Fetching initial price to center the grid...")
        try:
            price_data = self.api_client.fetch_forex_prices(PRODUCT_TO_TRACK)
            if price_data and 'bid' in price_data and 'ask' in price_data:
                self.current_bid = price_data['bid']
                self.current_ask = price_data['ask']
                mid_price = (self.current_bid + self.current_ask) / 2
                print(f"Initial center price: {mid_price}")
                return mid_price
        except Exception as e:
            print(f"Could not fetch initial price: {e}")
        
        print(f"Using fallback initial price: {INITIAL_CENTER_FALLBACK}")
        return INITIAL_CENTER_FALLBACK

    def _clear_highlights(self):
        for (row, col), color in self.highlighted_cells.items():
            self.sheet.dehighlight_cells(row=row, column=col)
        self.highlighted_cells = {}

    def rebuild_grid(self):
        print(f"Rebuilding grid, centering around {self.current_center_price:.{DECIMAL_PLACES}f}")
        self._clear_highlights()

        live_header = self.interval_start_time.strftime("%H:%M")
        historical_headers = [ts.strftime("%H:%M") for ts, _, _ in self.historical_data]
        headers = ["Price", live_header] + historical_headers

        center_rounded = round(self.current_center_price / PIP_SIZE) * PIP_SIZE
        start_price = center_rounded + (LEVELS_PER_SIDE * PIP_SIZE)
        self.price_levels = [f"{start_price - i * PIP_SIZE:.{DECIMAL_PLACES}f}" for i in range(TOTAL_LEVELS)]
        
        new_sheet_data = []
        for level in self.price_levels:
            row_data = [level, self.current_counts.get(level, "")]
            for _, hist_counts, _ in self.historical_data:
                row_data.append(hist_counts.get(level, ""))
            new_sheet_data.append(row_data)

        self.sheet.set_sheet_data(new_sheet_data, reset_col_positions=True, reset_row_positions=True)
        self.sheet.headers(headers)
        self.sheet.column_width(0, 100)
        for i in range(1, len(headers)): self.sheet.column_width(i, 70)
        self.sheet.readonly_columns(list(range(len(headers))))

        for i, (ts, counts, max_key) in enumerate(self.historical_data):
            col_index = i + 2 
            if max_key and max_key in self.price_levels:
                try:
                    row_index = self.price_levels.index(max_key)
                    self.sheet.highlight_cells(row=row_index, column=col_index, bg=COLOR_MAX_FREQ)
                    self.highlighted_cells[(row_index, col_index)] = COLOR_MAX_FREQ
                except ValueError:
                    pass
        
        self._apply_live_highlights()
        self.sheet.redraw()

    def price_fetcher(self):
        while self.running:
            price_data = self.api_client.fetch_forex_prices(PRODUCT_TO_TRACK)
            if price_data and 'bid' in price_data and 'ask' in price_data:
                self.data_queue.put(price_data)
            else:
                self.data_queue.put(None)
            time.sleep(1)

    def update_gui(self):
        # --- Process incoming price data ---
        while not self.data_queue.empty():
            price_data = self.data_queue.get_nowait()
            if price_data is not None:
                self.process_new_price(price_data)
        
        # --- Check if a grid rebuild is needed and not already running ---
        if self.needs_grid_rebuild and not self.is_rebuilding:
            self.is_rebuilding = True
            self.needs_grid_rebuild = False
            # Start the heavy data prep in a background thread
            threading.Thread(target=self.prepare_grid_data_worker,
                             args=(self.current_center_price, self.historical_data.copy(), self.current_counts.copy(), self.interval_start_time),
                             daemon=True).start()

        # --- Check if the background thread has finished preparing data ---
        try:
            (headers, price_levels, new_sheet_data) = self.grid_data_queue.get_nowait()
            self.apply_new_grid_data(headers, price_levels, new_sheet_data)
            self.is_rebuilding = False # Rebuild complete
        except Empty:
            pass # No new grid data yet

        self.root.after(100, self.update_gui)

    def apply_new_grid_data(self, headers, price_levels, new_sheet_data):
        self.is_grid_locked = True
        self._clear_highlights()

        self.price_levels = price_levels
        self.sheet.set_sheet_data(new_sheet_data, reset_col_positions=True, reset_row_positions=True)
        self.sheet.headers(headers)
        self.sheet.column_width(0, 100)
        for i in range(1, len(headers)): self.sheet.column_width(i, 70)
        self.sheet.readonly_columns(list(range(len(headers))))

        # Apply historical highlights
        for i, (ts, counts, max_key) in enumerate(self.historical_data):
            col_index = i + 2 
            if max_key and max_key in self.price_levels:
                try:
                    row_index = self.price_levels.index(max_key)
                    self.sheet.highlight_cells(row=row_index, column=col_index, bg=COLOR_MAX_FREQ)
                    self.highlighted_cells[(row_index, col_index)] = COLOR_MAX_FREQ
                except ValueError:
                    pass
        
        self._apply_live_highlights()
        self.sheet.redraw()
        self.is_grid_locked = False

    def process_new_price(self, price_data):
        self.current_bid = price_data['bid']
        self.current_ask = price_data['ask']
        price = (self.current_bid + self.current_ask) / 2
        
        pnl_updated = self.trade_manager.update_pnl(self.current_bid, self.current_ask)
        if pnl_updated:
            self.trade_manager.check_profit_target()
            self.update_trade_sheet()
            self.update_history_sheet()
        
        self.recent_prices.append(price)

        now = datetime.now()
        if now >= self.interval_start_time + timedelta(minutes=COL_INTERVAL):
            print(f"Archiving column for interval {self.interval_start_time.strftime('%H:%M')}")
            
            max_freq_key = max(self.current_counts, key=self.current_counts.get) if self.current_counts else None
            self.historical_data.insert(0, (self.interval_start_time, self.current_counts.copy(), max_freq_key))
            
            if self.auto_trade_var.get():
                self.trade_manager.check_auto_trade_condition()
                self.update_trade_sheet()
                self.update_history_sheet()

            self.current_counts = {}
            self.last_price_key = None
            self.interval_start_time = now - timedelta(minutes=now.minute % COL_INTERVAL,
                                                       seconds=now.second,
                                                       microseconds=now.microsecond)
            self.needs_grid_rebuild = True

        top_price = float(self.price_levels[0])
        bottom_price = float(self.price_levels[-1])
        if not (bottom_price <= price <= top_price):
            self.current_center_price = np.median(self.recent_prices)
            self.needs_grid_rebuild = True

        price_key = f"{round(price / PIP_SIZE) * PIP_SIZE:.{DECIMAL_PLACES}f}"
        self.current_counts[price_key] = self.current_counts.get(price_key, 0) + 1
        self.last_price_key = price_key
        
        self.update_live_column_and_highlights()

    def update_live_column_and_highlights(self):
        if self.is_grid_locked:
            return # Do not update UI while grid is being rebuilt
        for i, level_str in enumerate(self.price_levels):
            if i < len(self.sheet.get_sheet_data()):
                count = self.current_counts.get(level_str, "")
                if self.sheet.get_cell_data(i, 1) != str(count):
                     self.sheet.set_cell_data(i, 1, count, redraw=False)
        
        for (row, col), color in list(self.highlighted_cells.items()):
            if col == 1:
                self.sheet.dehighlight_cells(row=row, column=col)
                del self.highlighted_cells[(row, col)]
        
        self._apply_live_highlights()
        self.sheet.redraw()

    def _apply_live_highlights(self):
        max_freq_row, current_price_row = None, None
        max_freq_price_key = max(self.current_counts, key=self.current_counts.get) if self.current_counts else None

        try:
            if max_freq_price_key: max_freq_row = self.price_levels.index(max_freq_price_key)
            if self.last_price_key: current_price_row = self.price_levels.index(self.last_price_key)
        except ValueError:
            pass

        if current_price_row is not None and max_freq_row is not None:
            if current_price_row < max_freq_row: color = COLOR_PRICE_ABOVE
            elif current_price_row > max_freq_row: color = COLOR_PRICE_BELOW
            else: color = COLOR_MAX_FREQ
            
            self.sheet.highlight_cells(row=current_price_row, column=1, bg=color)
            self.highlighted_cells[(current_price_row, 1)] = color

        if max_freq_row is not None and max_freq_row != current_price_row:
            self.sheet.highlight_cells(row=max_freq_row, column=1, bg=COLOR_MAX_FREQ)
            self.highlighted_cells[(max_freq_row, 1)] = COLOR_MAX_FREQ

    def on_closing(self):
        self.running = False
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = PriceTrackerApp(root)
    root.mainloop()