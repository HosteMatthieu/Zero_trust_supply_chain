import subprocess
import psutil
import time
import shutil

class Colors:
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    RESET = '\033[0m'


def is_mosquitto_running():
    """
    Checks if the Mosquitto MQTT broker process is currently running.

    Iterates through all running processes and returns True if a process
    with the name 'mosquitto.exe' is found (case-insensitive), otherwise returns False.

    Returns:
        bool: True if Mosquitto is running, False otherwise.
    """
    for proc in psutil.process_iter(['pid', 'name']):
        if proc.info['name'] and 'mosquitto.exe' in proc.info['name'].lower():
            return True
    return False

def start_mosquitto():
    """
    Starts the Mosquitto MQTT broker if it is not already running.
    This function checks whether the Mosquitto broker is currently running using the `is_mosquitto_running()` function.
    If the broker is not running, it attempts to start it using the specified executable and configuration file paths.
    Standard output and error streams are suppressed. Handles cases where the Mosquitto executable is not found or
    other exceptions occur during startup, printing error messages accordingly.
    Raises:
        FileNotFoundError: If the Mosquitto executable is not found at the specified path.
        Exception: For any other errors encountered while starting Mosquitto.
    """
    if not is_mosquitto_running():
        mosquitto_path = shutil.which("mosquitto")

        try:
            subprocess.Popen(
                [mosquitto_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            time.sleep(1)  # Give the broker time to start
        except FileNotFoundError:
            print(f"{Colors.RED}[-] Error: Mosquitto not found at the specified path.{Colors.RESET}")
        except Exception as e:
            print(f"{Colors.RED}[-] Error while starting Mosquitto: {e}{Colors.RESET}")