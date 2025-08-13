# FILE: floating_log.py
# CREATED: 2025-07-22
# UPDATED: 2025-07-23: Added conversational transcript formatting.
"""
A self-contained module for a floating log window in a Tkinter application.

This module provides a custom logging handler and a Toplevel window that
displays structured, color-coded log messages in real-time.

Key Features:
- UILogHandler: A custom handler that formats logs as JSON and distributes
  them to a file, an in-memory deque (for history), and a queue (for the live UI).
- FloatingLogWindow: A Toplevel window that displays logs, auto-scrolls smartly,
  and loads historical data instantly upon opening.
- Thread-Safe: Uses a queue for safe communication between worker threads and the UI thread.
"""

import tkinter as tk
from tkinter import ttk, font
import logging
import json
import queue
import collections
from datetime import datetime
import threading
from typing import Deque, Optional, Dict, Any

# --- Global logger instance ---
# Other modules will import this logger to send messages to the floating log window.
# Example: from .floating_log import tradeflow
#          tradeflow.info("trade_executed", {"trade_id": "123", "price": 1.5})
tradeflow = logging.getLogger("tradeflow")

# 2025-07-23: Conversational Formatting Logic
def format_log_as_transcript(log_data: Dict[str, Any]) -> str:
    """
    Formats a structured log dictionary into a human-readable, conversational string.
    """
    event = log_data.get("event", "unknown_event")
    level = log_data.get("level", "INFO").upper()
    ts = log_data.get("ts", datetime.now().strftime('%H:%M:%S'))
    
    # Default message is just the event name if no specific template exists
    message = f"[{ts}] {level}: Event '{event}' occurred."

    # --- Event-to-Transcript Templates ---
    if event == "s07_evaluation_start":
        message = f"[{ts}] Evaluating Strategy S07..."
    elif event == "s07_buy_check":
        variables = log_data.get('variables', {})
        cond1_pass = "PASS" if variables.get('cond1_buy_pass') else "FAIL"
        cond2_pass = "PASS" if variables.get('cond2_buy_pass') else "FAIL"
        cond3_pass = "PASS" if variables.get('cond3_buy_pass') else "FAIL"
        message = f"[{ts}] S07 BUY Check: [PosBuys > Thresh: {cond1_pass} ({variables.get('buy_pos',0)} > {variables.get('threshold',0)})], [PosBuys > PosSells: {cond2_pass} ({variables.get('buy_pos',0)} > {variables.get('sell_pos',0)})], [Trades > 0: {cond3_pass}]"
    elif event == "manual_buy_button_ui":
        message = f"[{ts}] Operator manually initiated a BUY trade for {log_data.get('product', 'N/A').upper()}."
    elif event == "manual_sell_button_ui":
        message = f"[{ts}] Operator manually initiated a SELL trade for {log_data.get('product', 'N/A').upper()}.";
    elif event.startswith("s00bs_replace"):
        trade_type = "BUY" if "buy" in event else "SELL"
        message = f"[{ts}] Strategy S00BS is replacing a missing {trade_type} position for {log_data.get('product', 'N/A').upper()} to maintain balance.";
    elif event == "s07_buy_entry":
        variables = log_data.get('variables', {});
        message = f"[{ts}] Strategy S07 is triggering a BUY. The number of positive buy trades ({variables.get('b0_buy_open_pos', 0)}) is greater than the threshold ({variables.get('s07_pos_trade_threshold', 0)}) and greater than the positive sell trades ({variables.get('b0_sell_open_pos', 0)}).";
    elif event == "s07_sell_entry":
        variables = log_data.get('variables', {});
        message = f"[{ts}] Strategy S07 is triggering a SELL. The number of positive sell trades ({variables.get('b0_sell_open_pos', 0)}) is greater than the threshold ({variables.get('s07_pos_trade_threshold', 0)}) and greater than the positive buy trades ({variables.get('b0_buy_open_pos', 0)}).";
    elif event == "StopLoss":
        variables = log_data.get('variables', {});
        message = f"[{ts}] A trade was closed due to stop-loss. P&L of {variables.get('pnl', 0.0):.2f} was at or below the stop-loss value of {variables.get('sl_val', 0.0):.2f}.";
    elif event == "ProfitTarget":
        variables = log_data.get('variables', {});
        message = f"[{ts}] A trade was closed after hitting its profit target of {variables.get('pt_val', 0.0):.2f} with a P&L of {variables.get('pnl', 0.0):.2f}.";
    # Add more elif blocks here for other events to make them conversational

    return message


