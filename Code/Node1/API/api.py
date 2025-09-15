from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from datetime import datetime, timedelta, timezone
import asyncio
from dateutil.parser import isoparse
from typing import List
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric import rsa
from contextlib import asynccontextmanager
import base64
from motor.motor_asyncio import AsyncIOMotorClient
import os 
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from HSM import decrypt_data
import json
from fastapi.responses import HTMLResponse


# ================================================================================================================================================
# ======================================================== DATA MODEL FOR API ====================================================================
# ================================================================================================================================================
class DataAPI(BaseModel):
    server_id: str
    type: str
    timestamp: str
    nonce: str
    encrypted_data: str
    encoding_key: str
    signature: str
    public_key: str

    def get_datetime(self) -> datetime:
        return datetime.fromisoformat(self.timestamp)


# ================================================================================================================================================
# ======================================================== SERVERS ALLOWED TO SEND DATA ==========================================================
# ================================================================================================================================================
ALLOWED_SERVERS = {
    "server1"
}


# ================================================================================================================================================
# ======================================================== DATABASE CONNECTION ===================================================================
# ================================================================================================================================================
URL_HOST = "localhost" # Replace with your MongoDB host
MONGO_URI = "mongodb://"+URL_HOST+":27017"
MONGO_DB_NAME = "secured_supply_chain"
MONGO_COLLECTION_NAME = "Node1"

client = AsyncIOMotorClient(MONGO_URI)
db = client[MONGO_DB_NAME]
collection = db[MONGO_COLLECTION_NAME]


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
    key_dir = os.path.join(os.path.dirname(__file__), "KEY")
    os.makedirs(key_dir, exist_ok=True)

    today = datetime.now().strftime("%Y-%m-%d")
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
# ============================================================ FIFO LIST MANAGEMENT ==============================================================
# ================================================================================================================================================
data: List[DataAPI] = []

def insert_data_fifo(data_obj: DataAPI):
    """
    Inserts a DataAPI object into the global 'data' list, maintaining the list in ascending order based on the object's datetime.

    Args:
        data_obj (DataAPI): The data object to be inserted. Must have a get_datetime() method returning a comparable datetime value.

    Side Effects:
        Modifies the global 'data' list by inserting the new object at the correct position.

    Assumptions:
        - 'data' is a globally accessible list of DataAPI objects.
        - Each DataAPI object in 'data' has a get_datetime() method.
    """
    data_time = data_obj.get_datetime()
    index = 0
    while index < len(data) and data[index].get_datetime() <= data_time:
        index += 1
    data.insert(index, data_obj)



