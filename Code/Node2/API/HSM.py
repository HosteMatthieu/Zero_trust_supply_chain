from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend
import base64


def decrypt_data(payload, private_key):
    """
    Decrypts data encrypted with a hybrid RSA and AES-GCM scheme.
    Args:
        payload: An object containing the following attributes:
            - encoding_key (str): Base64-encoded AES key, encrypted with RSA.
            - encrypted_data (str): Hex-encoded ciphertext concatenated with the GCM tag.
            - nonce (str): Hex-encoded nonce used for AES-GCM.
        private_key: An RSA private key object used to decrypt the AES key.
    Returns:
        bytes: The decrypted plaintext data.
    Raises:
        ValueError: If decryption fails due to invalid keys, corrupted data, or authentication failure.
    """
    encoding_key_bytes = base64.b64decode(payload.encoding_key)
    encrypted_data_bytes = bytes.fromhex(payload.encrypted_data)
    nonce_bytes = bytes.fromhex(payload.nonce)
    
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