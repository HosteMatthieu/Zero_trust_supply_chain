Guide to Launching the Secured Supply Chain Simulation Project

Welcome! Follow this step-by-step guide!



Step 1: Create 3 Virtual Machines named:
- Node1
- Node2
- Node3
You have to install all of this on it :
fastapi[all]
pydantic
python-dateutil
cryptography
motor
pymongo
flask
requests
psutil
paho-mqtt



Step 2: Start MongoDB on Each VM
MongoDB couldn't be installed directly, so we’re using Docker. On each VM, open a terminal and run:
- docker start mongodb
- docker exec -it mongodb mongo
- use secured_supply_chain
- show collections
You should see a collection named NodeX.

Step 3: Share the Code Folder with Each VM
You have a folder containing three subfolders (Node1, Node2, Node3). You need to share the right subfolder with each machine:
In the terminal, use this command (adjust for each node):
- sudo mount -t vboxsf Node1 Bureau/Project
Also make sure the VM settings are correctly configured under Shared Folder, pointing to the proper folder location on your host machine.


Step 4: Make a Few Edits (on ALL VMs)
Apply the following changes on all three VMs:
- In blockchain/data/node.json: update the "address" field for each node with the correct IPs.
- In blockchain/blockchain.py:
	Line 32: update the correct file path.
	Line 743: set the correct URL for the current machine.
- In API/api.py:
	Line 179: set your desired queue timeout for the API.


Step 5: Launch the Project
On each VM, open a terminal and run:
- cd Bureau/Project
- python3 project_launcher.py
Pro Tip: Start all 3 VMs within 200 seconds to keep them synchronized.
Need more time? You can increase the timeout in blockchain.py at line 107.


Step 6: Interact with the Program
Once running, you’ll see server logs in the terminal. Type command to view available actions.
You can also check detailed logs in:
- API → api_output.log
- Blockchain → log_output.log
Web interfaces:
- API → http://127.0.0.1:8000
- Blockchain → http://127.0.0.1:5000


Step 7: Add Raspberry Pi Clients
For each Raspberry Pi:
- Copy the Raspberry folder onto the device.
- In client.py, update line 13 with the IP address of the server it should connect to.
- To launch the Raspberry client code:
	cd Desktop/Raspberry
	source venv/bin/activate
	python client.py
You’ll see live logs of the communication between the client and the server in the terminal.


Bonus: Readability & Support
All functions are commented to help you understand and adapt the code easily.


Got stuck? Reach out:
matthieu.hoste@student.junia.com

Happy simulating!

