This directory contains the source code for **TradePanel**, a Python-based financial trading application. It features a Tkinter UI for real-time data monitoring and manual trading, alongside a powerful engine for executing automated, strategy-driven trades. The application can also run in a "headless" mode without a UI and can spawn new instances of itself programmatically.

Here is a summary of the key modules:

*   **Entry Points (`main.py`, `orchestrator.py`)**: `main.py` is the primary, modern entry point, using `argparse` to handle a rich command-line interface. It can launch the application in either full GUI or headless mode. `orchestrator.py` is an older entry point for launching the GUI.

*   **Core Engine (`trade_engine.py`)**: This is the heart of the application. The `TradeManager` class manages the lifecycle of all trades, calculates P&L, executes orders, handles risk management (stop-loss/profit-target), and runs background tasks. It now includes a feature to **auto-launch new instances** based on P&L thresholds. Additionally, it incorporates logic for a **daily trading target**, which, when achieved, can prevent further 'C' trade generation.

*   **API & Data (`api.py`, `models.py`)**:
    *   `api.py`: The `APIClient` class handles all communication with the backend REST API. It differentiates between live and simulation environments and includes logic to **calculate synthetic prices** for spread (`_s`) and combo (`_c`) instruments (e.g., `gbpeur_s`). It also now supports fetching a **daily trading target** from a dedicated API endpoint.
    *   `models.py`: Defines the application's data structures (using `TypedDict`) for core entities like trades, snapshots, and lifecycle events, ensuring type safety.

*   **Strategies (`strategies/`)**: This sub-package contains the various trading algorithms.
    *   `base.py`: Defines the `BaseStrategy` abstract class that all other strategies inherit from and includes the central `StrategyRegistry` for dynamic discovery.
    *   `s0*.py`: Each file implements a unique trading strategy. The suite includes a wide range of logic, from simple always-buy/sell (`s00b`, `s00s`), to balancing (`s00bs`), ratio/imbalance-based (`s01`-`s08`), and pattern-based (`s09`, V-shape recovery) strategies. **`Strategy00BS` has been enhanced** to allow opening additional trades based on user-defined conditions (e.g., net return of 'C' trades or total 'BNC'/'SNC' trades) and a configurable "Max Added Trade Qty", while respecting directional bias.

*   **Autonomous Agents (`agents.py`, `configs/`)**: The system supports autonomous agents that can control the UI. `agents.py` defines the agent structure. `Agent-0001`, configured via `agent_0001.json`, is an implementation that automatically pauses trading or adjusts strategies based on the balance of open buy and sell trades.

*   **User Interface (`ui/`)**: This sub-package contains all the GUI components built with Tkinter.
    *   `main_window.py`: Defines the main application window (`PivotApp`) and its state (`PivotAppState`). It is responsible for all data visualization and user interaction, including a dialog to configure and spawn new application instances. The P&L summary panel now **filters to show only closed 'C' trades opened on the current trading date**. New UI elements have been added to support the **daily trading target feature** (P&L type selection and status display) and the **`Strategy00BS` enhancements** (additional trade condition and quantity settings).
    *   `widgets.py`: Contains reusable UI components like data display panels and drill-down windows.

*   **Analysis (`patterns.py`, `snapshots.py`)**: The `DataSnapshots` class captures periodic summaries of market data, which are then fed to the `PatternAnalyzer` to detect trends and anomalies.

*   **Configuration & Utilities**: 
    *   `constants.py`: A central file for all application-wide constants.
    *   `utils.py`: Contains helper functions for formatting, parsing, and other common tasks.
    *   `logging.conf`: Configures the application's logging behavior.
    *   `launcher.py`: Provides a utility to programmatically launch new instances of the application.

*   **Documentation & Tests**: 
    *   `readme_v03.md`: The main documentation explaining the project structure, features, and how to run it via the command line.
    *   `tests/test_smoke.py`: Includes basic tests to ensure the application's modules can be imported and key components can be initialized.
