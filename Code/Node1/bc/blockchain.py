import hashlib
import json
import os 
from urllib.parse import urlparse
from uuid import uuid4
from pymongo import MongoClient
import requests
from flask import Flask, jsonify, request, render_template_string
from datetime import datetime, timezone
from argparse import ArgumentParser
import threading
import time
import random


# ================================================================================================================================================
# ============================================================ MONGO DB CONFIG ===================================================================
# ================================================================================================================================================
URL_HOST = "localhost" # Replace with your MongoDB host
MONGO_URI = "mongodb://"+URL_HOST+":27017"
MONGO_DB_NAME = "secured_supply_chain"
MONGO_COLLECTION_NAME = "Node1"

client = MongoClient(MONGO_URI)
db = client[MONGO_DB_NAME]
collection = db[MONGO_COLLECTION_NAME]


# ================================================================================================================================================
# ======================================================== RECORD BLOCKCHAIN TO FILE =============================================================
# ================================================================================================================================================
DATA_FILE = r"/home/matthieu/Bureau/Project/blockchain/data/blockchain.json"   # Change this path to your desired location


def save_blockchain(blockchain):
    """
    Saves the current state of the blockchain to a JSON file.

    This function ensures that the directory for the data file exists,
    then serializes the blockchain's chain attribute and writes it to
    the specified file in JSON format with indentation for readability.

    Args:
        blockchain: An object representing the blockchain, expected to have a 'chain' attribute.

    Raises:
        OSError: If the directory or file cannot be created or written to.
        TypeError: If the blockchain's chain attribute contains non-serializable objects.
    """
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w") as f:
        json.dump(blockchain.chain, f, indent=4)


def load_blockchain(blockchain):
    """
    Loads the blockchain state from the JSON file if it exists.

    This function checks if the blockchain data file exists. If so, it loads
    the chain from the file and assigns it to the blockchain's chain attribute.

    Args:
        blockchain: An object representing the blockchain, expected to have a 'chain' attribute.

    Raises:
        OSError: If the file cannot be read.
        json.JSONDecodeError: If the file contains invalid JSON.
    """
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            content = f.read().strip()
            if content:
                try:
                    blockchain.chain = json.loads(content)
                    print(" Blockchain loaded from file.")
                except json.JSONDecodeError:
                    print(" Error: blockchain.json contains invalid JSON.")
                    raise
            else:
                print(" The blockchain.json file is empty. Chain unchanged.")


# ================================================================================================================================================
# ============================================================ BACKGROUND TASK ===================================================================
# ================================================================================================================================================
def background_task():
    """
    Continuously runs in the background to monitor and mine the blockchain as needed.

    This function enters an infinite loop where it periodically checks if mining is required
    by calling `blockchain.check_and_mine_if_needed()`. If an exception occurs during this process,
    it is caught and printed to the console. The loop pauses for 0.25 seconds between iterations
    to avoid excessive resource usage.
    """
    while True:
        try:
            blockchain.check_and_mine_if_needed()
            save_blockchain(blockchain)  # Save the blockchain state after each check
        except Exception as e:
            print(f"[ERROR] Error in background task: {e}")
        time.sleep(0.25)


# ================================================================================================================================================
# ========================================================== NODE SYNCHRONISATION ================================================================
# ================================================================================================================================================
def wait_for_nodes_ready(self_url: str, timeout=200, retry_interval=2):
    """
    Waits until all nodes listed in nodes.json (excluding self) respond positively to /health.

    Args:
        self_url (str): The URL of the current node (to exclude from the check).
        timeout (int): Maximum wait time in seconds. 0 means infinite wait.
        retry_interval (int): Time between retries in seconds.

    Raises:
        FileNotFoundError: If nodes.json is not found.
        json.JSONDecodeError: If nodes.json is malformed.
    """
    NODES_FILE = "data/node.json"
    if not os.path.exists(NODES_FILE):
        raise FileNotFoundError(f"\n File {NODES_FILE} not found")

    with open(NODES_FILE, "r") as f:
        try:
            nodes_data = json.load(f)
        except json.JSONDecodeError:
            raise ValueError(f"\n Invalid JSON in {NODES_FILE}")

    # Extract addresses of all other nodes
    other_nodes = [node["address"] for node in nodes_data if node["address"] != self_url]

    print(f"\n[INFO] Waiting for {len(other_nodes)} other nodes to be ready...")

    start_time = time.time()
    while True:
        all_healthy = True
        for node_address in other_nodes:
            try:
                response = requests.get(f"{node_address}/health", timeout=1)
                if response.status_code != 200:
                    print(f"[INFO] Node {node_address} not ready (status {response.status_code})")
                    all_healthy = False
                    break
                else:
                    print(f"[INFO] Node {node_address} is ready.")
            except Exception:
                print(f"[INFO] Node {node_address} not reachable")
                all_healthy = False
                break

        if all_healthy:
            print("[INFO] All nodes are ready.")
            print("[>] STARTING MINING TASK...\n")
            return

        if timeout and (time.time() - start_time > timeout):
            print(" Timeout reached. Proceeding anyway.")
            return

        time.sleep(retry_interval)


