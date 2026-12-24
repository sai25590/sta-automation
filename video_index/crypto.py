"""Passcode encryption for the prep site: AES-256-GCM with a key derived by PBKDF2-SHA256.
The browser derives the same key with WebCrypto (see prep_site/app.js)."""
import hashlib
import os

ITERATIONS = 250_000


def derive_key(passcode: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", passcode.encode("utf-8"), salt, ITERATIONS, 32)


def encrypt(key: bytes, data: bytes) -> bytes:
    """12-byte IV followed by the ciphertext and tag."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    iv = os.urandom(12)
    return iv + AESGCM(key).encrypt(iv, data, None)
