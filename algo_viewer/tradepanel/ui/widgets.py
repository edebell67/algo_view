import tkinter as tk
from tkinter import ttk, messagebox
import pandas as pd
from typing import Optional, Dict, Any, List,Callable

from tradepanel import utils, models # For type hints, formatting

class DrillDownWindow(tk.Toplevel):
    """A Toplevel window to display detailed data in a Treeview."""
    def __init__(self, parent: tk.Misc, df_drill: Optional[pd.DataFrame], title_drill: str):
        super().__init__(parent)
        self.title(title_drill)
        self.geometry("800x400")

        if df_drill is None or df_drill.empty:
            messagebox.showinfo("No Data", "No detailed data to display for this selection.", parent=self)
            self.destroy()
            return

        frame_d = ttk.Frame(self)
        frame_d.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        tree_d = ttk.Treeview(frame_d, show="headings")
        vsb_d = ttk.Scrollbar(frame_d, orient="vertical", command=tree_d.yview)
        hsb_d = ttk.Scrollbar(frame_d, orient="horizontal", command=tree_d.xview)
        tree_d.configure(yscrollcommand=vsb_d.set, xscrollcommand=hsb_d.set)
        
        vsb_d.pack(side=tk.RIGHT, fill=tk.Y)
        hsb_d.pack(side=tk.BOTTOM, fill=tk.X)
        tree_d.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Define columns to exclude from drill-down display
        excluded_cols = {
            "product_type", "entry_price2", "latest_price2", "percent_profit",
            "percent_loss", "rl_signal", "pos_net_return_buy", "pos_net_return_sell",
            "int_profit", "int_profit_time", "RL_Check", "trade_diff",
            "buy_count", "sell_count", "signal_lower"
        }
        
        display_df_d = df_drill.copy()
        # Ensure columns are strings for Treeview
        cols_d = [str(c) for c in display_df_d.columns if str(c) not in excluded_cols]

        if not cols_d:
            messagebox.showwarning("Drill Down Error", "No columns to display after filtering.", parent=self)
            self.destroy()
            return

        tree_d["columns"] = cols_d
        for col_d_name in cols_d:
            tree_d.heading(col_d_name, text=col_d_name)
            tree_d.column(col_d_name, width=100, anchor="w", stretch=tk.NO)

        for _, row_d_data in display_df_d.iterrows():
            values = [str(row_d_data.get(c_d, '')).strip() if pd.notna(row_d_data.get(c_d)) else '' for c_d in cols_d]
            tree_d.insert("", "end", values=values)