# ================================================================================================================================================
# ========================================================== BLOCKCHAIN CLASS ====================================================================
# ================================================================================================================================================
class Blockchain:
    def __init__(self, node_identifier, node_url):
        self.node_identifier = node_identifier
        self.current_transactions = []
        self.chain = []
        self.nodes = {}
        self.stakes = {}
        self.node_url = node_url

        # Create the genesis block
        genesis_block = self.new_block(previous_hash='1', proof=100)
        genesis_block['timestamp'] = 0 
        genesis_block['validator_id'] = None
        genesis_block['creator_id'] = None
        self.chain.append(genesis_block)
        self.last_mined_mongo_count = max(0, (len(self.chain) - 1) * 10)


    def register_node(self, address):
        """
        Add a new node to the list of nodes

        :param address: Address of node. Eg. 'http://192.168.0.5:5000'
        """
        parsed_url = urlparse(address)
        if parsed_url.netloc:
            self.nodes.add(parsed_url.netloc)
        elif parsed_url.path:
            # Accepts an URL without scheme like '192.168.0.5:5000'.
            self.nodes.add(parsed_url.path)
        else:
            raise ValueError('Invalid URL')
        

    def register_node_with_stake(self, address, stake, node_id=None):
        """
        Registers a new node with a specified stake and optional node identifier.

        Args:
            address (str): The address of the node (e.g., 'http://127.0.0.1:5000').
            stake (int or float): The stake to assign to the node.
            node_id (str, optional): The unique identifier for the node. Defaults to None.

        Raises:
            ValueError: If the provided address is invalid.

        This method parses the address, normalizes it, and adds it to the nodes dictionary
        with its node_id. It also updates the stakes dictionary for stake-weighted selection.
        """
        parsed_url = urlparse(address)
        if parsed_url.netloc:
            node_url = parsed_url.scheme + "://" + parsed_url.netloc
        elif parsed_url.path:
            node_url = "http://" + parsed_url.path
        else:
            raise ValueError('Invalid URL')

        self.nodes[node_url] = {
            'id': node_id
        }

        # Update stakes separately
        self.stakes[node_url] = stake


    def get_validators(self):
        """
        Returns a list of tuples (node, stake) for all nodes with a positive stake.
        """
        return [(node, self.stakes.get(node, 0)) for node in self.nodes if self.stakes.get(node, 0) > 0]


    def select_validator(self):
        """
        Selects a validator node from the list of validators using a stake-weighted random selection (roulette wheel selection).
        Returns:
            The selected validator node, or None if there are no validators or if the total stake is zero.
        Process:
            - Retrieves the list of validators and their stakes.
            - If there are no validators or the total stake is zero, returns None.
            - Randomly selects a validator with probability proportional to their stake.
        """
        # print("Registered nodes:", self.nodes)
        # print("Stakes:", self.stakes)
        # print("Validators:", self.get_validators())
        validators = self.get_validators()
        if not validators:
            return None

        total_stake = sum(stake for node, stake in validators)
        if total_stake == 0:
            return None

        pick = random.uniform(0, total_stake)
        current = 0
        for node, stake in validators:
            current += stake
            if current >= pick:
                return node
        return None
    
    
    def get_node_id(self, url):
        node_info = self.nodes.get(url)
        if node_info:
            return node_info.get('id')
        return None


    def valid_chain(self, chain):
        """
        Validates the integrity of a blockchain.
        This method iterates through each block in the provided chain (except the genesis block)
        and performs several checks to ensure the chain's validity:
            - Verifies that each block's 'previous_hash' matches the hash of the previous block.
            - Checks that the 'cumulative_hash' of each block is correctly computed from the previous block's
              cumulative hash and the current block's previous hash.
            - Validates that the 'merkle_root' of each block matches the computed Merkle root of its transactions.
            - Ensures the proof of work for each block is valid using the 'valid_proof' method.
        Args:
            chain (list): The blockchain to validate, where each block is a dictionary containing
                          at least 'previous_hash', 'cumulative_hash', 'transactions', 'merkle_root', and 'proof'.
        Returns:
            bool: True if the entire chain is valid, False otherwise.
        """

        for i in range(1, len(chain)):
            block = chain[i]
            prev_block = chain[i - 1]

            if block['previous_hash'] != self.hash(prev_block):
                return False

            last_cumulative_hash = prev_block.get('cumulative_hash', '')
            expected_cumulative = hashlib.sha256((last_cumulative_hash + block['previous_hash']).encode()).hexdigest()
            if block['cumulative_hash'] != expected_cumulative:
                return False
            
            expected_merkle_root = self.compute_merkle_root(block['transactions'])
            if block.get('merkle_root') != expected_merkle_root:
                return False

            if not self.valid_proof(prev_block['proof'], block['proof'], block['previous_hash'], self.node_identifier):
                return False

        return True


    def resolve_conflicts(self):
        """
        Resolves conflicts by replacing the local blockchain with the longest valid chain found in the network.
        This method iterates through all known nodes in the network, requests their blockchain, and checks if any node has a longer and valid chain compared to the local chain.
        If such a chain is found, the local chain is replaced with the new chain and the update is broadcasted to other nodes.
        Returns:
            bool: True if the local chain was replaced with a longer valid chain, False otherwise.
        """

        max_length = len(self.chain)
        new_chain = None

        for node_url_val in self.nodes.keys():
            try:
                if node_url_val != self.node_url:
                    response = requests.get(f'{node_url_val}/chain/json', timeout=3)
                    if response.status_code == 200:
                        data = response.json()
                        length = data.get('length')
                        chain = data.get('chain')

                        if length is None or chain is None:
                            continue

                        if length > max_length and self.valid_chain(chain):
                            max_length = length
                            new_chain = chain

            except requests.exceptions.RequestException as e:
                print(f"Could not connect to node {node_url_val}: {e}")
                continue

        if new_chain:
            self.chain = new_chain
            print(f"[INFO] Local chain replaced with a longer valid chain.")
            for node_url_val in self.nodes.keys():
                if node_url_val != self.node_url:
                    try:
                        requests.post(f'{node_url_val}/receive_chain', json={'chain': new_chain})
                    except requests.exceptions.RequestException as e:
                        print(f"[ERROR] Could not broadcast new chain to {node_url_val}: {e}")
            return True

        return False



    def new_block(self, proof, previous_hash=None, operations_str=None, validator_id=None, creator_id=None):
        """
        Create a new block for the blockchain.
        Args:
            proof (int): The proof given by the Proof of Work algorithm.
            previous_hash (str, optional): Hash of the previous block. If not provided, it is computed from the last block in the chain or set to '1' if the chain is empty.
        Returns:
            dict: The newly created block, containing the following fields:
                - index (int): The block's position in the chain.
                - timestamp (float): The time the block was created.
                - transactions (list): The list of transactions included in the block.
                - proof (int): The proof of work for this block.
                - previous_hash (str): The hash of the previous block.
                - cumulative_hash (str): The cumulative hash up to this block.
                - merkle_root (str): The Merkle root of the block's transactions.
                - merkle_tree (dict): The Merkle tree structure of the transactions.
                - validator_id (str): The identifier of the node that forged this block, or the node's identifier if not provided.
                - creator (str): The identifier of the node that created this block.
        Notes:
            - The cumulative hash is computed as the SHA-256 hash of the concatenation of the previous block's cumulative hash and the previous block's hash.
            - The Merkle root is computed from the current transactions.
            - After creating the block, the list of current transactions is reset.
        """
        if previous_hash is None:
            previous_hash = self.hash(self.chain[-1]) if self.chain else '1'

        # Retrieve all previous cumulative hashes (or start empty)
        if len(self.chain) == 0:
            all_prev_hashes = ''
        else:
            # Extract the concatenation of the last block's cumulative hash and the last block's hash itself
            # Here, we assume each block has a 'cumulative_hash' field which is the cumulative hash
            last_cumulative_hash = self.chain[-1].get('cumulative_hash', '')
            last_block_hash = previous_hash
            all_prev_hashes = last_cumulative_hash + last_block_hash
            # print(f"[DEBUG] Last cumulative hash: {last_cumulative_hash}")
            # print(f"[DEBUG] Last block hash: {last_block_hash}")
            # print(f"[DEBUG] All previous hashes for new block: {all_prev_hashes}")


        # Compute the cumulative hash for the new block
        cumulative_hash = hashlib.sha256(all_prev_hashes.encode()).hexdigest()
        # print(f"[DEBUG] Cumulative hash for new block: {cumulative_hash}")

        merkle_tree = self.compute_merkle_tree(operations_str)
        merkle_root = merkle_tree['hash'] if merkle_tree else None
        #print(f"[DEBUG] Merkle root for new block: {merkle_root}")

        block = {
            'index': len(self.chain) + 1,
            'timestamp': time.time(),
            'transactions': self.current_transactions,
            'proof': proof,
            'previous_hash': previous_hash,
            'cumulative_hash': cumulative_hash,
            'merkle_root': merkle_root,
            'merkle_tree': merkle_tree,
            'validator_id': validator_id if validator_id else self.node_identifier,
            'creator_id': creator_id if creator_id else self.node_identifier
        }

        self.current_transactions = []

        return block



    def new_transaction(self, sender, recipient, amount):
        """
        Creates a new transaction to be added to the list of current transactions.
        Args:
            sender (str): Address of the sender.
            recipient (str): Address of the recipient.
            amount (float): Amount to be transferred.
        Returns:
            int: The index of the block that will hold this transaction.
        """
        self.current_transactions.append({
            'sender': sender,
            'recipient': recipient,
            'amount': amount,
            'timestamp': datetime.now(timezone.utc).isoformat()
        })

        return self.last_block['index'] + 1


    def check_and_mine_if_needed(self):
        """
        Checks if there are enough new MongoDB operations to mine a new block.
        If so, selects a validator using Proof of Stake, proposes the block,
        and if this node is the validator, forges and broadcasts the block.
        Returns True if a block was mined, False otherwise.
        """
        self.last_mined_mongo_count = max(0, (len(self.chain) - 1) * 10)
        total_ops = collection.count_documents({})
        new_ops = total_ops - self.last_mined_mongo_count

        if new_ops < 10:
            return False  # Not enough data to propose a block

        # 1. Prepare the block to propose (on any node)
        skip_count = self.last_mined_mongo_count
        operations = list(collection.find({}, {"_id": 0}).sort("timestamp", 1).skip(skip_count).limit(10))

        for op in operations:
            if isinstance(op['timestamp'], datetime):
                op['timestamp'] = op['timestamp'].isoformat()
            else:
                op['timestamp'] = str(op['timestamp'])

        operations_str = json.dumps(operations, sort_keys=True).encode()
        hash_ops = hashlib.sha256(operations_str).hexdigest()

        self.current_transactions = [{"mongo_ops_hash": hash_ops}]

        # 2. Select the validator
        selected_validator_url = self.select_validator()
        selected_validator_id = self.get_node_id(selected_validator_url)

        if selected_validator_id != self.node_identifier:
            print(f"[INFO] Node {self.node_identifier} IS NOT selected to forge the block. Validator is {selected_validator_id}.")
            print(f"[INFO] Sending proposed block to {selected_validator_id}...")

            last_block = self.last_block
            previous_hash = self.hash(last_block)
            proposed_block = self.new_block(proof=None, previous_hash=previous_hash, operations_str=operations_str, validator_id=selected_validator_id, creator_id=self.node_identifier)

            try:
                response = requests.post(
                    f"{selected_validator_url}/propose_block",
                    json={'block': proposed_block, 'operations_str': operations_str.decode()}
                )
                if response.status_code == 201:
                    print(f"[INFO] Block accepted by {selected_validator_id}.\n")
                    self.last_mined_mongo_count += 10
                else:
                    print(f"[ERROR] Block rejected by {selected_validator_id} : {response.text}\n")
                    print("[INFO] Trying to resolve conflicts...")
                    replaced = self.resolve_conflicts()
                    if replaced:
                        print("[INFO] Local chain was updated from network.")
                    else:
                        print("[INFO] Local chain remains authoritative.")
            except Exception as e:
                print(f"[ERROR] Could not contact {selected_validator_id} : {e}\n")
            return False

        # 3. If this node is the validator → forge the block
        print(f"[INFO] Node {self.node_identifier} IS selected to forge the block.")

        last_block = self.last_block
        proof = self.proof_of_stake(last_block, selected_validator_id)
        if proof is None:
            print("[ERROR] Proof of Stake failed.")
            return False

        previous_hash = self.hash(last_block)
        final_block = self.new_block(proof, previous_hash, operations_str, creator_id=self.node_identifier)
        self.chain.append(final_block)

        print(f"[INFO] Block #{final_block['index']} forged successfully.")
        self.last_mined_mongo_count += 10

        # Broadcast to other nodes
        self.broadcast_block(final_block)
        print(f"[INFO] Block #{final_block['index']} broadcasted to the network.\n")
        return True
    

    def broadcast_block(self, block):
        """
        Broadcasts a block to all nodes in the network except itself.
        For each node in the list of known nodes, sends a POST request to the '/receive_block' endpoint with the block data.
        Logs the result of each attempt, indicating success, warning on non-200 responses, or error if the request fails.
        Args:
            block (dict): The block data to broadcast to other nodes.
        Returns:
            None
        """
        for node_url_val in self.nodes.keys():
            try:
                if node_url_val != node_url:
                    print(f"[INFO] Sending block to {node_url_val}...")
                    response = requests.post(f"{node_url_val}/receive_block", json={"block": block})
                    if response.status_code == 200:
                        print(f"[INFO] Block successfully sent to {node_url_val}")
                    else:
                        print(f"[WARNING] Block sent to {node_url_val}, but got status {response.status_code}")
                        print("[INFO] Trying to resolve conflicts...")
                        replaced = self.resolve_conflicts()
                        if replaced:
                            print("[INFO] Local chain was updated from network.")
                        else:
                            print("[INFO] Local chain remains authoritative.")
            except Exception as e:
                print(f"[ERROR] Failed to send block to {node_url_val}: {e}")

        

    @staticmethod
    def compute_merkle_tree(transactions):
        """
        Computes the Merkle tree for a given list of transactions.
        Args:
            transactions (bytes): A JSON-encoded bytes object representing a list of transactions.
        Returns:
            dict or None: The root node of the constructed Merkle tree as a dictionary, or None if the input is empty.
        Side Effects:
            Prints debug information about the leaf hashes and the full Merkle tree structure in JSON format.
        Notes:
            - Each transaction is hashed using SHA-256 with sorted keys for consistency.
            - The function expects the input to be a bytes object containing a JSON array of transactions.
            - The tree is constructed using the Blockchain.build_tree method.
        """

        if not transactions:
            return None

        tx_list = json.loads(transactions.decode())
        if len(tx_list) == 0:
            return None

        # Hash each transaction (sorted keys for consistent hashing)
        hashes = [hashlib.sha256(json.dumps(tx, sort_keys=True).encode()).hexdigest() for tx in tx_list]

        # Convert hash string leaves into dict nodes for uniformity
        leaves = [{"hash": h} for h in hashes]
        #print(f"[DEBUG] Leaves for Merkle tree: {[leaf['hash'] for leaf in leaves]}")


        # Build the Merkle tree and return the root
        tree = Blockchain.build_tree(leaves)
        #print(json.dumps(tree, indent=2))
        return tree


    @staticmethod
    def build_tree(nodes):
        """
        Recursively builds a Merkle tree from a list of nodes and returns the root node.

        Each node in the input list should be a dictionary containing at least a "hash" key.
        If the number of nodes is odd, the last node is duplicated to ensure pairs.
        Parent nodes are created by combining the hashes of two child nodes using SHA-256.
        The process repeats until a single root node remains.

        Args:
            nodes (list): List of node dictionaries, each with a "hash" key.

        Returns:
            dict: The root node of the constructed Merkle tree.
        """
        # If only one node, it's the root
        if len(nodes) == 1:
            return nodes[0]
        # If odd number of nodes, duplicate the last node
        if len(nodes) % 2 != 0:
            nodes.append(nodes[-1])
        parents = []
        for i in range(0, len(nodes), 2):
            left = nodes[i]
            right = nodes[i + 1]
            combined_hash = hashlib.sha256((left["hash"] + right["hash"]).encode()).hexdigest()
            #print(f"[DEBUG] Combining hashes: {left['hash']} + {right['hash']} = {combined_hash}")
            parent_node = {
            "hash": combined_hash,
            "left": left,
            "right": right
            }
            parents.append(parent_node)
        return Blockchain.build_tree(parents)
    

    @property
    def last_block(self):
        """
        Returns the last block in the blockchain.

        Returns:
            dict: The most recent block in the chain.
        """
        return self.chain[-1]


    @staticmethod
    def hash(block):
        """
        Creates a SHA-256 hash of a Block

        :param block: Block
        """
        # We must make sure that the Dictionary is Ordered, or we'll have inconsistent hashes
        block_string = json.dumps(block, sort_keys=True).encode()
        return hashlib.sha256(block_string).hexdigest()

    
    def proof_of_stake(self, last_block, selected_validator_id):
        if selected_validator_id != self.node_identifier:
            # Pas autorisé à forger
            return None

        last_proof = last_block['proof']
        last_hash = self.hash(last_block)
        proof = 0
        while True:
            guess = f'{last_proof}{proof}{last_hash}{self.node_identifier}'.encode()
            guess_hash = hashlib.sha256(guess).hexdigest()
            if guess_hash[:2] == "00":  # difficulté basse
                return proof
            proof += 1



    @staticmethod
    def valid_proof(last_proof, proof, last_hash, node_identifier):
        """
        Validates the proof of work for a new block by checking if the hash of the concatenation
        of the last proof, current proof, last block's hash, and node identifier starts with '00'.

        Args:
            last_proof (int): The proof value of the previous block.
            proof (int): The current proof value to validate.
            last_hash (str): The hash of the previous block.
            node_identifier (str): Unique identifier for the node.

        Returns:
            bool: True if the hash is valid (starts with '00'), False otherwise.
        """
        guess = f'{last_proof}{proof}{last_hash}{node_identifier}'.encode()
        guess_hash = hashlib.sha256(guess).hexdigest()
        return guess_hash[:2] == "00"
    

