"""The Ed25519 public keys a Desk trusts for publishers of agent files, as they are written down.

Read in two places: when the settings are loaded, so that a key that is not one stops the engine where the operator
can see it, and when a file's signature is checked (``studio/portable.py``).
"""

from __future__ import annotations

import base64
import re

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

_BASE64URL = re.compile(r"[A-Za-z0-9_-]+={0,2}")


def base64url(text: str) -> bytes:
    """Base64url, with or without its padding. Anything else is refused: the decoder alone passes over a letter that
    is not of the alphabet, and two different texts would then be one key or one signature."""
    text = text.strip()
    if not _BASE64URL.fullmatch(text):
        raise ValueError("not base64url")
    bare = text.rstrip("=")
    return base64.urlsafe_b64decode(bare + "=" * (-len(bare) % 4))


def public_key(raw: str) -> Ed25519PublicKey:
    """An Ed25519 public key as an operator or a file writes one: PEM, or its 32 bytes in base64url. ValueError for
    anything else, a key of another kind included."""
    text = raw.strip()
    if text.startswith("-----BEGIN "):
        try:
            loaded = serialization.load_pem_public_key(text.encode("utf-8"))
        except UnsupportedAlgorithm as exc:
            raise ValueError("not an Ed25519 public key") from exc
        if not isinstance(loaded, Ed25519PublicKey):
            raise ValueError("not an Ed25519 public key")
        return loaded
    key_bytes = base64url(text)
    if len(key_bytes) != 32:
        raise ValueError("an Ed25519 public key is 32 bytes")
    return Ed25519PublicKey.from_public_bytes(key_bytes)
