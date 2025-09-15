from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding
import os
import hmac
import hashlib
import base64



#Static HMAC key
_hmac_key = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff")

def calcul_hmac(nonce: bytes, encrypted_data: bytes, encoding_key: bytes) -> str:
    """Compute HMAC over nonce + encrypted data"""
    message = nonce + encrypted_data + encoding_key
    mac = hmac.new(_hmac_key, message, hashlib.sha256).digest()
    return mac.hex()

def encrypt_data(data: bytes, pubkey_pem: bytes) -> dict:
    """Encrypt data with AES-GCM and encrypt the AES key using the server's RSA public key (given in PEM format)."""
    aes_key = os.urandom(32)
    aesgcm = AESGCM(aes_key)

    nonce = os.urandom(12)
    encrypted_text = aesgcm.encrypt(nonce, data, None)

    public_key = serialization.load_pem_public_key(pubkey_pem)

    encrypted_key = public_key.encrypt(
        aes_key,
        padding.OAEP(
            mgf=padding.MGF1(hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None
        )
    )

    hmac_value = calcul_hmac(nonce, encrypted_text, encrypted_key)
    #print(f"\n\nAES KEY : {aes_key.hex()}\n\n")
    return {
        "nonce": nonce.hex(),
        "encrypted data": encrypted_text.hex(),
        "encoding_key": base64.b64encode(encrypted_key).decode(),
        "hmac": hmac_value
    }

