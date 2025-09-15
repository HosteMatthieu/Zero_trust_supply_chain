import socket
import threading
import time
import os
import json
from HMAC import verify_hmac
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import rsa
import requests
import paho.mqtt.client as mqtt
from launch_mosquitto import start_mosquitto
import datetime
import base64
from HSM import decrypt_data, encrypt_data_AES


# ================================================================================================================================================
# ============================================================ General Configuration =============================================================
# ================================================================================================================================================
if os.name == 'nt':
    os.system('')


class Colors:
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    RESET = '\033[0m'


# ================================================================================================================================================
# ============================================================= Server Configuration =============================================================
# ================================================================================================================================================
host = "0.0.0.0"
port = 9999
start_time = time.time()
connected_clients = set()
clients_lock = threading.Lock()
server_id= "server1"


# ================================================================================================================================================
# ============================================================== MQTT Configuration ==============================================================
# ================================================================================================================================================
start_mosquitto()

mqtt_broker = "localhost"
mqtt_port = 1883
mqtt_topic_request = "sensors/request"

mqtt_client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
mqtt_client.connect("localhost", 1883, 60)
mqtt_client.loop_start()


# ================================================================================================================================================
# ================================================================ Key management ================================================================
# ================================================================================================================================================
def generate_and_store_daily_key_pair():
    """
    Generates and stores a daily RSA key pair in a PEM file, or loads it if it already exists.
    The function creates a directory named 'KEY' if it does not exist. It generates a new RSA private and public key pair for the current date and saves them in a PEM file named 'server_keys_<YYYY-MM-DD>.pem' inside the 'KEY' directory. If the key file for the current date already exists, it loads the existing keys from the file.
    Returns:
        tuple: A tuple containing the loaded or newly generated private key and public key objects.
    Raises:
        Any exceptions raised by the cryptography library during key generation or loading.
    """
    key_dir = "KEY"
    os.makedirs(key_dir, exist_ok=True)

    today = datetime.datetime.now().strftime("%Y-%m-%d")
    key_file_path = os.path.join(key_dir, f"server_keys_{today}.pem")

    if not os.path.exists(key_file_path):
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()

        private_bytes = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )

        public_bytes = public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

        with open(key_file_path, "wb") as f:
            f.write(private_bytes)
            f.write(public_bytes)

    with open(key_file_path, "rb") as f:
        key_data = f.read()

    private_key = serialization.load_pem_private_key(key_data, password=None)
    public_key = private_key.public_key()

    return private_key, public_key

private_key, public_key = generate_and_store_daily_key_pair()


# ================================================================================================================================================
# ============================================================== Command management ==============================================================
# ================================================================================================================================================
def cmd_clients():
    """
    Returns a string listing all currently connected clients.

    Acquires the clients_lock to ensure thread-safe access to the connected_clients list.
    If no clients are connected, returns a message indicating so.
    Otherwise, returns a formatted string with each client's IP and port on a new line.

    Returns:
        str: A message listing connected clients or indicating that no clients are connected.
    """
    with clients_lock:
        if not connected_clients:
            return "No clients connected"
        return "Connected clients:\n" + "\n".join(f"{ip}:{port}" for ip, port in connected_clients)


def cmd_get_data():
    """
    Prompts the user to enter the type of operation, publishes the input as a message to a specified MQTT topic,
    and returns a formatted status message.

    Returns:
        str: A message indicating that the request has been published to the MQTT topic.
    """
    action = input("Enter the type of operation: ").strip().lower()
    mqtt_client.publish(mqtt_topic_request, action)
    return f"{Colors.GREEN}[+] MQTT: Request '{action}' published on topic '{mqtt_topic_request}'{Colors.RESET}"


def format_uptime(seconds):
    """
    Converts a duration from seconds into a formatted string in the format 'HHh:MMm:SSs'.

    Args:
        seconds (int): The total number of seconds to format.

    Returns:
        str: The formatted time string representing hours, minutes, and seconds.
    """
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hours:02}h:{minutes:02}m:{secs:02}s"


COMMANDS = {
    "CLIENT": cmd_clients,
    "TIME": lambda: f"Server has been running for {format_uptime(int(time.time() - start_time))}",
    "GET_DATA": cmd_get_data,
    "COMMAND": lambda: "\n".join(f"{cmd} - {desc}" for cmd, desc in COMMAND_DESCRIPTIONS.items())
}