def load_nodes_from_config(blockchain, config_path="data/node.json"):
    """
    Loads node information from a JSON configuration file and registers each node with the blockchain.

    Args:
        blockchain: The blockchain instance to register nodes with. Must have a `register_node_with_stake` method.
        config_path (str, optional): Path to the JSON file containing node configurations. Defaults to "data/node.json".

    The configuration file should be a JSON array where each element is a dictionary with the following keys:
        - "address": The address of the node.
        - "stake": The stake associated with the node.
        - "id": The unique identifier for the node.

    If the configuration file exists, each node in the file will be registered with the blockchain.
    """
    if not os.path.exists(config_path):
        print(f"⚠️ No nodes found in {config_path}. Please ensure the file exists and is correctly formatted.")
        return

    try:
        with open(config_path, "r") as f:
            content = f.read().strip()
            if not content:
                print(f"⚠️ Node config file {config_path} is empty.")
                return
            nodes = json.loads(content)
            if not isinstance(nodes, list):
                print(f"❌ Node config file {config_path} is not a list.")
                return
            #print(f"✅ Loaded {len(nodes)} nodes from {config_path}.")
            for node in nodes:
                try:
                    blockchain.register_node_with_stake(
                        address=node["address"],
                        stake=node["stake"],
                        node_id=node["id"]
                    )
                except Exception as e:
                    print(f"❌ Error registering node {node}: {e}")
    except Exception as e:
        print(f"❌ Error loading nodes from {config_path}: {e}")


