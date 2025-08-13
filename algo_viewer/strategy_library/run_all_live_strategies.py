import os
import subprocess
import logging
import time

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(STRATEGY_DIR, "logs", "live_strategy_runner.log")
POLL_INTERVAL_SEC = 30 # How often to check on running processes

# --- Setup Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)

def main():
    logging.info("Starting strategy runner...")
    running_processes = {}

    while True:
        logging.info("--- Checking strategies ---")
        for filename in os.listdir(STRATEGY_DIR):
            # 2025-08-12: Updated file filtering to specifically look for '_live' strategies.
            # NEXT_VERSION_NUMBER
            if "_str_" in filename and "_live" in filename and filename.endswith(".py") and filename != os.path.basename(__file__):
                strategy_path = os.path.join(STRATEGY_DIR, filename)
                strategy_name = os.path.splitext(filename)[0]

                if strategy_name not in running_processes or running_processes[strategy_name].poll() is not None:
                    # Process is not running or has terminated, restart it
                    if strategy_name in running_processes and running_processes[strategy_name].poll() is not None:
                        logging.warning(f"Strategy '{strategy_name}' terminated with exit code {running_processes[strategy_name].poll()}. Restarting...")
                    else:
                        logging.info(f"Starting strategy '{strategy_name}'...")

                    try:
                        # Use sys.executable to ensure the correct Python interpreter is used
                        # 2025-08-12: Redirecting stdout/stderr to DEVNULL for true background operation.
                        # This prevents potential blocking issues if child processes produce large output.
                        # NEXT_VERSION_NUMBER
                        process = subprocess.Popen(["python", strategy_path], 
                                                   cwd=STRATEGY_DIR, 
                                                   stdout=subprocess.DEVNULL, 
                                                   stderr=subprocess.DEVNULL)
                        running_processes[strategy_name] = process
                        logging.info(f"Strategy '{strategy_name}' started with PID: {process.pid}")
                    except Exception as e:
                        logging.error(f"Failed to start strategy '{strategy_name}': {e}")
                else:
                    logging.info(f"Strategy '{strategy_name}' is already running (PID: {running_processes[strategy_name].pid}).")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    main()
