import subprocess
import os
import sys
import time

api_path = os.path.expanduser("~/Bureau/Project/API")
blockchain_path = os.path.expanduser("~/Bureau/Project/blockchain")
server_path = os.path.expanduser("~/Bureau/Project/Server")

api_log = open("api_output.log", "w")
blockchain_log = open("blockchain_output.log", "w")

# Launch the API
api_process = subprocess.Popen(
    ["python3", "-m", "uvicorn", "api:app", "--reload"],
    cwd=api_path,
    stdout=api_log,
    stderr=subprocess.STDOUT
)

blockchain_process = subprocess.Popen(
    ["python3", "blockchain.py"],
    cwd=blockchain_path,
    stdout=blockchain_log,
    stderr=subprocess.STDOUT
)


print("Queue API server launched at http://127.0.0.1:8000")
print("Blockchain server launched at http://127.0.0.1:5000")
time.sleep(5)  # Wait for the API server to start

def cleanup_and_exit():
    print("\n[!] Cleaning up: stopping API and Blockchain servers...")
    api_process.terminate()
    blockchain_process.terminate()
    api_process.wait()
    blockchain_process.wait()
    api_log.close()
    blockchain_log.close()
    sys.exit(0)

try:
    os.chdir(server_path)
    os.system("python3 server.py")
except KeyboardInterrupt:
    cleanup_and_exit()
except Exception as e:
    print(f"Unexpected error: {e}")
    cleanup_and_exit()
finally:
    cleanup_and_exit()
