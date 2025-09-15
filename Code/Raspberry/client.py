import socket
import threading
import sys
import time
import json
import os
import paho.mqtt.client as mqtt
from alert import get_alert
from control import get_control
from operation import get_operation

# Server configuration
HOST = "192.168.0.102"
PORT = 9999

# MQTT configuration
mqtt_broker = HOST
mqtt_port = 1883
mqtt_topic = "sensors/request"

# ANSI color codes for nicer console output
class Colors:
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    RESET = '\033[0m'
    
# Global variables
CHECK_INTERVAL = 1  # seconds
CONTROL_INTERVAL = 60
running = True
server_public_key = None


def ping_connection(sock):
    """
    Background thread that sends periodic silent pings to the server to 
    check if the connection is alive. If the connection is lost, an error 
    message is displayed, and the program exits.

    Parameters:
        sock (socket.socket): The socket object for the server connection.

    Global Variables:
        running (bool): Controls the thread execution. The thread stops when 
                        `running` is set to False.
    """
    global running
    while running:
        try:
            sock.send(b'')  # silent ping
        except (BrokenPipeError, ConnectionResetError, OSError):
            print(f"{Colors.RED}\n[!] Connection lost. Server is unreachable.{Colors.RESET}")
            print(f"{Colors.RED}[!] Please press Enter to exit.{Colors.RESET}")
            running = False
            sys.exit(1)
        time.sleep(CHECK_INTERVAL)
        

def alert_sender_loop(sock):
    """
    Background thread that checks for finalized alerts at regular intervals 
    using `get_finalized_alert()`, and sends them to the server via 
    `send_data_to_server()` when available. If an error occurs, it logs 
    the issue and stops the thread.

    Parameters:
        sock (socket.socket): The socket object for the server connection.

    Global Variables:
        running (bool): Controls the thread execution. The thread stops when 
                        `running` is set to False.
    """
    global running, server_public_key
    while running:
        try:
            payload = get_alert(server_public_key)
            if payload:
                send_data_to_server(sock, "alert", payload)
        except Exception as e:
            print(f"{Colors.RED}[!] Error in alert_sender_loop: {e}{Colors.RESET}")
            running = False
            break
        time.sleep(CHECK_INTERVAL)


def control_sender_loop(sock):
    """
    Background thread that periodically sends control data to the server.
    This loop continuously calls `get_control()` to fetch control instructions
    and sends them to the server using `send_data_to_server()`. If an error 
    occurs (e.g., network issue or invalid payload), the thread logs the error,
    sets `running` to False, and terminates.

    Parameters:
        sock (socket.socket): The socket object used to communicate with the server.

    Global Variables:
        running (bool): Controls the thread's execution. If set to False, 
                        the loop exits gracefully.
    """
    global running, server_public_key
    while running:
        try:
            print(server_public_key)
            payload = get_control(server_public_key)
            send_data_to_server(sock, "control", payload)
        except Exception as e:
            print(f"{Colors.RED}[!] Error in control_sender_loop: {e}{Colors.RESET}")
            running = False
            break
        time.sleep(CONTROL_INTERVAL)
 

def send_data_to_server(sock, data_type, data):
    """
    Sends a data payload (alert, operation, or control) to the server and handles 
    the response. If the response indicates success, a local backup file is deleted. 
    Otherwise, a copy is re-sent from the backup folder.

    - For 'alert' data: the function is called by a loop and runs only once per alert.
    - For 'operation' data: the function sends the given data once.
    - For 'control' data: the fonction is called by a loop and pick up data every minuts

    The backup file is named as: <data_type>_<timestamp>.json

    Parameters:
        sock (socket.socket): The socket used to send and receive data.
        data_type (str): The type of data being sent ('alert', 'operation', 'control').
        data (dict): The JSON-serializable payload to send.

    Global Variables:
        running (bool): Controls whether the main loop should continue.
    """
    global running

    if data is None:
        print(f"{Colors.RED}[!] No data provided for {data_type}, cannot send.{Colors.RESET}")
        return

    backup_folder = "backup_json"
    os.makedirs(backup_folder, exist_ok=True)

    try:
        if data_type == "operation":
            print(f"{Colors.GREEN}[+] New encrypted {data_type} ready:{Colors.RESET}")
        else:
            print(f"\n\n{Colors.GREEN}[+] New encrypted {data_type} ready:{Colors.RESET}")
        print(json.dumps(data, indent=2))

        message = json.dumps(data) + "\n"
        sock.sendall(message.encode('utf-8'))
        print(f"{Colors.GREEN}[>] {data_type.capitalize()} sent to server.{Colors.RESET}")

        try:
            response_data = sock.recv(4096)
            response_str = response_data.decode('utf-8')
            response = json.loads(response_str)

            print(f"{Colors.BLUE}[<] Server response:{Colors.RESET}")
            print(json.dumps(response, indent=2))

            timestamp = response.get("timestamp")
            if response.get("status") == "OK":
                print(f"{Colors.GREEN}[✓] HMAC validated by server.{Colors.RESET}")

                if timestamp:
                    safe_timestamp = timestamp.replace(":", "-").replace(".", "-")
                    filename = f"{data_type}_{safe_timestamp}.json"
                    file_path = os.path.join(backup_folder, filename)
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        print(f"{Colors.GREEN}[✓] Deleted backup file: {filename}{Colors.RESET}")
                    else:
                        print(f"{Colors.YELLOW}[!] Backup file not found for deletion: {filename}{Colors.RESET}")
            else:
                print(f"{Colors.RED}[✗] {data_type.capitalize()} rejected by server (HMAC MISMATCH): copy will be sent{Colors.RESET}")
                send_copy(sock, timestamp, data_type)

        except Exception as e:
            print(f"{Colors.RED}[✗] Failed to receive/parse server response: {e}{Colors.RESET}")
            send_copy(sock, None, data_type)

        print(f"\n>>> Type 'write' to send a message, 'exit' to quit: ", end="", flush=True)

    except Exception as e:
        print(f"{Colors.RED}[!] Error in send_data_to_server: {e}{Colors.RESET}")
        running = False