# ================================================================================================================================================
# ============================================================ LIFESPAN CONTEXT MANAGER ==========================================================
# ================================================================================================================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for FastAPI application.

    This async context manager is intended to be used with the FastAPI application's lifespan event.
    Upon application startup, it creates and schedules the `process_data` coroutine as a background task.
    The context manager yields control back to FastAPI, allowing the application to continue running
    while `process_data` executes asynchronously in the background.

    Args:
        app (FastAPI): The FastAPI application instance.

    Yields:
        None
    """
    asyncio.create_task(process_data())
    yield

async def process_data():
    """
    Asynchronously processes a global data queue, sending data to the blockchain if its timestamp is older than one minute.
    Continuously checks if there is data available. For the first item in the queue, it parses the timestamp,
    ensures it is timezone-aware (UTC), and compares it to the current UTC time plus one hour. If the data is older
    than one minute, it logs the event and removes the item from the queue. Handles and logs any exceptions encountered
    during processing. Waits for 5 seconds between each iteration.
    Note:
        - Assumes `data` is a globally accessible list-like object containing items with a `timestamp` attribute.
        - Requires `isoparse`, `timezone`, `datetime`, `timedelta`, and `asyncio` to be imported.
    """
    while True:
        if data:
            try:
                first_data = data[0]
                data_time = isoparse(first_data.timestamp)
                
                if data_time.tzinfo is None:
                    data_time = data_time.replace(tzinfo=timezone.utc)

                now_adjusted = datetime.now(timezone.utc) + timedelta(hours=1)
                delta = now_adjusted - data_time

                if delta > timedelta(minutes=1):    #Change this value to adjust the time threshold
                    data_database = get_data_for_database(first_data)                    
                    await collection.insert_one(data_database)
                    print(f"[INFO] Data stored in MongoDB: {first_data.timestamp}")
                    data.pop(0)
            except Exception as e:
                print(f"[ERROR] Unable to process the data: {e}")
        await asyncio.sleep(5)

app = FastAPI(lifespan=lifespan)


def get_data_for_database(data: DataAPI) -> dict:
    """
    Processes and decrypts incoming data for database insertion.

    Args:
        data (DataAPI): An object containing encrypted data, server ID, and timestamp.

    Returns:
        dict: A dictionary with the following keys:
            - "_id": A unique identifier composed of server_id and timestamp.
            - "server_id": The server's unique identifier.
            - "timestamp": The timestamp associated with the data.
            - "data": The decrypted data as a dictionary.

    Raises:
        Any exceptions raised by decrypt_data or json.loads if decryption or decoding fails.
    """
    decrypted_data = decrypt_data(data, private_key)
    decrypted_data = json.loads(decrypted_data.decode('utf-8'))
    return {
        "_id": str(data.server_id) + "_" + str(data.timestamp),
        "server_id": data.server_id,
        "timestamp": datetime.fromisoformat(data.timestamp),
        "data": decrypted_data,
    }


# ================================================================================================================================================
# ============================================================ API ENDPOINTS =====================================================================
# ================================================================================================================================================
@app.post("/receive_data")
async def receive_data(payload: DataAPI):
    """
    Endpoint to receive encrypted data from clients.
    Args:
        payload (DataAPI): The incoming data payload containing encrypted data, nonce, encoding key, public key, signature, and server ID.
    Raises:
        HTTPException: 
            - 401 Unauthorized if the hash does not match or the signature is invalid.
            - 403 Forbidden if the server ID is not in the list of allowed servers.
    Returns:
        dict: A confirmation message and the received data payload upon successful validation and insertion.
    """    
    new_hash = calculate_hash(payload.encrypted_data, payload.nonce, payload.encoding_key)

    if not verify_signature(payload.public_key, payload.signature, new_hash):
        raise HTTPException(status_code=401, detail="Unauthorized – Hash mismatch or invalid signature")

    if payload.server_id not in ALLOWED_SERVERS:
        raise HTTPException(status_code=403, detail="Forbidden – Server not allowed to send data")

    insert_data_fifo(payload)
    return {"message": "data received", "data": payload}


@app.post("/receive_data_copy")
async def receive_data_copy(payload: DataAPI):
    """
    Receives and processes encrypted data from a client, verifying its authenticity and authorization.
    Args:
        payload (DataAPI): The data payload containing encrypted data, nonce, encoding key, public key, signature, and server ID.
    Raises:
        HTTPException: If the signature verification fails (401 Unauthorized).
        HTTPException: If the server is not allowed to send data (403 Forbidden).
    Returns:
        dict: A dictionary containing a success message and the received payload data.
    """
    # Calculate the hash of the encrypted data and nonce
    new_hash = calculate_hash(payload.encrypted_data, payload.nonce, payload.encoding_key)

    # Verify the signature using the public key
    if not verify_signature(payload.public_key, payload.signature, new_hash):
        raise HTTPException(status_code=401, detail="Unauthorized – Hash mismatch or invalid signature")

    # Check if the server is allowed to send data
    if payload.server_id not in ALLOWED_SERVERS:
        raise HTTPException(status_code=403, detail="Forbidden – Server not allowed to send data")

    # If all checks pass, store the data
    insert_data_fifo(payload)
    return {"message": "data received", "data": payload}


@app.get("/data", response_class=HTMLResponse)
async def get_data():
    """
    Returns an HTML page displaying the list of data currently in the waiting queue.
    """
    table_rows = ""
    for d in data:
        table_rows += f"""
        <tr>
            <td>{d.server_id}</td>
            <td>{d.type}</td>
            <td>{d.timestamp}</td>
            <td>{d.nonce[:12]}...</td>
            <td>{d.encrypted_data[:16]}...</td>
        </tr>
        """

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Data Queue</title>
        <link rel="icon" href="https://cdn.jsdelivr.net/gh/simple-icons/simple-icons/icons/fastapi.svg" type="image/svg+xml">
        <style>
            html, body {{
                height: 100%;
                margin: 0;
                padding: 0;
            }}
            body {{
                background: #e6f0fa;
                font-family: Arial, sans-serif;
                height: 100vh;
                min-height: 100vh;
            }}
            .container {{
                height: 100%;
                width: 70%;
                max-width: 95vw;
                margin: 0 auto;
                background: #fff;
                border-radius: 0;
                box-shadow: 0 4px 16px rgba(0,0,0,0.08);
                display: flex;
                flex-direction: column;
            }}
            .header {{
                padding: 32px 0 0 0;
                text-align: center;
            }}
            h1 {{
                color: #1565c0;
                margin-bottom: 10px;
                margin-top: 0;
            }}
            p {{
                color: #333;
                margin-bottom: 30px;
                margin-top: 0;
            }}
            .table-wrapper {{
                flex: 1;
                display: flex;
                align-items: flex-start;
                justify-content: center;
                margin-top: 5%;
            }}
            table {{
                position: relative;
                width: 100%;
                border-collapse: collapse;
                margin: 0 auto;
                border: 2px solid #1976d2;
            }}
            th, td {{
                padding: 12px 10px;
                text-align: left;
                border: 1px solid #1976d2;
                font-size: 1em;
            }}
            th {{
                background: #1976d2;
                color: #fff;
            }}
            tr:nth-child(even) {{
                background: #f2f8fd;
            }}
            a {{
                color: #1976d2;
                text-decoration: none;
                font-weight: bold;
            }}
            a:hover {{
                text-decoration: underline;
            }}
            #home {{
                margin-left: 20px;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>Data Waiting Queue</h1>
                <p>Below is the list of data currently in the queue, waiting to be sent to the blockchain.</p>
            </div>
            <div class="table-wrapper">
                <table>
                    <tr>
                        <th>Server ID</th>
                        <th>Type</th>
                        <th>Timestamp</th>
                        <th>Nonce</th>
                        <th>Encrypted Data</th>
                    </tr>
                    {table_rows if table_rows else '<tr><td colspan="5" style="text-align:center;">No data in queue</td></tr>'}
                </table>
            </div>
            <p id="home"><a href="/">&#8592; Back to Home</a></p>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


@app.get("/", response_class=HTMLResponse)
async def root():
    """
    Asynchronous endpoint that returns an HTML page describing the API's available routes.
    Returns:
        HTMLResponse: An HTML page with a styled table listing the main API routes and their descriptions.
    """
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title> QUEUE API Routes </title>
        <link rel="icon" href="https://cdn.jsdelivr.net/gh/simple-icons/simple-icons/icons/fastapi.svg" type="image/svg+xml">
        <style>
            html, body {
                height: 100%;
                margin: 0;
                padding: 0;
            }
            body {
                background: #e6f0fa;
                font-family: Arial, sans-serif;
                height: 100vh;
                min-height: 100vh;
            }
            .container {
                height: 100%;
                width: 60%;
                max-width: 95vw;
                margin: 0 auto;
                background: #fff;
                border-radius: 0;
                box-shadow: 0 4px 16px rgba(0,0,0,0.08);
                display: flex;
                flex-direction: column;
            }
            .header {
                padding: 32px 0 0 0;
                text-align: center;
            }
            h1 {
                color: #1565c0;
                margin-bottom: 10px;
                margin-top: 0;
            }
            p {
                color: #333;
                margin-bottom: 30px;
                margin-top: 0;
            }
            .table-wrapper {
                flex: 1;
                display: flex;
                align-items: flex-start;
                justify-content: center;
                margin-top: 15%;
            }
            table {
                position: relative;
                width: 75%;
                border-collapse: collapse;
                margin: 0 auto;
                border: 2px solid #1976d2;
            }
            th, td {
                padding: 12px 10px;
                text-align: left;
                border: 1px solid #1976d2;
            }
            th {
                background: #1976d2;
                color: #fff;
            }
            tr:nth-child(even) {
                background: #f2f8fd;
            }
            a {
                color: #1976d2;
                text-decoration: none;
                font-weight: bold;
            }
            a:hover {
                text-decoration: underline;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>Welcome to the Data Reception API</h1>
                <p>This API manages the <b>queue of data waiting to be sent to the blockchain</b>.</p>
            </div>
            <div class="table-wrapper">
                <table>
                    <tr>
                        <th>Route</th>
                        <th>Description</th>
                    </tr>
                    <tr>
                        <td><a href="/data">/data</a></td>
                        <td>List of data currently in the waiting queue</td>
                    </tr>
                    <tr>
                        <td><a href="/public_key">/public_key</a></td>
                        <td>API's public key</td>
                    </tr>
                </table>
            </div>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


@app.get("/public_key_pem")
async def get_public_key_pem():
    """
    Returns the API's public key in PEM format.
    """
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("utf-8")
    return Response(content=public_pem, media_type="text/plain")


@app.get("/public_key", response_class=HTMLResponse)
async def get_public_key():
    """
    Returns an HTML page displaying the API's public key in PEM format.
    """
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode("utf-8")

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>API Public Key</title>
        <link rel="icon" href="https://cdn.jsdelivr.net/gh/simple-icons/simple-icons/icons/fastapi.svg" type="image/svg+xml">
        <style>
            html, body {{
                height: 100%;
                margin: 0;
                padding: 0;
            }}
            body {{
                background: #e6f0fa;
                font-family: Arial, sans-serif;
                height: 100vh;
                min-height: 100vh;
            }}
            .container {{
                height: 100%;
                width: 60%;
                max-width: 95vw;
                margin: 0 auto;
                background: #fff;
                border-radius: 0;
                box-shadow: 0 4px 16px rgba(0,0,0,0.08);
                display: flex;
                flex-direction: column;
            }}
            .header {{
                padding: 32px 0 0 0;
                text-align: center;
            }}
            h1 {{
                color: #1565c0;
                margin-bottom: 10px;
                margin-top: 0;
            }}
            p {{
                color: #333;
                margin-bottom: 30px;
                margin-top: 0;
            }}
            .key-wrapper {{
                flex: 1;
                display: flex;
                align-items: flex-start;
                justify-content: center;
                margin-top: 15%;
            }}
            #home {{
                margin-left: 20px;
            }}
            pre {{
                background: #f2f8fd;
                border: 2px solid #1976d2;
                border-radius: 4px;
                padding: 18px 16px;
                font-size: 1.05em;
                color: #1565c0;
                overflow-x: auto;
                width: 80%;
                margin: 0 auto;
                word-break: break-all;
                text-align: center;
            }}
            a {{
                color: #1976d2;
                text-decoration: none;
                font-weight: bold;
            }}
            a:hover {{
                text-decoration: underline;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>API Public Key</h1>
            </div>
            <div class="key-wrapper">
                <pre>{public_pem}</pre>
            </div>
            <p id="home"><a href="/">&#8592; Back to Home</a></p>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


# ================================================================================================================================================
# ============================================================ HASH AND SIGNATURE FUNCTIONS ======================================================
# ================================================================================================================================================
def calculate_hash(encrypted_data: str, nonce: str, encoding_key: str) -> bytes:
    """
    Calculates a SHA-256 hash from the provided encrypted data, nonce, and encoding key.

    Args:
        encrypted_data (str): The encrypted data as a hexadecimal string.
        nonce (str): The nonce as a hexadecimal string.
        encoding_key (str): The encoding key as a base64-encoded string.

    Returns:
        bytes: The resulting SHA-256 hash as a byte string.
    """
    encoding_key_bytes = base64.b64decode(encoding_key)
    digest = hashes.Hash(hashes.SHA256(), backend=default_backend())
    digest.update(bytes.fromhex(encrypted_data))
    digest.update(bytes.fromhex(nonce))
    digest.update(encoding_key_bytes)
    hash_value = digest.finalize()
    return hash_value


def verify_signature(public_key: str, signature: str, new_hash: bytes) -> bool:
    """
    Verifies a digital signature using the provided public key and hash.

    Args:
        public_key (str): The PEM-encoded public key as a string.
        signature (str): The signature to verify, represented as a hexadecimal string.
        new_hash (bytes): The hash of the data that was signed.

    Returns:
        bool: True if the signature is valid, False otherwise.
    """
    public_key_obj = serialization.load_pem_public_key(
        public_key.encode(),
        backend=default_backend()
    )
    try:
        public_key_obj.verify(
            bytes.fromhex(signature),
            new_hash,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH
            ),
            hashes.SHA256()
        )
        return True
    except Exception:
        return False