COMMAND_DESCRIPTIONS = {
    "CLIENT": "Show list of currently connected clients",
    "TIME": "Show how long the server has been running",
    "GET_DATA": "Pick up data from sensors",
    "COMMAND": "List all available commands",
    "STOP": "Stop the server"
}


# ================================================================================================================================================
# ==================================================================== CLIENT ====================================================================
# ================================================================================================================================================
def client_handler(client_sock, client_addr):
    """
    Handles communication with a connected client.
    Upon connection, sends the server's public key to the client. Then, enters a loop to receive and process messages from the client.
    Messages are expected to be JSON objects, delimited by newline characters. The function supports two main types of messages:
    - "copy" state messages, which are prioritized and processed with HMAC verification.
    - Normal alert messages, also processed with HMAC verification.
    For each message:
    - Verifies the HMAC to ensure message integrity.
    - If valid, prepares and sends the data to an external API.
    - Sends an appropriate response back to the client indicating success or HMAC mismatch.
    - Logs all relevant events and errors to the console with colored output.
    Handles client disconnection and ensures the client is removed from the set of connected clients.
    Args:
        client_sock (socket.socket): The socket object for the connected client.
        client_addr (tuple): The (IP, port) tuple of the connected client.
    Raises:
        None. All exceptions are handled internally.
    """
    ip, port = client_addr
    with clients_lock:
        connected_clients.add(client_addr)
    print(f"{Colors.GREEN}[+] Client connected: {ip}:{port}{Colors.RESET}")

    public_key_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode('utf-8')

    initial_message = {
        "type": "public_key",
        "server_id": server_id,
        "public_key": public_key_pem
    }

    try:
        client_sock.sendall((json.dumps(initial_message) + "\n").encode('utf-8'))
        print(f"{Colors.YELLOW}[>] Sent public key to {ip}:{port}{Colors.RESET}\n")
    except Exception as e:
        print(f"{Colors.RED}[✗] Failed to send public key to {ip}:{port}: {e}{Colors.RESET}")

    try:
        buffer = ""
        while True:
            data = client_sock.recv(4096)
            if not data:
                break
            buffer += data.decode('utf-8')

            while '\n' in buffer:
                line, buffer = buffer.split('\n', 1)
                message = line.strip()
                if not message:
                    continue

            try:
                data = json.loads(message)

                if "nonce" in data and "encrypted data" in data and "hmac" in data and "encoding_key" in data:
                    hmac_received = data["hmac"]
                    nonce = data["nonce"]
                    encrypted_data = data["encrypted data"]
                    encoding_key = data["encoding_key"]
                    type = data.get("type", "undefined")
                    timestamp = data.get("timestamp", "")

                    nonce_bytes = bytes.fromhex(nonce)
                    encrypted_data_bytes = bytes.fromhex(encrypted_data)
                    encoding_key_bytes = base64.b64decode(encoding_key)

                    if data.get("state") == "copy":
                        print(f"{Colors.BLUE}[<] Copy received from {ip}:{port}:{Colors.RESET}")
                        print(json.dumps(data, indent=2))

                        if verify_hmac(nonce_bytes, encrypted_data_bytes, encoding_key_bytes, hmac_received):
                            response = {
                                "status": "OK",
                                "message": "Valid HMAC - Copy accepted",
                                "timestamp": timestamp
                            }
                            print(f"{Colors.GREEN}[✓] Valid HMAC from {ip}:{port}{Colors.RESET}")
                            print(f"{Colors.GREEN}[✓] {type.upper()} RECORDED IN THE SERVER{Colors.RESET}")
                            print(f"{Colors.YELLOW}[!] Preparing {type} for API{Colors.RESET}")
                            data_api=prepare_data_api(data)
                            print(f"{Colors.GREEN}[+] {type} ready for API{Colors.RESET}")
                            print(json.dumps(data_api, indent=2))
                            print(f"{Colors.GREEN}[>] {type} sent to API{Colors.RESET}")
                            send_to_api(data_api)
                        else:
                            response = {
                                "status": "ERROR",
                                "message": "HMAC mismatch",
                                "timestamp": timestamp
                            }
                            print(f"{Colors.RED}[✗] HMAC mismatch for copy from {ip}:{port}{Colors.RESET}")
                            print(f"{Colors.RED}[✗] {type.upper()} CAN'T BE RECORDED{Colors.RESET}\n")


                        client_sock.sendall((json.dumps(response) + "\n").encode('utf-8'))

                    else:
                        print(f"{Colors.BLUE}[<] {type} received from {ip}:{port}:{Colors.RESET}")
                        print(json.dumps(data, indent=2))

                        if verify_hmac(nonce_bytes, encrypted_data_bytes, encoding_key_bytes, hmac_received):
                            response = {
                                "status": "OK",
                                "message": "Valid HMAC",
                                "timestamp": timestamp
                            }
                            print(f"{Colors.GREEN}[✓] Valid HMAC from {ip}:{port}{Colors.RESET}")
                            print(f"{Colors.GREEN}[✓] {type.upper()} RECORDED IN THE SERVER{Colors.RESET}")
                            print(f"{Colors.YELLOW}[!] Preparing {type} for API{Colors.RESET}")
                            data_api=prepare_data_api(data)
                            print(f"{Colors.GREEN}[+] {type} ready for API{Colors.RESET}")
                            print(json.dumps(data_api, indent=2))
                            print(f"{Colors.GREEN}[>] {type} sent to API{Colors.RESET}")
                            send_to_api(data_api)
                        else:
                            response = {
                                "status": "ERROR",
                                "message": "HMAC mismatch",
                                "timestamp": timestamp
                            }
                            print(f"{Colors.RED}[✗] HMAC mismatch from {ip}:{port}{Colors.RESET}")
                            print(f"{Colors.RED}[✗] {type.upper()} CAN'T BE RECORDED, COPY WILL BE SENT{Colors.RESET}")

                        client_sock.sendall((json.dumps(response) + "\n").encode('utf-8'))

                else:
                    print(f"{Colors.BLUE}[<] {type} received from {ip}:{port}:{Colors.RESET}")
                    print(json.dumps(data, indent=2))
                    print("\n")

            except json.JSONDecodeError:
                print(f"{Colors.BLUE}[<] Message from {ip}:{port}: {message}{Colors.RESET}\n")

    except ConnectionResetError:
        pass
    finally:
        with clients_lock:
            connected_clients.discard(client_addr)
        client_sock.close()
        print(f"{Colors.RED}[-] Client disconnected: {ip}:{port}{Colors.RESET}\n")