app = Flask(__name__)

# Assume this node knows its ID (via config or argument)
node_identifier = "node-a"  # Change this according to the machine
node_url = "http://192.168.56.103:5000"  # Change this to the actual URL of this node

blockchain = Blockchain(node_identifier, node_url)

load_blockchain(blockchain)  # Load the chain if it exists

load_nodes_from_config(blockchain)  # Load all known nodes

# print(blockchain.nodes)
# print(blockchain.stakes)


# ================================================================================================================================================
# ============================================================ API ENDPOINTS =====================================================================
# ================================================================================================================================================
@app.route("/", methods=["GET"])
def index():
    """
    Displays an HTML page listing all available GET routes in the Flask application,
    styled comme la page full_chain().
    Excludes the '/' and '/chain/json' routes.
    """
    routes = []
    for rule in app.url_map.iter_rules():
        # Only include GET methods and skip static routes and excluded routes
        if (
            rule.endpoint != 'static'
            and 'GET' in rule.methods
            and str(rule) not in ['/', '/chain/json', '/health']
        ):
            routes.append({
            'endpoint': rule.endpoint,
            'rule': str(rule)
            })

    html = """
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8">
        <title>BLOCKCHAIN API Routes</title>
        <link rel="icon" type="image/svg+xml" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/icons/boxes.svg">
        <style>
            body {
                font-family: 'Courier New', Courier, monospace;
                background: #121212;
                color: #eee;
                margin: 20px;
            }
            h1 {
                text-align: center;
                color: #00ffa6;
                margin-bottom: 40px;
            }
            table {
                width: 80%;
                margin: auto;
                border-collapse: collapse;
                background: #222;
                border: 2px solid #00ffa6;
                border-radius: 10px;
                box-shadow: 0 0 10px #00ffa6;
            }
            th, td {
                padding: 1rem;
                border: 1px solid #00ffa6;
                text-align: left;
                vertical-align: top;
            }
            th {
                background-color: #00ffa6;
                color: #121212;
            }
            tr:nth-child(even) {
                background-color: #2a2a2a;
            }
            tr:nth-child(odd) {
                background-color: #1b1b1b;
            }
            a {
                color: #55ffaa;
                text-decoration: none;
                font-weight: bold;
            }
            a:hover {
                text-decoration: underline;
            }
            code {
                background: #111;
                padding: 2px 6px;
                border-radius: 4px;
                color: #00ffa6;
            }
        </style>
    </head>
    <body>
        <h1>
            Available API Routes
        </h1>
        <table>
            <thead>
                <tr>
                    <th>Path</th>
                    <th>Endpoint</th>
                </tr>
            </thead>
            <tbody>
    """

    for route in routes:
        html += f"""
            <tr>
                <td><a href="{route['rule']}"><code>{route['rule']}</code></a></td>
                <td>{route['endpoint']}</td>
            </tr>
        """

    html += """
            </tbody>
        </table>
    </body>
    </html>
    """
    return html