def send_copy(sock, timestamp=None, data_type=None):
    """
    Sends a backup copy of a failed transmission to the server using the provided timestamp and data type.
    If the corresponding file does not exist, nothing is sent.

    Parameters:
        sock (socket.socket): The socket used to communicate with the server.
        timestamp (str): Timestamp used to locate the backup file.
        data_type (str): Type of data ("alert", "operation", "control") used in the filename.

    Notes:
        - File names follow the format: <type>_<timestamp>.json
        - If the file does not exist, nothing is sent.
    """
    backup_folder = "backup_json"

    try:
        if not timestamp or not data_type:
            print(f"{Colors.RED}[!] Cannot send copy: missing timestamp or data_type.{Colors.RESET}")
            return

        # Format file name
        safe_timestamp = timestamp.replace(":", "-").replace(".", "-")
        filename = f"{data_type}_{safe_timestamp}.json"
        path = os.path.join(backup_folder, filename)

        # If file does not exist, exit silently
        if not os.path.isfile(path):
            print(f"{Colors.RED}[!] Backup file not found: {filename}. Nothing will be sent.{Colors.RESET}")
            return

        # Load and send the backup
        with open(path, 'r') as f:
            backup_data = json.load(f)

        backup_data["state"] = "copy"
        message = json.dumps(backup_data) + "\n"
        sock.sendall(message.encode('utf-8'))

        print(json.dumps(backup_data, indent=2))
        print(f"{Colors.GREEN}[>] Copy sent to the server: {filename}{Colors.RESET}")

        # Handle server response
        try:
            response_data = sock.recv(4096)
            response_str = response_data.decode('utf-8')
            response = json.loads(response_str)

            print(f"{Colors.BLUE}[<] Server response:{Colors.RESET}")
            print(json.dumps(response, indent=2))

            response_ts = response.get("timestamp")
            if response.get("status") == "OK":
                print(f"{Colors.GREEN}[✓] HMAC validated by server.{Colors.RESET}")
                if response_ts:
                    safe_response_ts = response_ts.replace(":", "-").replace(".", "-")
                    delete_filename = f"{data_type}_{safe_response_ts}.json"
                    delete_path = os.path.join(backup_folder, delete_filename)

                    if os.path.exists(delete_path):
                        os.remove(delete_path)
                        print(f"{Colors.GREEN}[✓] Deleted backup file: {delete_filename}{Colors.RESET}")
                    else:
                        print(f"{Colors.YELLOW}[!] Backup file not found for deletion: {delete_filename}{Colors.RESET}")
                else:
                    print(f"{Colors.YELLOW}[!] No timestamp in response. Cannot delete backup file.{Colors.RESET}")
            else:
                print(f"{Colors.RED}[✗] Copy rejected by server (HMAC MISMATCH): manual intervention required.{Colors.RESET}")

        except Exception as e:
            print(f"{Colors.RED}[✗] Failed to receive or parse server response: {e}{Colors.RESET}")

    except Exception as e:
        print(f"{Colors.RED}[!] Failed to send backup copy: {e}{Colors.RESET}")
        

