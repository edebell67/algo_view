import os
import subprocess
import logging
import time
import sys

# --- Configuration ---
STRATEGY_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(STRATEGY_DIR, "logs")
RUNNER_LOG_FILE = os.path.join(LOGS_DIR, "sim_strategy_runner.log")
POLL_INTERVAL_SEC = 30 # How often to check on running processes

# Ensure logs directory exists
os.makedirs(LOGS_DIR, exist_ok=True)

# --- Setup Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(RUNNER_LOG_FILE),
        logging.StreamHandler()
    ]
)

def main():
    logging.info("Starting strategy runner...")
    running_processes = {}
    strategy_log_files = {} # To store file handles for strategy logs

    # Get list of simulation files
    sim_files = [f for f in os.listdir(STRATEGY_DIR) if f.endswith("_sim.py") and f != os.path.basename(__file__)]
    
    # Start all simulation files in separate instances
    for filename in sim_files:
        strategy_path = os.path.join(STRATEGY_DIR, filename)
        strategy_name = os.path.splitext(filename)[0]
        strategy_log_path = os.path.join(LOGS_DIR, f"{strategy_name}.log")
        
        try:
            # Open log file for this strategy
            log_file_handle = open(strategy_log_path, 'w')
            strategy_log_files[strategy_name] = log_file_handle

            # Start each simulation in its own separate process, redirecting output to its log file
            process = subprocess.Popen([sys.executable, strategy_path], 
                                       cwd=STRATEGY_DIR, 
                                       stdout=log_file_handle, 
                                       stderr=log_file_handle, 
                                       text=True)
            running_processes[strategy_name] = process
            logging.info(f"Strategy '{strategy_name}' started with PID: {process.pid}. Output redirected to {strategy_log_path}")
        except Exception as e:
            logging.error(f"Failed to start strategy '{strategy_name}': {e}")
            # Close log file handle if opening failed
            if strategy_name in strategy_log_files:
                strategy_log_files[strategy_name].close()
                del strategy_log_files[strategy_name]

    # Monitor running processes
    while True:
        logging.info("--- Checking strategies ---")
        for strategy_name, process in list(running_processes.items()): # Use list() to allow modification during iteration
            if process.poll() is not None:
                # Process has terminated
                logging.warning(f"Strategy '{strategy_name}' terminated with exit code {process.poll()}.")
                
                # Close the old log file handle
                if strategy_name in strategy_log_files:
                    strategy_log_files[strategy_name].close()
                    del strategy_log_files[strategy_name]

                # Restart the process
                strategy_path = os.path.join(STRATEGY_DIR, strategy_name + ".py")
                strategy_log_path = os.path.join(LOGS_DIR, f"{strategy_name}.log")
                try:
                    # Open new log file for this strategy
                    log_file_handle = open(strategy_log_path, 'w')
                    strategy_log_files[strategy_name] = log_file_handle

                    new_process = subprocess.Popen([sys.executable, strategy_path], 
                                                   cwd=STRATEGY_DIR, 
                                                   stdout=log_file_handle, 
                                                   stderr=log_file_handle, 
                                                   text=True)
                    running_processes[strategy_name] = new_process
                    logging.info(f"Strategy '{strategy_name}' restarted with PID: {new_process.pid}. Output redirected to {strategy_log_path}")
                except Exception as e:
                    logging.error(f"Failed to restart strategy '{strategy_name}': {e}")
                    # Close log file handle if opening failed
                    if strategy_name in strategy_log_files:
                        strategy_log_files[strategy_name].close()
                        del strategy_log_files[strategy_name]
            else:
                logging.info(f"Strategy '{strategy_name}' is running (PID: {process.pid}).")

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    main()