class UILogHandler(logging.Handler):
    """
    A custom logging handler that processes structured log records.

    It performs three actions for each log record:
    1. Appends the formatted JSON log to an in-memory deque (for history).
    2. Puts the formatted JSON log into a thread-safe queue for the UI to consume.
    3. Writes the formatted JSON log to a 'event_log.jsonl' file.
    """
    def __init__(self, log_file_path: str = "event_log.jsonl", maxlen: int = 10000):
        super().__init__()
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.history: Deque[str] = collections.deque(maxlen=maxlen)
        
        # 2025-07-22: File I/O and threading lock
        self._file_lock = threading.Lock()
        try:
            self.log_file = open(log_file_path, 'a', encoding='utf-8')
        except IOError as e:
            # Fallback to console if file can't be opened
            self.log_file = None
            logging.error(f"Could not open log file {log_file_path}: {e}")

    def emit(self, record: logging.LogRecord) -> None:
        """
        Process a log record, format it, and distribute it.
        
        Args:
            record: The LogRecord object from the logging framework.
                    Expected to have a dictionary as its second argument.
        """
        # 2025-07-22: Format the log record into a structured dictionary
        log_data = {
            "ts": datetime.fromtimestamp(record.created).strftime('%Y-%m-%d %H:%M:%S'),
            "level": record.levelname,
            "event": record.getMessage() # The main message string
        }
        
        # Merge structured fields if provided as a dictionary
        if record.args and isinstance(record.args, dict):
            log_data.update(record.args)

        try:
            json_log_entry = json.dumps(log_data, default=str)
            
            # Add to history and queue for the UI
            self.history.append(json_log_entry)
            self.log_queue.put(json_log_entry)
            
            # Write to the JSONL file
            if self.log_file:
                with self._file_lock:
                    self.log_file.write(json_log_entry + '\n')
                    self.log_file.flush()

        except Exception as e:
            # Handle potential errors during formatting or writing
            logging.error(f"Error in UILogHandler.emit: {e}")

    def close(self) -> None:
        """Close the log file when the handler is closed."""
        if self.log_file:
            with self._file_lock:
                self.log_file.close()
        super().close()