def on_message(client, userdata, msg):
    """
    Callback function triggered when a new MQTT message is received.

    Parameters:
        client (mqtt.Client): The MQTT client instance.
        userdata (Any): User-defined data passed during MQTT client setup, 
                        expected here to be the socket connection to the server.
        msg (mqtt.MQTTMessage): The received message object containing topic and payload.
    """
    global server_public_key
    sock = userdata
    try:
        print(f"\n\n{Colors.BLUE}[<] New message received on topic '{msg.topic}': {msg.payload.decode()}{Colors.RESET}")
        data_to_send = get_operation(msg, server_public_key)

        if data_to_send:
            send_data_to_server(sock, "operation", data_to_send)
        else:
            print(f"{Colors.YELLOW}[!] No valid data extracted from message. Nothing sent.{Colors.RESET}")
    except Exception as e:
        print(f"{Colors.RED}[!] Error handling MQTT message: {e}{Colors.RESET}")



def mqtt_loop(mqtt_client):
    """
    Launches the MQTT client's main loop to handle network traffic, 
    callbacks, and reconnections.

    Parameters:
        mqtt_client (mqtt.Client): The initialized MQTT client instance.
    """
    mqtt_client.loop_forever()



def main():
    """
    Entry point of the client application.

    Behavior:
        - Establishes a TCP connection to the central server.
        - Initializes and connects an MQTT client to the broker.
        - Starts the MQTT loop and monitoring threads in background:
            - `mqtt_loop`: listens to incoming MQTT messages.
            - `ping_connection`: keeps the TCP connection alive with silent pings.
            - `alert_sender_loop`: checks for finalized alerts and sends them.
        - Accepts user input to manually send messages or exit the program.

    Global Variables:
        running (bool): Flag that controls the execution of background threads and main loop.
    """
    global running, server_public_key

    print(f"{Colors.YELLOW}[*] Connecting to server {HOST}:{PORT}...{Colors.RESET}")
    try:
        # Establish TCP socket connection to server
        client_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client_sock.connect((HOST, PORT))
        print(f"{Colors.GREEN}[+] Connected to server (type 'exit' to quit){Colors.RESET}")
        
        try:
            key_data = client_sock.recv(4096)
            key_str = key_data.decode('utf-8').strip()
            key_json = json.loads(key_str)
            pubkey = key_json.get("public_key")
            if not pubkey:
                raise ValueError("Missing 'public_key' field in server key JSON")
            server_public_key = pubkey.encode() 
            print(f"\n{Colors.BLUE}[<] Received server public key:{Colors.RESET}")
            print(json.dumps(key_json, indent=2))
        except Exception as e:
            print(f"{Colors.RED}[!] Failed to receive server public key: {e}{Colors.RESET}")
            sys.exit(1)
    
    except Exception as e:
        print(f"{Colors.RED}[!] Connection failed: {e}{Colors.RESET}")
        sys.exit(1)

    # Initialize MQTT client with TCP socket as user data
    mqtt_client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2, userdata=client_sock)
    mqtt_client.on_message = on_message

    # Connect to MQTT broker and subscribe to topic
    mqtt_client.connect(mqtt_broker, mqtt_port)
    mqtt_client.subscribe(mqtt_topic)

    # Start MQTT listening loop in a separate thread
    mqtt_thread = threading.Thread(target=mqtt_loop, args=(mqtt_client,), daemon=True)
    mqtt_thread.start()

    # Start background threads for alert detection and TCP keep-alive
    threading.Thread(target=ping_connection, args=(client_sock,), daemon=True).start()
    threading.Thread(target=alert_sender_loop, args=(client_sock,), daemon=True).start()
    threading.Thread(target=control_sender_loop, args=(client_sock,), daemon=True).start()


    try:
        # User input loop for manual message sending or exit
        while running:
            action = input("\n>>> Type 'write' to send a message, 'exit' to quit: ").strip().lower()
            if not running:
                break

            if action == "exit":
                print(f"{Colors.RED}[-] Disconnected by client.{Colors.RESET}\n")
                break

            elif action == "write":
                message = input(">>> Message to send: ").strip()
                if not message:
                    print(f"{Colors.YELLOW}[!] Empty message, nothing sent.{Colors.RESET}")
                    continue
                try:
                    client_sock.sendall((message + "\n").encode('utf-8'))
                    print(f"{Colors.GREEN}[>] Message sent to server.{Colors.RESET}")
                except Exception as e:
                    print(f"{Colors.RED}[!] Error sending message: {e}{Colors.RESET}")
                    break

            else:
                print("Unknown command. Use 'write' to send or 'exit' to quit.")

    except KeyboardInterrupt:
        print(f"\n{Colors.RED}[-] Interrupted by user.{Colors.RESET}\n")

    finally:
        running = False
        client_sock.close()
        print(f"\n{Colors.YELLOW}[!] END OF SESSION.{Colors.RESET}\n")

if __name__ == "__main__":
    main()