@app.route('/transactions/new', methods=['POST'])
def new_transaction():
    """
    Handles the creation of a new transaction and adds it to the blockchain.
    This function expects a JSON payload with the following fields:
        - sender: The address of the sender.
        - recipient: The address of the recipient.
        - amount: The amount to be transferred.
    If any required field is missing, returns a 400 error with a message.
    After adding the transaction, if the number of current transactions reaches 10 or more,
    automatically mines a new block using the proof of stake algorithm, and includes information
    about the newly mined block in the response.
    Returns:
        A JSON response containing a message about the transaction and, if applicable,
        details of the automatically mined block, along with a 201 status code.
    """
    values = request.get_json()

    required = ['sender', 'recipient', 'amount']
    if not all(k in values for k in required):
        return 'Missing values', 400

    index = blockchain.new_transaction(values['sender'], values['recipient'], values['amount'])

    response = {'message': f'Transaction added to block {index}'}

    if len(blockchain.current_transactions) >= 10:
        last_block = blockchain.last_block
        proof = blockchain.proof_of_stake(last_block)
        previous_hash = blockchain.hash(last_block)
        block = blockchain.new_block(proof, previous_hash)
        response['auto_mined_block'] = {
            'index': block['index'],
            'transactions': block['transactions'],
            'proof': block['proof'],
            'previous_hash': block['previous_hash']
        }

    return jsonify(response), 201


