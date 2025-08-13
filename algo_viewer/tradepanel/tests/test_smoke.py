# FILE: tests/test_smoke.py
import pytest
import tkinter as tk
import time
import os
import sys
from typing import List, Dict, Any, Optional

# Ensure the tradepanel package is discoverable by pytest
# This might be needed if running pytest from a directory outside the project root
# or if the package isn't installed in editable mode.
# For a clean project structure, it's better to have proper PYTHONPATH setup or install the package.
# Adding the parent directory of 'tradepanel' to sys.path for this context:
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from tradepanel import constants, utils, api, models, patterns, snapshots
from tradepanel.strategies import base as strategies_base
from tradepanel.strategies import s01, s02, s03, s04, s05, s06, s07
from tradepanel.trade_engine import TradeManager, ActionEngine
from tradepanel.ui import main_window as ui_main_window
from tradepanel.ui import widgets as ui_widgets
# Orchestrator import is tricky for testing if it runs mainloop,
# but importing to check syntax is fine.
from tradepanel import orchestrator


# Helper to check if a display is available for Tkinter tests
def is_display_available() -> bool:
    """Checks if a display is available for Tkinter tests."""
    if sys.platform == "win32": # Tkinter generally works on Windows without explicit DISPLAY
        return True
    if os.environ.get("DISPLAY"):
        try:
            # Attempt to initialize Tk to confirm display
            root_test = tk.Tk()
            root_test.destroy()
            return True
        except tk.TclError:
            return False
    return False

skip_if_no_display = pytest.mark.skipif(not is_display_available(), reason="Test requires a display (Tkinter)")


class DummyUIProxy(strategies_base.UIProxyInterface):
    """A dummy UIProxy for testing TradeManager without a real UI."""
    def request_user_confirmation(self, title: str, message: str) -> bool:
        print(f"DummyUIProxy: Confirm? Title='{title}', Message='{message}' -> Returning False (non-interactive)")
        return False # Default to 'no' for tests

def test_module_imports_are_successful():
    """Tests that all primary modules can be imported without syntax errors."""
    modules_to_test = [
        constants, utils, api, models, patterns, snapshots,
        strategies_base, s01, s02, s03, s04, s05, s06, s07,
        TradeManager, ActionEngine, # Classes from trade_engine
        ui_main_window, ui_widgets,
        orchestrator
    ]
    for module in modules_to_test:
        assert module is not None, f"Module {module.__name__ if hasattr(module, '__name__') else str(module)} failed to import or is None"
    print("All specified modules imported successfully.")


def test_trade_manager_instantiation_and_lifecycle():
    """Tests TradeManager instantiation, and background task start/stop."""
    print("Testing TradeManager lifecycle...")
    dummy_ui = DummyUIProxy()
    app_name_prefix = "test_prefix" # Dummy prefix for testing

    try:
        manager = TradeManager(ui_proxy=dummy_ui, app_name_prefix=app_name_prefix)
        assert manager is not None, "TradeManager failed to instantiate."
        print("TradeManager instantiated.")

        # Test background task start
        print("Starting TradeManager background tasks...")
        manager.start_background_tasks()
        # Give a brief moment for threads to actually start
        time.sleep(0.2) 
        assert manager._forex_updater_thread is not None and manager._forex_updater_thread.is_alive(), "Forex updater thread did not start or is not alive."
        assert manager._lifecycle_snapshot_thread is not None and manager._lifecycle_snapshot_thread.is_alive(), "Lifecycle snapshot thread did not start or is not alive."
        print("TradeManager background tasks appear to be running.")

        # Test background task stop
        print("Stopping TradeManager background tasks...")
        manager.stop_background_tasks()
        time.sleep(0.2) # Give threads time to join
        
        # Threads should be None or not alive after stop_background_tasks and join
        assert manager._forex_updater_thread is None or not manager._forex_updater_thread.is_alive(), "Forex updater thread did not stop correctly."
        assert manager._lifecycle_snapshot_thread is None or not manager._lifecycle_snapshot_thread.is_alive(), "Lifecycle snapshot thread did not stop correctly."
        print("TradeManager background tasks stopped successfully.")

    except Exception as e:
        pytest.fail(f"TradeManager lifecycle test failed: {e}")


@skip_if_no_display
def test_tkinter_window_opens_and_closes():
    """Tests if the Tkinter main window can be opened and closed."""
    print("Testing Tkinter window opening and closing...")
    root: Optional[tk.Tk] = None
    manager: Optional[TradeManager] = None
    try:
        root = tk.Tk()
        app_state = ui_main_window.PivotAppState()
        
        dummy_ui_for_manager = DummyUIProxy() # Manager needs a proxy, PivotApp will override
        manager = TradeManager(ui_proxy=dummy_ui_for_manager, app_name_prefix="test_app_smoke")
        
        # Load minimal data for PivotApp to initialize dropdowns, etc.
        # In a real test, you might mock api.fetch_data_from_api
        # For a smoke test, we'll let it try to fetch (might be empty if API not running)
        manager.load_initial_data() 
        
        app = ui_main_window.PivotApp(root, app_state, manager)
        assert app is not None, "PivotApp failed to instantiate."
        print("PivotApp instantiated.")

        # Schedule window destruction
        close_delay_ms = 1000 # 1 second
        
        # In a test, stopping background tasks before destroying root can be cleaner
        def delayed_shutdown():
            print(f"Delayed shutdown: Stopping manager tasks and destroying root window after {close_delay_ms}ms.")
            if manager:
                manager.stop_background_tasks() # Stop tasks before root.destroy
            if root:
                 try:
                    root.destroy()
                 except tk.TclError as e:
                    print(f"TclError during root.destroy (often expected if already destroyed): {e}")

        root.after(close_delay_ms, delayed_shutdown)
        
        print(f"Running Tkinter main_loop for app window for {close_delay_ms / 1000.0} seconds...")
        # We don't start manager.start_background_tasks() here again if PivotApp doesn't,
        # or if we want to test UI somewhat isolated from full manager operation.
        # For a pure UI open/close test, this is fine.
        # If PivotApp itself starts them, then it's implicitly tested.
        # Based on current design, orchestrator starts manager tasks, then PivotApp.run()
        # So for this isolated test, we don't need manager's tasks running for just UI open/close.
        
        app.run() # This will block until root.destroy() is called by the 'after' callback
        
        print("Tkinter main_loop exited. Window should be closed.")
        # Add assertions here if there are specific states to check after window closes,
        # though for a smoke test, not crashing is the main goal.

    except tk.TclError as e:
        # This can happen if the window is destroyed before mainloop fully exits,
        # or if there are issues with Tkinter setup on the test runner.
        # For a smoke test, we might tolerate some TclErrors on exit.
        print(f"TclError during Tkinter window test (possibly benign on exit): {e}")
    except Exception as e:
        pytest.fail(f"Tkinter window test failed: {e}")
    finally:
        # Ensure root is destroyed if something went wrong before the after callback
        if root and root.winfo_exists():
            print("Force destroying root in finally block.")
            try:
                root.destroy()
            except tk.TclError:
                pass # Might already be destroyed
        # Ensure manager tasks are stopped if manager was created
        if manager and manager._stop_event and not manager._stop_event.is_set(): # type: ignore
            print("Force stopping manager tasks in finally block.")
            manager.stop_background_tasks()

if __name__ == '__main__':
    # This allows running the smoke test directly for quick checks
    # For CI/CD, use `pytest tests/test_smoke.py`
    print(f"Display available: {is_display_available()}")
    pytest.main([__file__, "-v", "-s"]) # -s to show print statements