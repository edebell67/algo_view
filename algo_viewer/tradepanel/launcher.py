# FILE: tradepanel/launcher.py

import subprocess
import sys
import os
import logging
from typing import bool

# Get a logger for this module's activities
logger = logging.getLogger(__name__)

def launch_new_instance(config_file_path: str, headless: bool = False) -> bool:
    """
    Launches a new, independent instance of the TradePanel application.

    This function uses an environment variable (TRADE_PANEL_CONFIG_OVERRIDE)
    to tell the new instance which configuration file to load.

    Args:
        config_file_path: The absolute or relative path to the JSON config file.
        headless: If True, runs the headless script. If False, runs the UI orchestrator.

    Returns:
        True if the process was launched successfully, False otherwise.
    """
    # Create a copy of the parent process's environment variables
    env = os.environ.copy()

    # Set the special environment variable for the child process to read
    env['TRADE_PANEL_CONFIG_OVERRIDE'] = os.path.abspath(config_file_path)

    # Determine which script to run based on the headless flag
    if headless:
        # NOTE: This assumes you will have a 'run_headless.py' in your project root.
        # We will create this later.
        command = [sys.executable, "run_headless.py"]
        log_msg = f"Spawning HEADLESS instance with config: {config_file_path}"
    else:
        # This command runs the UI version of the application
        command = [sys.executable, "-m", "tradepanel.orchestrator"]
        log_msg = f"Spawning VISIBLE instance with config: {config_file_path}"

    try:
        logger.info(log_msg)
        # Use subprocess.Popen to launch the new process without blocking the current one
        subprocess.Popen(command, env=env)
        return True
    except FileNotFoundError:
        logger.error(f"Launch ERROR: Could not find the script to run. Command: {command}")
        return False
    except Exception as e:
        logger.error(f"Launch ERROR: An unexpected error occurred. Command: {command}", exc_info=True)
        return False