# ================================================================================================================================================
# ==================================================================== SERVER ====================================================================
# ================================================================================================================================================
def start_server():
    """
    Starts a TCP server that listens for incoming client connections on the specified host and port.
    The server socket is created and bound to the given host and port, then set to listen for connections.
    A background thread is started to accept incoming client connections. For each client, a new thread is
    spawned to handle the client using the `client_handler` function.
    Returns:
        socket.socket: The server socket object.
    Notes:
        - The function prints a message indicating the server has started.
        - The server runs in the background using daemon threads.
        - The `host`, `port`, `Colors`, and `client_handler` must be defined elsewhere in the code.
    """
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.bind((host, port))
    server_sock.listen()
    print(f"{Colors.YELLOW}[!] TCP SERVER STARTED ON {host}:{port} (type 'COMMAND' to see all commands){Colors.RESET}\n")

    def accept_clients():
        while True:
            try:
                client_sock, client_addr = server_sock.accept()
                thread = threading.Thread(target=client_handler, args=(client_sock, client_addr), daemon=True)
                thread.start()
            except OSError:
                break

    accept_thread = threading.Thread(target=accept_clients, daemon=True)
    accept_thread.start()
    return server_sock

# ================================================================================================================================================
# ===================================================================== API ======================================================================
# ================================================================================================================================================
def get_api_public_key():
    try:
        response = requests.get("http://127.0.0.1:8000/public_key_pem")
        response.raise_for_status()
        public_key = serialization.load_pem_public_key(response.content)
        return public_key
    except Exception as e:
        print(f"{Colors.RED}[✗] Failed to retrieve API public key: {e}{Colors.RESET}\n")
        return None


