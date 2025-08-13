Of course. Updating the documentation is a critical final step to reflect the significant architectural changes we've made.

Based on the readme_v02.md you provided and all the work completed in Phase 1 and Phase 2, here is the updated readme_v03.md. It documents the new dynamic UI, the powerful application spawning capabilities, the new command-line interface, and the refactored project structure.

--- START OF FILE readme_v03.md ---

TradePanel Application (v0.3)
Overview

TradePanel is a Python application designed for monitoring financial market data and executing trades based on predefined strategies. It features a Tkinter-based user interface for real-time data visualization, trade management, and strategy configuration.

This version introduces two major architectural improvements:

Dynamic Multi-Product UI: The main trade panel is no longer hardcoded to a single product. It can now display data and execute trades for any product selected from the dropdown menu (e.g., EUR, AUD, GBP).

Application Spawning & Headless Mode: A running GUI instance can now programmatically launch new, independent instances of the application. These can be either additional GUI windows or "headless" instances that run in the background without a user interface, controlled entirely by a new command-line interface.

The application interacts with a backend API to fetch market data and trade information, and includes a flexible strategy engine for automated trading decisions. Strategies can also define specific trading restrictions, such as "BUY_ONLY" mode.

Project Structure and Module Descriptions
tradepanel/ (Main Application Package)

__init__.py: Marks the tradepanel directory as a Python package.

constants.py: Central repository for all global constants (API URLs, UI defaults, etc.).

utils.py: Contains generic, non-domain-specific utility functions (e.g., formatting, parsing).

api.py: Handles all communication with external HTTP APIs for fetching and posting data.

models.py: Defines the application's data structures (TypedDict, dataclasses) for trades, snapshots, and other core entities. The TradeHistoryLogEntry model was updated to include a product field to enable per-product history filtering.

patterns.py: Contains the PatternAnalyzer class for detecting market patterns from historical data.

snapshots.py: Houses the DataSnapshots class for creating and managing periodic summaries of trading data.

trade_engine.py: The core of the trading logic. The TradeManager class is responsible for:

Managing the state of all active trades for any product.

Tracking Profit & Loss on a per-product basis using dictionary structures.

Executing buy, sell, and close orders (manual and automated).

Implementing stop-loss and profit-target logic.

Managing and enforcing trade restrictions (e.g., "BUY_ONLY").

Instantiating and running the selected trading strategy.

It also includes the ActionEngine for generating textual advice.

main.py (New): The new primary entry point for the application.

Uses Python's argparse to handle a powerful command-line interface (CLI).

Parses arguments like --mode, --product, and --strategy to determine how the application should start.

Responsible for launching the application in either full GUI mode or headless mode.

logging.conf: A standard Python logging configuration file defining loggers, handlers, and formats.

tradepanel/strategies/ (Strategies Sub-Package)

base.py: Defines the BaseStrategy abstract class, strategy interfaces, and the StrategyRegistry. Strategies can define a trade_restriction attribute (e.g., "BUY_ONLY") to limit trade types when active.

s01.py, s012.py, etc.: Each file implements a specific trading strategy inheriting from BaseStrategy. They contain unique logic in their evaluate method and can define their own trade restrictions.

tradepanel/ui/ (User Interface Sub-Package)

widgets.py: Contains reusable custom Tkinter widgets used to build the main application window.

main_window.py: Defines the main application window class, PivotApp.

The right-hand trade panel is now a fully dynamic Product Panel. Its titles, active trade list, P&L calculations, and trade history are all updated to reflect the product currently selected in the main dropdown.

Contains the logic and UI (a "Launch Instance" button and dialog) to spawn new application instances.

Constructs and executes command-line instructions using subprocess.Popen to launch these new instances in either GUI or headless mode.

Acts as a UIProxy for strategies needing user confirmation.

tests/ (Test Package)

test_smoke.py: A Pytest file containing basic smoke tests to verify that modules can be imported and core classes can be instantiated.

Running the Application

The application should be started using a launcher script located in the parent directory of the tradepanel package (e.g., /algo_viewer/run.py). You must run the command from that parent directory.

Standard GUI Launch:

python run.py


Launch GUI for a Specific Product:

python run.py --product EUR
IGNORE_WHEN_COPYING_START
content_copy
download
Use code with caution.
Bash
IGNORE_WHEN_COPYING_END

Launch in Headless Mode:
Headless mode requires specifying both a product and a strategy.

python run.py --mode headless --product AUD --strategy "Strategy 05"
IGNORE_WHEN_COPYING_START
content_copy
download
Use code with caution.
Bash
IGNORE_WHEN_COPYING_END

Launch with a Custom Name (for easier log identification):

python run.py --mode headless --product GBP --strategy "Strategy 01" --app-name-prefix "GBP_S01_BOT"
IGNORE_WHEN_COPYING_START
content_copy
download
Use code with caution.
Bash
IGNORE_WHEN_COPYING_END
Simulation Mode

Simulation mode is now controlled by the --simulation command-line flag. This is simpler and more explicit than using environment variables.

To run any command in simulation mode, add the --simulation flag.

Example (GUI in Sim Mode):

python run.py --simulation
IGNORE_WHEN_COPYING_START
content_copy
download
Use code with caution.
Bash
IGNORE_WHEN_COPYING_END

Example (Headless in Sim Mode):

python run.py --mode headless --product EUR --strategy "Strategy 02" --simulation
IGNORE_WHEN_COPYING_START
content_copy
download
Use code with caution.
Bash
IGNORE_WHEN_COPYING_END
Running Tests

Tests can be run using Pytest:

pytest
IGNORE_WHEN_COPYING_START
content_copy
download
Use code with caution.
Bash
IGNORE_WHEN_COPYING_END