@app.route('/chain', methods=['GET'])
def full_chain():
    """
    Renders an HTML page displaying the entire blockchain with formatted timestamps.
    This function iterates over all blocks in the blockchain, converts each block's UNIX timestamp
    to a human-readable format, and then renders an HTML template showing all blocks and their details.
    The rendered page includes block index, timestamp, proof, previous hash, and transactions for each block.
    Returns:
        str: Rendered HTML page as a string displaying the full blockchain.
    """
    chain = []
    for block in blockchain.chain:
        b = block.copy()
        b['timestamp'] = datetime.fromtimestamp(b['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
        chain.append(b)

    html_template = '''
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8" />
        <title>Blockchain</title>
        <link rel="icon" type="image/svg+xml" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/icons/boxes.svg">
        <style>
            body {
                font-family: 'Courier New', Courier, monospace;
                background: #121212;
                color: #eee;
                margin: 20px;
            }
            h1 {
                text-align: center;
                color: #00ffa6;
                margin-bottom: 40px;
            }
            .blockchain-container {
                display: flex;
                flex-direction: column;
                gap: 20px;
                max-width: 900px;
                margin: 0 auto;
            }
            .block {
                background: #222;
                border: 2px solid #00ffa6;
                border-radius: 10px;
                padding: 20px;
                box-shadow: 0 0 10px #00ffa6;
            }
            .block h2 {
                margin-top: 0;
                color: #00ffa6;
            }
            .field {
                margin-bottom: 8px;
            }
            .field strong {
                color: #55ffaa;
            }
            pre {
                background: #111;
                padding: 10px;
                border-radius: 5px;
                overflow-x: auto;
            }
            a {
                display: inline-block;
                margin-top: 30px;
                font-size: 1rem;
                color: #55ffaa;
                text-decoration: none;
                border: 1.5px solid #55ffaa;
                padding: 8px 20px;
                border-radius: 5px;
                transition: background-color 0.3s ease;
            }
            a:hover {
                background-color: #55ffaa;
                color: #121212;
            }
        </style>
    </head>
    <body>
        <h1>Full Blockchain ({{ length }} blocks)</h1>
        <div class="blockchain-container">
            {% for block in chain %}
                <div class="block">
                    <h2>Block #{{ block.index }}</h2>
                    <div class="field"><strong>Timestamp:</strong> {{ block.timestamp }}</div>
                    <div class="field"><strong>Proof:</strong> {{ block.proof }}</div>
                    {% if block.previous_hash != '1' %}
                        <div class="field"><strong>Previous Hash:</strong> {{ block.previous_hash }}</div>
                    {% endif %}
                    <div class="field"><strong>Cumulative Hash:</strong> {{ block.cumulative_hash }}</div>
                    <div class="field"><strong>Transactions:</strong></div>
                    <ul>
                        {% for tx in block.transactions %}
                            <li>
                                {% for key, value in tx.items() %}
                                    <strong>{{ key }}:</strong> {{ value }}
                                {% endfor %}
                            </li>
                        {% endfor %}
                    </ul>
                </div>
            {% endfor %}
        </div>
        <a href="/">← Back to routes</a>
    </body>
    </html>
    '''

    return render_template_string(html_template, chain=chain, length=len(chain))

@app.route('/chain/json', methods=['GET'])
def chain_json():
    """
    Converts the blockchain into a JSON-serializable format with human-readable timestamps.
    Iterates over each block in the blockchain, formats the 'timestamp' field into a
    readable string, and constructs a list of these blocks. Returns a JSON response
    containing the formatted blockchain and its length.
    Returns:
        flask.Response: A JSON response with the blockchain data and its length.
    """
    chain = []
    for block in blockchain.chain:
        b = block.copy()
        b['timestamp'] = datetime.fromtimestamp(b['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
        chain.append(b)

    response = {
        'chain': chain,
        'length': len(chain)
    }
    return jsonify(response)


@app.route('/node/register', methods=['POST'])
def register_node_with_stake_route():
    """
    API route handler to register a new node with a specified stake.
    Expects a JSON payload with 'address' and 'stake' fields.
    If either field is missing, returns a 400 error.
    On success, registers the node and its stake in the blockchain,
    then returns a JSON response containing a confirmation message,
    the list of all registered nodes, and their corresponding stakes.
    Returns:
        tuple: (JSON response, HTTP status code)
    """
    values = request.get_json()
    address = values.get('address')
    stake = values.get('stake')

    if not address or stake is None:
        return "Missing address or stake", 400

    blockchain.register_node_with_stake(address, stake)

    response = {
        'message': 'Node registered with stake',
        'total_nodes': list(blockchain.nodes),
        'stakes': blockchain.stakes
    }
    return jsonify(response), 201


@app.route('/nodes/resolve', methods=['GET'])
def consensus():
    """
    Resolves conflicts in the blockchain using the consensus algorithm and renders an HTML page displaying the result.
    This function attempts to resolve conflicts by replacing the local blockchain with the authoritative chain from the network if necessary.
    It then prepares a human-readable HTML representation of the current blockchain, including block details and transactions, and indicates whether the chain was replaced or remains authoritative.
    Returns:
        str: Rendered HTML page as a string showing the consensus result and the current blockchain state.
    """
    replaced = blockchain.resolve_conflicts()

    chain = []
    for block in blockchain.chain:
        b = block.copy()
        b['timestamp'] = datetime.fromtimestamp(b['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
        chain.append(b)

    if replaced:
        message = "Our chain was replaced"
    else:
        message = "Our chain is authoritative"

    html_template = '''
    <!DOCTYPE html>
    <html lang="fr">
    <head>
        <meta charset="UTF-8" />
        <title>Consensus Blockchain</title>
        <link rel="icon" type="image/svg+xml" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/icons/boxes.svg">
        <style>
            body {
                font-family: 'Courier New', Courier, monospace;
                background: #121212;
                color: #eee;
                margin: 20px;
            }
            h1 {
                text-align: center;
                color: #00ffa6;
                margin-bottom: 40px;
            }
            .message {
                text-align: center;
                font-size: 1.3rem;
                margin-bottom: 30px;
                color: #55ffaa;
            }
            .blockchain-container {
                display: flex;
                flex-direction: column;
                gap: 20px;
                max-width: 900px;
                margin: 0 auto;
            }
            .block {
                background: #222;
                border: 2px solid #00ffa6;
                border-radius: 10px;
                padding: 20px;
                box-shadow: 0 0 10px #00ffa6;
            }
            .block h2 {
                margin-top: 0;
                color: #00ffa6;
            }
            .field {
                margin-bottom: 8px;
            }
            .field strong {
                color: #55ffaa;
            }
            ul {
                padding-left: 20px;
            }
            a {
                display: inline-block;
                margin-top: 30px;
                font-size: 1rem;
                color: #55ffaa;
                text-decoration: none;
                border: 1.5px solid #55ffaa;
                padding: 8px 20px;
                border-radius: 5px;
                transition: background-color 0.3s ease;
                text-align: center;
                margin-left: auto;
                margin-right: auto;
                max-width: 150px;
            }
            a:hover {
                background-color: #55ffaa;
                color: #121212;
            }
        </style>
    </head>
    <body>
        <h1>Consensus Algorithm Result</h1>
        <div class="message">{{ message }}</div>
        <div class="blockchain-container">
            {% for block in chain %}
                <div class="block">
                    <h2>Block #{{ block.index }}</h2>
                    <div class="field"><strong>Timestamp:</strong> {{ block.timestamp }}</div>
                    <div class="field"><strong>Proof:</strong> {{ block.proof }}</div>
                    {% if block.previous_hash != '1' %}
                        <div class="field"><strong>Previous Hash:</strong> {{ block.previous_hash }}</div>
                    {% endif %}
                    <div class="field"><strong>Cumulative Hash:</strong> {{ block.cumulative_hash }}</div>
                    <div class="field"><strong>Transactions:</strong></div>
                    <ul>
                        {% for tx in block.transactions %}
                            <li>
                                {% for key, value in tx.items() %}
                                    <strong>{{ key }}:</strong> {{ value }}
                                {% endfor %}
                            </li>
                        {% endfor %}
                    </ul>
                </div>
            {% endfor %}
        </div>
        <a href="/">← Back to routes</a>
    </body>
    </html>
    '''

    return render_template_string(html_template, chain=chain, message=message)


@app.route('/verify_chain', methods=['GET'])
def verify_chain():
    """
    Verifies the integrity of the blockchain by checking the hash links and cumulative hashes between blocks.
    Iterates through each block in the blockchain (except the genesis block) and performs the following checks:
    1. Ensures that the 'previous_hash' stored in the current block matches the hash of the previous block.
    2. Validates that the 'cumulative_hash' of the current block is correctly computed from the previous block's cumulative hash and the stored previous hash.
    Returns:
        str: An HTML string displaying whether the blockchain is valid or invalid, styled for user-friendly presentation.
    """

    is_valid = True
    for i in range(1, len(blockchain.chain)):
        block = blockchain.chain[i]
        prev_block = blockchain.chain[i - 1]

        expected_prev_hash = blockchain.hash(prev_block)
        stored_prev_hash = block.get('previous_hash')
        if expected_prev_hash != stored_prev_hash:
            is_valid = False
            break

        last_cumulative_hash = prev_block.get('cumulative_hash', '')
        if stored_prev_hash is None:
            stored_prev_hash = ''
        expected_cumulative = hashlib.sha256((last_cumulative_hash + stored_prev_hash).encode()).hexdigest()
        stored_cumulative = block.get('cumulative_hash')
        if expected_cumulative != stored_cumulative:
            is_valid = False
            break

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8" />
        <title>Blockchain Verification</title>
        <link rel="icon" type="image/svg+xml" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/icons/boxes.svg">
        <style>
            body {{ font-family: 'Courier New', Courier, monospace; background: #121212; color: #eee; margin: 0; height: 100vh; }}
            .center-container {{
                display: flex;
                flex-direction: column;
                justify-content: center;
                align-items: center;
                height: 100vh;
            }}
            h1 {{ color: #00ffa6; margin-bottom: 40px; }}
            .result-box {{
                background: #222;
                border: 2px solid #00ffa6;
                border-radius: 12px;
                padding: 40px 60px;
                box-shadow: 0 0 18px #00ffa6;
                text-align: center;
                margin-bottom: 30px;
            }}
            .valid {{ color: #00ffa6; font-weight: bold; font-size: 2rem; }}
            .invalid {{ color: #ff0044; font-weight: bold; font-size: 2rem; }}
            a {{ display: inline-block; font-size: 1rem; color: #55ffaa; text-decoration: none; border: 1.5px solid #55ffaa; padding: 8px 20px; border-radius: 5px; transition: background-color 0.3s ease; }}
            a:hover {{ background-color: #55ffaa; color: #121212; }}
        </style>
    </head>
    <body>
        <div class="center-container">
            <h1>Blockchain Hash Verification</h1>
            <div class="result-box">
                <span class="{cls}">{msg}</span>
            </div>
            <a href="/">← Back to routes</a>
        </div>
    </body>
    </html>
    """

    if is_valid:
        msg = "✅ Blockchain valid"
        cls = "valid"
    else:
        msg = "❌ Blockchain invalid"
        cls = "invalid"
    return html.format(msg=msg, cls=cls)



@app.route('/verify_integrity', methods=['GET'])
def verify_integrity():
    """
    Verifies the integrity of locally created blocks in the blockchain by comparing the stored Merkle root in each block
    with a newly computed Merkle root from the current operations in the database. Identifies any modified operations
    if discrepancies are found.
    Returns:
        str: An HTML string displaying a table summarizing the verification results for each block, including block index,
             stored and computed Merkle roots, validity status, and any modified operations detected.
    """
    results = []
    ops_per_block = 10
    local_node_id = node_identifier

    local_blocks = [block for block in blockchain.chain[1:] if block.get('creator_id') == local_node_id]


    for idx, block in enumerate(local_blocks): 
        block_index = block['index']
        skip_count = idx * ops_per_block 

        operations_db = list(collection.find({}, {}).sort("timestamp", 1).skip(skip_count).limit(ops_per_block))

        # Format timestamps for Merkle
        for op in operations_db:
            if isinstance(op.get('timestamp'), datetime):
                op['timestamp'] = op['timestamp'].isoformat()
            else:
                op['timestamp'] = str(op.get('timestamp'))

        # For Merkle calculation, exclude '_id' (if present)
        ops_for_merkle = []
        for op in operations_db:
            op_copy = dict(op)
            op_copy.pop('_id', None)
            ops_for_merkle.append(op_copy)

        operations_str_db = json.dumps(ops_for_merkle, sort_keys=True).encode()
        computed_tree = blockchain.compute_merkle_tree(operations_str_db)
        computed_root = computed_tree['hash'] if computed_tree else None
        stored_root = block.get('merkle_root')
        stored_tree = block.get('merkle_tree')
        valid = (computed_root == stored_root)

        modified_ops = []
        if not valid and stored_tree and computed_tree:
            def get_leaves(tree):
                if 'left' not in tree and 'right' not in tree:
                    return [tree['hash']]
                return get_leaves(tree['left']) + get_leaves(tree['right'])
            db_hashes = [hashlib.sha256(json.dumps(op, sort_keys=True).encode()).hexdigest() for op in ops_for_merkle]
            stored_hashes = get_leaves(stored_tree)
            # Only compare up to the number of db_hashes (avoid duplicated last leaf confusion)
            for idx in range(len(db_hashes)):
                if idx >= len(stored_hashes):
                    break
                if db_hashes[idx] != stored_hashes[idx]:
                    modified_ops.append(idx)
        results.append({
            'index': block_index,
            'computed_root': computed_root,
            'stored_root': stored_root,
            'valid': valid,
            'modified_ops': modified_ops,
            'operations_db': operations_db
        })

    html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8" />
        <title>Integrity Verification</title>
        <link rel="icon" type="image/svg+xml" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.10.5/icons/boxes.svg">
        <style>
            body { font-family: 'Courier New', Courier, monospace; background: #121212; color: #eee; margin: 20px; }
            h1 { text-align: center; color: #00ffa6; margin-bottom: 40px; }
            table { width: 80%; margin: auto; border-collapse: collapse; background: #222; border: 2px solid #00ffa6; border-radius: 10px; box-shadow: 0 0 10px #00ffa6; }
            th, td { padding: 1rem; border: 1px solid #00ffa6; text-align: left; }
            th { background-color: #00ffa6; color: #121212; }
            tr:nth-child(even) { background-color: #2a2a2a; }
            tr:nth-child(odd) { background-color: #1b1b1b; }
            .valid { color: #00ffa6; font-weight: bold; }
            .invalid { color: #ff0044; font-weight: bold; }
            a { display: inline-block; margin-top: 30px; font-size: 1rem; color: #55ffaa; text-decoration: none; border: 1.5px solid #55ffaa; padding: 8px 20px; border-radius: 5px; transition: background-color 0.3s ease; }
            a:hover { background-color: #55ffaa; color: #121212; }
            code { background: #111; padding: 2px 6px; border-radius: 4px; color: #00ffa6; }
            .ops-table { margin-top: 10px; margin-bottom: 20px; }
            .ops-table th, .ops-table td { font-size: 0.95em; }
        </style>
    </head>
    <body>
        <h1>Blockchain Merkle DB Verification</h1>
        <table>
            <thead>
                <tr>
                    <th>Block #</th>
                    <th>Stored Merkle Root</th>
                    <th>New Merkle Root (DB)</th>
                    <th>Status</th>
                    <th>Modified Operations</th>
                </tr>
            </thead>
            <tbody>
    """
    for res in results:
        status = "✅ Valid" if res['valid'] else "❌ Invalid"
        status_class = "valid" if res['valid'] else "invalid"
        ops_html = ""
        if not res['valid'] and res['modified_ops']:
            # Display the '_id' of each modified operation (if present)
            ids = []
            for idx in res['modified_ops']:
                op = res['operations_db'][idx] if idx < len(res['operations_db']) else None
                # Try to get '_id' or 'id', fallback to '-'
                op_id = op.get('_id') if op and '_id' in op else (op.get('id') if op and 'id' in op else '-')
                ids.append(str(op_id))
            ops_html += ", ".join(ids)
        html += f"""
            <tr>
                <td>{res['index']}</td>
                <td><code>{res['stored_root']}</code></td>
                <td><code>{res['computed_root']}</code></td>
                <td class="{status_class}">{status}</td>
                <td>{ops_html if ops_html else '-'}</td>
            </tr>
        """
    html += """
            </tbody>
        </table>
        <div style="text-align:center;">
            <a href="/">← Back to routes</a>
        </div>
    </body>
    </html>
    """
    return html


@app.route('/propose_block', methods=['POST'])
def propose_block():
    """
    Endpoint to receive a proposed block from another node.
    This function verifies the integrity of the proposed block, checks if this node is the selected validator,
    recalculates the hash of the MongoDB operations, and if valid, forges and appends the new block to the chain.
    """
    data = request.get_json()
    proposed_block = data.get('block')
    operations_str = data.get('operations_str')

    if not proposed_block or not operations_str:
        return jsonify({'message': 'Missing block or operations data'}), 400

    expected_validator_id = proposed_block.get('validator_id')

    if expected_validator_id != blockchain.node_identifier:
        return jsonify({'message': 'This node is not the current validator'}), 403

    print("[INFO] Received proposed block from another node.")

    # Recalculate the hash of the operations to verify integrity
    recalculated_hash_ops = hashlib.sha256(operations_str.encode()).hexdigest()

    transactions = proposed_block.get('transactions', [])
    if not transactions or transactions[0].get('mongo_ops_hash') != recalculated_hash_ops:
        return jsonify({'message': 'Invalid mongo_ops_hash in transactions'}), 400

    # Verify the previous_hash
    last_block = blockchain.last_block
    previous_hash = blockchain.hash(last_block)
    print(f"[DEBUG] Last block hash: {previous_hash}, Proposed block previous_hash: {proposed_block['previous_hash']}")
    if proposed_block['previous_hash'] != previous_hash:
        return jsonify({'message': 'Invalid previous hash'}), 400

    # All checks passed → create a real block with proof
    proof = blockchain.proof_of_stake(last_block, blockchain.node_identifier)
    if proof is None:
        return jsonify({'message': 'Proof of Stake failed'}), 500

    creator_id = proposed_block['creator_id']
    blockchain.current_transactions = transactions
    new_block = blockchain.new_block(proof, previous_hash, operations_str.encode(), creator_id=creator_id)
    blockchain.chain.append(new_block)

    print(f"[INFO] Forged and added block #{new_block['index']} from proposed data.")

    # Broadcast to peers
    blockchain.broadcast_block(new_block)
    print(f"[INFO] Block #{new_block['index']} broadcasted to the network.\n")

    return jsonify({'message': 'Block accepted and forged', 'index': new_block['index']}), 201


@app.route('/receive_block', methods=['POST'])
def receive_block():
    """
    Handles the reception of a new block from a peer node via a POST request.
    This function expects a JSON payload containing a 'block' object. It performs the following steps:
    1. Validates the presence of the block data.
    2. Checks if the 'previous_hash' of the received block matches the hash of the local last block.
    3. (Optional) Additional verifications can be added (e.g., proof of work, Merkle root).
    4. Appends the valid block to the local blockchain.
    5. Returns appropriate HTTP responses based on the outcome.
    Returns:
        Tuple[str, int]: A message and HTTP status code indicating the result of the operation.
    """
    data = request.get_json()
    block = data.get('block')

    if not block:
        return "Invalid block data", 400

    try:
        # Check if the block is valid with respect to the local chain
        last_block = blockchain.last_block
        if block['previous_hash'] != blockchain.hash(last_block):
            return "Invalid previous hash", 400

        # Additional verification can be added here (proof, Merkle root, etc.)

        blockchain.chain.append(block)
        print(f"[INFO] Block #{block['index']} received and appended from broadcast.")
        return "Block accepted", 200
    except Exception as e:
        print(f"[ERROR] Failed to append received block: {e}")
        return "Error processing block", 500
    

@app.route('/receive_chain', methods=['POST'])
def receive_chain():
    """
    Receives a blockchain from another node and replaces the local chain
    if the received chain is valid and longer.
    Returns:
        dict: JSON response indicating whether the chain was accepted or rejected.
    """
    data = request.get_json()

    if not data or 'chain' not in data:
        return jsonify({'message': 'Invalid data. Chain missing.'}), 400

    received_chain = data['chain']

    if not isinstance(received_chain, list):
        return jsonify({'message': 'Malformed chain data.'}), 400

    # Vérifie si la chaîne reçue est valide et plus longue
    if len(received_chain) > len(blockchain.chain) and blockchain.valid_chain(received_chain):
        blockchain.chain = received_chain
        print("[INFO] Local chain updated via /receive_chain")
        return jsonify({'message': 'Chain accepted and replaced.'}), 200
    else:
        print("[INFO] Received chain rejected via /receive_chain")
        return jsonify({'message': 'Received chain is invalid or not longer.'}), 409


@app.get("/health")
def health_check():
    """
    Performs a health check of the service.

    Returns:
        dict: A dictionary indicating the health status of the service.
    """
    return {"status": "ok"}


# ================================================================================================================================================
# ============================================================ MAIN EXECUTION ====================================================================
# ================================================================================================================================================
def delayed_start():
    """
    Delays the start of the blockchain server, prints a startup message, and starts the background mining task in a separate daemon thread.
    This function pauses execution for half a second, displays a formatted message indicating that the server is ready and mining is starting, and then launches the `background_task` function in a new daemon thread.
    """
    time.sleep(0.5)
    wait_for_nodes_ready(self_url=node_url)
    time.sleep(1)
    threading.Thread(target=background_task, daemon=True).start()

if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('-p', '--port', default=5000, type=int, help='port to listen on')
    args = parser.parse_args()
    port = args.port
    threading.Thread(target=delayed_start, daemon=True).start()
    app.run(host='0.0.0.0', port=port)