def prepare_data_api(data):
    """
    Prepares and processes encrypted data for API transmission.
    This function performs the following steps:
    1. Extracts and decodes encrypted data and associated cryptographic parameters from the input dictionary.
    2. Decrypts the incoming data using the server's private key.
    3. Re-encrypts the decrypted data using the API's public key.
    4. Constructs a JSON-compatible dictionary containing the re-encrypted data, nonce, encoding key, and metadata.
    5. Computes a SHA-256 hash over the encrypted data, nonce, and encoding key, and signs it with the server's private key.
    6. Attaches the server's public key and the generated signature to the output.
    7. Saves a backup of the processed data.
    Args:
        data (dict): A dictionary containing the following keys:
            - "type" (str): The type of the data (optional, defaults to "undefined").
            - "timestamp" (str/int): The timestamp associated with the data.
            - "encrypted data" (str): The hex-encoded encrypted data.
            - "nonce" (str): The hex-encoded nonce used for encryption.
            - "encoding_key" (str): The base64-encoded encoding key.
    Returns:
        dict: A dictionary containing the processed and re-encrypted data, metadata, signature, and public key, ready for API transmission.
    Raises:
        KeyError: If required fields are missing from the input data.
        Exception: If decryption, encryption, or signing fails.
    """

    type = data.get("type", "undefined")
    timestamp = data.get("timestamp")
    encrypted_data = data.get("encrypted data")
    nonce = data.get("nonce")
    encoding_key = data.get("encoding_key")

    decrypted_data = decrypt_data(
        bytes.fromhex(encrypted_data),
        base64.b64decode(encoding_key),
        bytes.fromhex(nonce),
        private_key
    )

    print(f"{Colors.GREEN}[✓] Decrypted data successfully{Colors.RESET}")


    new_encrypted_data = encrypt_data_AES(decrypted_data, api_public_key)
    
    json_api = {
        "server_id": server_id,
        "type": type,
        "timestamp": timestamp,
        "encrypted_data": new_encrypted_data["encrypted_data"].hex(),
        "nonce": new_encrypted_data["nonce"].hex(),
        "encoding_key": base64.b64encode(new_encrypted_data["encoding_key"]).decode()
    }

    new_encrypted_data_ = json_api["encrypted_data"]
    new_nonce = json_api["nonce"]

    digest = hashes.Hash(hashes.SHA256(), backend=default_backend())
    digest.update(bytes.fromhex(new_encrypted_data_))
    digest.update(bytes.fromhex(new_nonce))
    digest.update(base64.b64decode(json_api["encoding_key"]))
    hash_value = digest.finalize()

    signature = private_key.sign(
        hash_value,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.MAX_LENGTH
        ),
        hashes.SHA256()
    )
    json_api["signature"] = signature.hex()

    json_api["public_key"] = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode('utf-8')

    save_backup(json_api, timestamp, type)
    return json_api


def save_backup(data, timestamp, type, folder="backup_json"):
    """
    Saves the provided data as a JSON backup file in the specified folder, using a filename
    that includes the backup type and a sanitized timestamp.
    Args:
        data (Any): The data to be saved as JSON.
        timestamp (str): The timestamp string to include in the filename. Colons and periods will be replaced for safety.
        type (str): A string indicating the type of backup (used in the filename).
        folder (str, optional): The directory where the backup will be saved. Defaults to "backup_json".
    Raises:
        Exception: Prints an error message if the backup could not be saved.
    """
    os.makedirs(folder, exist_ok=True)

    safe_timestamp = timestamp.replace(":", "-").replace(".", "-")

    filename = f"{type}_{safe_timestamp}.json"
    path = os.path.join(folder, filename)

    try:
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print(f"Failed to save backup: {e}")

def send_to_api(data):
    """
    Sends the provided data as a JSON payload to a predefined API endpoint.
    Args:
        data (dict): The data to be sent to the API. Should contain at least a "type" key and optionally a "timestamp" key.
    Behavior:
        - Sends a POST request to the API endpoint with the given data.
        - On success (HTTP 200), deletes the corresponding backup file if it exists.
        - On unauthorized (HTTP 401), logs an error and attempts to resend the data using `send_copy_to_api`.
        - On forbidden (HTTP 403), logs an error indicating the server is not allowed to send the specified type.
        - Handles request exceptions and logs errors accordingly.
    Side Effects:
        - May delete a backup JSON file from the filesystem.
        - May call `send_copy_to_api` if the request is unauthorized.
        - Prints status and error messages to the console.
    """
    url = "http://127.0.0.1:8000/receive_data"
    headers = {"Content-Type": "application/json"}

    type = data.get("type", "undefined")

    try:
        print(f"{Colors.BLUE}[<]API response receive{Colors.RESET}")
        response = requests.post(url, json=data, headers=headers, timeout=5)
        if response.status_code == 200:
            print(f"{Colors.GREEN}[API] Response: {response.status_code}{Colors.RESET}")
            print(f"{Colors.GREEN}[API] {type} successfully sent to API{Colors.RESET}")
            
            timestamp = data.get("timestamp", "")
            safe_timestamp = timestamp.replace(":", "-").replace(".", "-")
            backup_file = f"backup_json/{type}_{safe_timestamp}.json"
            if os.path.exists(backup_file):
                os.remove(backup_file)
                print(f"{Colors.GREEN}[✓] Deleted backup file : {data['type']}_{data['timestamp']}.json{Colors.RESET}\n")
            else:
                print(f"{Colors.YELLOW}[!] Backup file not found: {backup_file}{Colors.RESET}\n")

        elif response.status_code == 401:
            print(f"{Colors.RED}[API] {response.status_code} : Unauthorized – Hash mismatch or invalid signature{Colors.RESET}")
            print(f"{Colors.RED}[✗] {type} can't be recorded in API, copy will be sent{Colors.RESET}\n")
            send_copy_to_api(data)
        
        elif response.status_code == 403:
            print(f"{Colors.RED}[API] {response.status_code} : Forbidden – Server not allowed to send {type}{Colors.RESET}\n")
            
    except requests.RequestException as e:
        print(f"{Colors.RED}[API] Error sending {type} to API: {e}{Colors.RESET}\n")