class FloatingLogWindow(tk.Toplevel):
    """
    A Toplevel window that displays log messages from the UILogHandler.
    """
    def __init__(self, parent: tk.Tk, log_handler: UILogHandler):
        super().__init__(parent)
        self.log_handler = log_handler
        self.parent = parent
        self._is_autoscroll_enabled = True

        self.title("Trade Flow Log")
        self.geometry("800x600")

        self._setup_widgets()
        self._setup_styles()
        
        self._populate_history()
        self._check_queue_for_logs()

    def _setup_widgets(self) -> None:
        """Create and pack the Text widget and Scrollbar."""
        frame = ttk.Frame(self, padding=5)
        frame.pack(fill=tk.BOTH, expand=True)

        self.log_text = tk.Text(frame, wrap=tk.WORD, state=tk.DISABLED, bd=0, padx=5, pady=5)
        
        # 2025-07-22: Configure scrollbar and bind events
        self.scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=self.scrollbar.set)
        
        # Detect user scrolling to disable auto-scroll
        self.log_text.bind("<Button-4>", self._disable_autoscroll) # Linux scroll up
        self.log_text.bind("<Button-5>", self._disable_autoscroll) # Linux scroll down
        self.log_text.bind("<MouseWheel>", self._disable_autoscroll) # Windows/macOS scroll

        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def _setup_styles(self) -> None:
        """Configure color tags for different log levels."""
        self.log_text.tag_config("INFO", foreground="black")
        self.log_text.tag_config("DEBUG", foreground="gray")
        self.log_text.tag_config("WARNING", foreground="orange")
        self.log_text.tag_config("ERROR", foreground="red", font=font.Font(weight='bold'))
        self.log_text.tag_config("CRITICAL", foreground="red", font=font.Font(weight='bold', underline=True))

    def _populate_history(self) -> None:
        """Load the last 10,000 log entries from the deque into the window."""
        self.log_text.config(state=tk.NORMAL)
        for json_entry in self.log_handler.history:
            self._append_log_entry(json_entry)
        self.log_text.config(state=tk.DISABLED)
        self.log_text.see(tk.END) # Start scrolled to the bottom

    def _check_queue_for_logs(self) -> None:
        """Periodically check the queue for new log messages."""
        # 2025-07-22: Check if user has scrolled up
        scroll_pos = self.scrollbar.get()
        self._is_autoscroll_enabled = (scroll_pos[1] >= 1.0)

        try:
            while not self.log_handler.log_queue.empty():
                json_entry = self.log_handler.log_queue.get_nowait()
                self._append_log_entry(json_entry)
        except queue.Empty:
            pass
        
        # Schedule the next check
        self.parent.after(100, self._check_queue_for_logs)

    def _append_log_entry(self, json_entry: str) -> None:
        """Append a single log entry to the Text widget with appropriate styling."""
        try:
            log_data = json.loads(json_entry);
            level = log_data.get("level", "INFO");
            
            # 2025-07-23: Use the new conversational formatter
            transcript_entry = format_log_as_transcript(log_data);
            
            self.log_text.config(state=tk.NORMAL);
            self.log_text.insert(tk.END, transcript_entry + '\n', (level,));
            self.log_text.config(state=tk.DISABLED);

            if self._is_autoscroll_enabled:
                self.log_text.see(tk.END);
        except (json.JSONDecodeError, TypeError):
            # Fallback for malformed entries
            self.log_text.config(state=tk.NORMAL);
            self.log_text.insert(tk.END, json_entry + '\n\n', ("ERROR",));
            self.log_text.config(state=tk.DISABLED);

    def _disable_autoscroll(self, event: tk.Event) -> None:
        """Disable auto-scrolling when the user manually scrolls."""
        self._is_autoscroll_enabled = False


def setup_tradeflow_logger() -> UILogHandler:
    """
    Configures the 'tradeflow' logger with the custom UI handler.
    This should be called once when the application starts.
    
    Returns:
        The instance of the UILogHandler, which is needed by the UI window.
    """
    # 2025-07-22: Setup logging configuration
    handler = UILogHandler()
    tradeflow.setLevel(logging.INFO)
    
    # Prevent propagation to root logger to avoid duplicate console output
    tradeflow.propagate = False
    
    # Remove existing handlers to prevent duplication on re-runs
    if tradeflow.hasHandlers():
        tradeflow.handlers.clear()
        
    tradeflow.addHandler(handler)
    return handler


# --- Example Usage ---
if __name__ == "__main__":
    # This block demonstrates how to integrate the floating log into a simple app.
    
    # 1. Setup the main application window
    root = tk.Tk()
    root.title("Main Application")
    root.geometry("400x200")

    # 2. Configure the logger and get the handler instance
    ui_handler = setup_tradeflow_logger()
    
    log_window: Optional[FloatingLogWindow] = None

    def open_log_window():
        """Callback to open the floating log window."""
        global log_window
        if log_window is None or not log_window.winfo_exists():
            log_window = FloatingLogWindow(root, ui_handler)
        else:
            log_window.lift()

    def log_test_messages():
        """Callback to generate some test log messages."""
        tradeflow.info("entry_check", {"strategy": "S08", "product": "GBP", "live": True})
        tradeflow.warning("slippage_detected", {"trade_id": "xyz-123", "slippage_ticks": 5})
        
        def log_from_thread():
            import time
            time.sleep(1)
            tradeflow.info("background_task_complete", {"task_name": "price_fetch"})
            time.sleep(1)
            tradeflow.error("api_connection_failed", {"endpoint": "/price/gbp", "status": 503})

        threading.Thread(target=log_from_thread).start()

    # 3. Add buttons to the main window to control the log
    ttk.Button(root, text="Open Log", command=open_log_window).pack(pady=10)
    ttk.Button(root, text="Generate Test Logs", command=log_test_messages).pack(pady=10)

    # 4. Start the main application loop
    root.mainloop()

    # 5. Clean up the handler on exit
    ui_handler.close()
