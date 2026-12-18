"""Cifratura simmetrica leggera (stdlib-only, EtM SHA-256 + HMAC-SHA256) per segreti utente a riposo.

Usata per salvare `UserRedmineSettings.api_key_encrypted` senza introdurre nuove dipendenze.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from django.conf import settings

PREFIX = "v1:"


def _derive_keys(salt: bytes) -> tuple[bytes, bytes]:
    master = settings.SECRET_KEY.encode("utf-8")
    enc_key = hashlib.pbkdf2_hmac("sha256", master, b"ctrl-enc:" + salt, 10000, dklen=32)
    mac_key = hashlib.pbkdf2_hmac("sha256", master, b"ctrl-mac:" + salt, 10000, dklen=32)
    return enc_key, mac_key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(nonce)
    stream = _keystream(enc_key, nonce, len(raw))
    ciphertext = bytes(a ^ b for a, b in zip(raw, stream, strict=True))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"{PREFIX}{token}"


def decrypt_secret(token: str) -> str:
    if not token or not token.startswith(PREFIX):
        return ""
    blob = base64.urlsafe_b64decode(token[len(PREFIX) :].encode("ascii"))
    if len(blob) < 48:
        raise ValueError("Token cifrato non valido.")
    nonce, tag, ciphertext = blob[:16], blob[16:48], blob[48:]
    enc_key, mac_key = _derive_keys(nonce)
    expected = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Verifica integrità del segreto fallita.")
    stream = _keystream(enc_key, nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream, strict=True)).decode("utf-8")
