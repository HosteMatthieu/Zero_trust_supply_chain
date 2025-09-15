from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def decrypt_data(encrypted_data_bytes, encoding_key_bytes, nonce_bytes, private_key):
    """
    Decrypts data encrypted with AES-GCM and an AES key encrypted with RSA-OAEP.

    Args:
        encrypted_data_bytes (bytes): Encrypted data (ciphertext + tag at the end).
        encoding_key_bytes (bytes): AES key encrypted with the RSA public key.
        nonce_bytes (bytes): Nonce used for AES-GCM.
        private_key: RSA private key to decrypt the AES key.

    Returns:
        bytes: Decrypted data.
    """
    # Separate the tag and the ciphertext
    tag_bytes = encrypted_data_bytes[-16:]
    ciphertext = encrypted_data_bytes[:-16]

    # Decrypt the AES key using the RSA private key
    decrypted_encoding_key = private_key.decrypt(
        encoding_key_bytes,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None
        )
    )

    # Decrypt the data using AES-GCM
    aes_cipher = Cipher(
        algorithms.AES(decrypted_encoding_key),
        modes.GCM(nonce_bytes, tag_bytes),
        backend=default_backend()
    )
    decryptor = aes_cipher.decryptor()
    decrypted_data = decryptor.update(ciphertext) + decryptor.finalize()

    return decrypted_data

def encrypt_data_AES(data: bytes, public_key: bytes) -> dict:
    """
    Encrypts data using AES-GCM and encrypts the AES key with an RSA public key.
    Args:
        data (bytes): The plaintext data to encrypt.
        public_key (bytes): The RSA public key used to encrypt the AES key.
    Returns:
        dict: A dictionary containing:
            - "encrypted_data" (bytes): The AES-GCM encrypted data.
            - "nonce" (bytes): The random nonce used for AES-GCM encryption.
            - "encoding_key" (str): The base64-encoded RSA-encrypted AES key.
    Raises:
        Any exceptions raised by the cryptography library during encryption.
    """
    aes_key = os.urandom(32)
    aesgcm = AESGCM(aes_key)

    nonce = os.urandom(12)
    encrypted_data = aesgcm.encrypt(nonce, data, None)

    encrypted_aes_key = public_key.encrypt(
        aes_key,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None
        )
    )

    return {
        "encrypted_data": encrypted_data,
        "nonce": nonce,
        "encoding_key": encrypted_aes_key
    }