def send_copy_to_api(data):
    """
    Sends a JSON copy of the provided data to a specified API endpoint via HTTP POST request.
    Args:
        data (dict): The data to be sent to the API. Should contain at least a "type" key and optionally a "timestamp" key.
    Behavior:
        - Prints status messages about the sending process and API responses.
        - If the API responds with status 200, deletes the corresponding backup file from the "backup_json" directory.
        - Handles and prints messages for API responses with status 401 (Unauthorized) and 403 (Forbidden).
        - Catches and reports exceptions related to the HTTP request.
    Side Effects:
        - May delete a backup file if the API call is successful.
        - Prints colored logs to the console for monitoring and debugging.
    Raises:
        None. All exceptions are handled internally and reported via print statements.
    """
    url = "http://127.0.0.1:8000/receive_data_copy"
    headers = {"Content-Type": "application/json"}

    type = data.get("type", "undefined")
    
    print(f"\n{Colors.GREEN}[+] {type} copy ready for API{Colors.RESET}")
    print(json.dumps(data, indent=2))
    print(f"{Colors.GREEN}[>] {type} copy sent to API{Colors.RESET}")
    
    try:
        print(f"\n\n{Colors.BLUE}[<]API response receive{Colors.RESET}")
        response = requests.post(url, json=data, headers=headers, timeout=5)

        if response.status_code == 200:
            print(f"{Colors.GREEN}[API] Response: {response.status_code}{Colors.RESET}")
            print(f"{Colors.GREEN}[API] {type} copy successfully sent to API{Colors.RESET}")
            
            timestamp = data.get("timestamp", "")
            safe_timestamp = timestamp.replace(":", "-").replace(".", "-")
            backup_file = f"backup_json/{type}_{safe_timestamp}.json"
            if os.path.exists(backup_file):
                os.remove(backup_file)
                print(f"{Colors.GREEN}[✓] Deleted backup file : {type}_{data['timestamp']}.json{Colors.RESET}\n")
            else:
                print(f"{Colors.YELLOW}[!] Backup file not found: {backup_file}{Colors.RESET}\n")
        
        elif response.status_code == 401:
            print(f"{Colors.RED}[API] {response.status_code} : Unauthorized – Hash mismatch or invalid signature{Colors.RESET}")
            print(f"{Colors.RED}[✗] {type} copy can't be recorded in API, manual intervention required{Colors.RESET}\n")
        
        elif response.status_code == 403:
            print(f"{Colors.RED}[API] {response.status_code} : Forbidden – Server not allowed to send {type}{Colors.RESET}\n")
    
    except requests.RequestException as e:
        print(f"{Colors.RED}[API] Error sending {type} copy to API: {e}{Colors.RESET}\n")


# ================================================================================================================================================
# ============================================ Main function to start the server and handle commands =============================================
# ================================================================================================================================================
if __name__ == "__main__":

    server_sock = start_server()

    api_public_key = get_api_public_key()
    if api_public_key is None:
        print(f"{Colors.RED}[✘] Could not load API public key. Exiting.{Colors.RESET}")
        server_sock.close()
        exit(1)

    try:
        while True:
            cmd = input().upper()
            if cmd == "STOP":
                print(f"{Colors.YELLOW}[!] STOPPING SERVER...{Colors.RESET}")
                server_sock.close()
                print(f"{Colors.YELLOW}[!] SERVER STOPPED{Colors.RESET}")
                break
            else:
                func = COMMANDS.get(cmd)
                if func:
                    print(func() + "\n")
                else:
                    print("Unknown command\n")
    except KeyboardInterrupt:
        print(f"\n{Colors.RED}[!] INTERRUPTED. SHUTTING DOWN SERVER.{Colors.RESET}")
        server_sock.close()
    
