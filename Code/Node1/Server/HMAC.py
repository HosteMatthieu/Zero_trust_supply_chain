import hashlib
import hmac

#Static HMAC key
_hmac_key = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff")

def calcul_hmac(nonce: bytes, encrypted_data: bytes, encoding_key: bytes) -> str:
    """
    Calculates the HMAC (Hash-based Message Authentication Code) for the given nonce and encrypted data using SHA-256.

    Args:
        nonce (bytes): A unique nonce value to be included in the HMAC computation.
        encrypted_data (bytes): The encrypted data to be authenticated.

    Returns:
        str: The hexadecimal representation of the computed HMAC.

    Note:
        The function uses a secret key `_hmac_key` and the SHA-256 hash function to compute the HMAC.
    """
    message = nonce + encrypted_data + encoding_key
    mac = hmac.new(_hmac_key, message, hashlib.sha256).digest()
    return mac.hex()


def verify_hmac(nonce: bytes, encrypted_data: bytes, encoding_key: bytes, hmac_received: str) -> bool:
    """
    Verifies the integrity and authenticity of encrypted data using HMAC.

    Args:
        nonce (bytes): A unique nonce value used in the HMAC calculation.
        encrypted_data (bytes): The encrypted data whose integrity is to be verified.
        hmac_received (str): The HMAC value received for verification.

    Returns:
        bool: True if the calculated HMAC matches the received HMAC, False otherwise.
    """
    hmac_calculated = calcul_hmac(nonce, encrypted_data, encoding_key)
    return hmac.compare_digest(hmac_received, hmac_calculated)