class StatPanelWidget(ttk.Frame):
    """A widget to display statistics for a category of trades (e.g., Buy Open)."""
    def __init__(self, parent: tk.Misc, title_csp: str, df_csp: Optional[pd.DataFrame],
                 avg_price_csp: Optional[float], trade_type_csp: str, selected_return_type: str,
                 on_drill_down: Callable[[pd.DataFrame, str], None]):
        super().__init__(parent, relief=tk.RIDGE, borderwidth=1, padding=5)
        
        self.on_drill_down = on_drill_down

        ttk.Label(self, text=title_csp, font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        
        total_trades_csp, positive_trades_csp, positive_value_csp = 0, 0, 0.0
        positive_df_for_drill = pd.DataFrame() # type: ignore

        if df_csp is not None and not df_csp.empty and selected_return_type in df_csp.columns:
            total_trades_csp = len(df_csp)
            df_csp_copy = df_csp.copy()
            df_csp_copy[selected_return_type] = pd.to_numeric(df_csp_copy[selected_return_type], errors='coerce').fillna(0)
            
            positive_df_for_drill = df_csp_copy[df_csp_copy[selected_return_type] > 0]
            positive_trades_csp = len(positive_df_for_drill)
            positive_value_csp = positive_df_for_drill[selected_return_type].sum() if not positive_df_for_drill.empty else 0.0
        
        # --- MODIFICATION START ---
        # Calculate percentage for Positive Trades
        positive_trades_percentage = 0
        if total_trades_csp > 0:
            positive_trades_percentage = int((positive_trades_csp / total_trades_csp) * 100)
        
        positive_trades_display_text = f"{positive_trades_csp} ({positive_trades_percentage}%)"
        # --- MODIFICATION END ---

        self._add_stat_row("Total Trades:", str(total_trades_csp), 1, df_csp, f"{title_csp} - Total Trades")
        # Use the new display text for Positive Trades
        self._add_stat_row("Positive Trades:", positive_trades_display_text, 2, positive_df_for_drill, f"{title_csp} - Positive Trades")
        self._add_stat_row("Positive Value:", utils.format_pnl(positive_value_csp), 3, positive_df_for_drill, f"{title_csp} - Positive Value (Detail)")

        if avg_price_csp is not None and pd.notna(avg_price_csp):
            avg_label_text = "Avg Buy Price:" if trade_type_csp.lower() == "buy" else "Avg Sell Price:"
            self._add_stat_row(avg_label_text, utils.format_price(avg_price_csp), 4, df_csp, f"{title_csp} - {avg_label_text} Contributing")

    def _add_stat_row(self, label_text: str, value_text: str, row_num: int, 
                      drill_df: Optional[pd.DataFrame], drill_title: str):
        ttk.Label(self, text=label_text).grid(row=row_num, column=0, sticky="w")
        value_label = ttk.Label(self, text=value_text, foreground="blue", cursor="hand2")
        value_label.grid(row=row_num, column=1, sticky="w")
        if drill_df is not None and not drill_df.empty:
            value_label.bind("<Button-1>", lambda e, d=drill_df.copy(), t=drill_title: self.on_drill_down(d, t))
# --- END OF MODIFIED StatPanelWidget ---


class BlockDisplayWidget(ttk.Frame):
    """A widget to display data for a single time block."""
    def __init__(self, parent: tk.Misc, block_index: int, block_size_min: int,
                 nominal_range_str: str, latest_price_block: Optional[float],
                 open_data_block: pd.DataFrame, closed_data_block: pd.DataFrame,
                 avg_buy_open: Optional[float], avg_sell_open: Optional[float],
                 avg_buy_closed: Optional[float], avg_sell_closed: Optional[float],
                 selected_return_type: str,
                 on_drill_down: Callable[[pd.DataFrame, str], None]):
        super().__init__(parent, relief=tk.GROOVE, borderwidth=1, padding=5)

        latest_price_str = utils.format_price(latest_price_block)
        title_text = f"Block {block_index} ({block_size_min}m) {nominal_range_str}    Latest Price: {latest_price_str}"
        ttk.Label(self, text=title_text, font=("Arial", 10, "bold")).pack(side=tk.TOP, anchor="w", pady=(0, 5))

        panels_frame = ttk.Frame(self)
        panels_frame.pack(fill=tk.X, expand=True)

        # Data for panels
        buy_open_df = open_data_block[open_data_block["signal"] == "buy"] if not open_data_block.empty and "signal" in open_data_block else pd.DataFrame()
        sell_open_df = open_data_block[open_data_block["signal"] == "sell"] if not open_data_block.empty and "signal" in open_data_block else pd.DataFrame()
        buy_closed_df = closed_data_block[closed_data_block["signal"] == "buy"] if not closed_data_block.empty and "signal" in closed_data_block else pd.DataFrame()
        sell_closed_df = closed_data_block[closed_data_block["signal"] == "sell"] if not closed_data_block.empty and "signal" in closed_data_block else pd.DataFrame()

        self.buy_open_total_trades = len(buy_open_df)
        self.sell_open_total_trades = len(sell_open_df)
        self.buy_closed_total_trades = len(buy_closed_df)
        self.sell_closed_total_trades = len(sell_closed_df)

        # 2025-07-29: Calculate and store positive closed trades for bias calculation
        if selected_return_type in closed_data_block.columns:
            closed_data_block_copy = closed_data_block.copy()
            closed_data_block_copy[selected_return_type] = pd.to_numeric(closed_data_block_copy[selected_return_type], errors='coerce').fillna(0)

            self.buy_closed_positive_trades = len(closed_data_block_copy[(closed_data_block_copy["signal"] == "buy") & (closed_data_block_copy[selected_return_type] > 0)])
            self.sell_closed_positive_trades = len(closed_data_block_copy[(closed_data_block_copy["signal"] == "sell") & (closed_data_block_copy[selected_return_type] > 0)])
        else:
            self.buy_closed_positive_trades = 0
            self.sell_closed_positive_trades = 0

        # 2025-07-27: Debugging data within BlockDisplayWidget
        print(f"DEBUG: Block {block_index} - open_data_block shape: {open_data_block.shape if open_data_block is not None else 'None'}")
        print(f"DEBUG: Block {block_index} - closed_data_block shape: {closed_data_block.shape if closed_data_block is not None else 'None'}")
        print(f"DEBUG: Block {block_index} - buy_open_df shape: {buy_open_df.shape}")
        print(f"DEBUG: Block {block_index} - sell_open_df shape: {sell_open_df.shape}")
        print(f"DEBUG: Block {block_index} - buy_closed_df shape: {buy_closed_df.shape}")
        print(f"DEBUG: Block {block_index} - sell_closed_df shape: {sell_closed_df.shape}")
        print(f"DEBUG: Block {block_index} - buy_closed_positive_trades: {self.buy_closed_positive_trades}")
        print(f"DEBUG: Block {block_index} - sell_closed_positive_trades: {self.sell_closed_positive_trades}")

        StatPanelWidget(panels_frame, "Buy (Open)", buy_open_df, avg_buy_open, "buy", selected_return_type, on_drill_down).pack(side=tk.LEFT, fill="x", expand=True, padx=2)
        StatPanelWidget(panels_frame, "Sell (Open)", sell_open_df, avg_sell_open, "sell", selected_return_type, on_drill_down).pack(side=tk.LEFT, fill="x", expand=True, padx=2)
        StatPanelWidget(panels_frame, "Buy (Closed)", buy_closed_df, avg_buy_closed, "buy", selected_return_type, on_drill_down).pack(side=tk.LEFT, fill="x", expand=True, padx=2)
        StatPanelWidget(panels_frame, "Sell (Closed)", sell_closed_df, avg_sell_closed, "sell", selected_return_type, on_drill_down).pack(side=tk.LEFT, fill="x", expand=True, padx=2)