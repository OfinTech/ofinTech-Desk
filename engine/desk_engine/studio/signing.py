"""Signing an agent file, and checking one, from the command line (``python -m desk_engine agent sign|verify``).

What is signed and what a Desk answers are those of ``portable``: ``canonical_bytes`` and ``verify_signature``. This
only reads the files and says the answer in a sentence, so that a publisher does not copy Python out of the
documentation to get the signed bytes right.

The private key is read from its file and used, and nothing else: it is never printed, never written, and a key file
that other people on the machine can read is refused before it is opened.
"""

from __future__ import annotations

import base64
import json
import os
import stat
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..errors import Invalid
from ..publisher_keys import base64url, public_key
from . import portable


class SigningError(Exception):
    """A file or a key that cannot be used, said in a sentence for the person at the terminal."""


def _read_agent_file(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SigningError(f"{path} cannot be read: {exc.strerror or exc}.") from None
    except UnicodeDecodeError:
        raise SigningError(f"{path} is not UTF-8 text, so it is not an agent's file.") from None
    try:
        document = json.loads(text)
    except ValueError:
        raise SigningError(f"{path} is not JSON, so it is not an agent's file.") from None
    if not isinstance(document, dict) or document.get("format") != portable.FORMAT:
        raise SigningError(f"{path} is not an agent's file: it does not say \"format\": \"{portable.FORMAT}\".")
    return document


def _about(document: dict[str, Any]) -> tuple[str | None, str | None]:
    """The publisher the file names, or what is wrong with what it says of itself (``about``)."""
    try:
        about = portable.described(document)
    except Invalid as exc:
        wrong = "; ".join(f"{d.get('field')}: {d.get('message')}" for d in exc.details or [] if isinstance(d, dict))
        return None, f"what it says of itself is not valid ({wrong or exc.message})"
    if not about:
        return None, "it names no publisher (about.publisher), and a signature has to say who signed"
    return about["publisher"], None


def _publisher(document: dict[str, Any]) -> str | None:
    return _about(document)[0]


def _private_key(key_path: Path) -> Ed25519PrivateKey:
    try:
        mode = key_path.stat().st_mode
    except OSError as exc:
        raise SigningError(f"The key file {key_path} cannot be read: {exc.strerror or exc}.") from None
    # Windows does not keep these bits, so the check is for the systems that do.
    if os.name == "posix" and mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SigningError(f"The key file {key_path} can be read by other people on this machine, so it was not used. "
                           f"Make it yours alone (chmod 600 {key_path}) and sign again.")
    try:
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    except TypeError:
        raise SigningError(f"The key file {key_path} is protected by a password. Use a key without one, kept where "
                           "only you can read it.") from None
    except (OSError, ValueError):
        raise SigningError(f"The key file {key_path} does not hold a private key in PEM.") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise SigningError(f"The key in {key_path} is not an Ed25519 key, and agent files are signed with Ed25519.")
    return key


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def sign_file(path: Path, key_path: Path) -> str:
    """Write a ``signature`` into the agent file at ``path`` with the Ed25519 key in ``key_path`` (PEM, no password),
    replacing one it had. The signature carries the public key, so that a Desk that does not trust it can still tell
    a changed file. Returns the public key, in base64url, for the operators who are to trust it."""
    key = _private_key(key_path)
    document = _read_agent_file(path)
    _, wrong = _about(document)
    if wrong:
        raise SigningError(f"{path} was not signed: {wrong}.")
    document.pop("signature", None)
    public = _b64(key.public_key().public_bytes_raw())
    document["signature"] = {"algorithm": "ed25519", "value": _b64(key.sign(portable.canonical_bytes(document))),
                             "public_key": public}
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return public


def _publisher_key(value: str) -> str:
    """A public key as given on the command line: the key itself (PEM, or its 32 bytes in base64url), or a file
    that holds it."""
    candidate = Path(value)
    try:
        text = candidate.read_text(encoding="utf-8") if candidate.is_file() else value
    except OSError as exc:
        raise SigningError(f"The publisher key file {value} cannot be read: {exc.strerror or exc}.") from None
    except UnicodeDecodeError:
        raise SigningError(f"The publisher key file {value} is not text. Give the public key in PEM (openssl pkey "
                           "-pubout writes it), or its 32 bytes in base64url.") from None
    try:
        public_key(text)
    except (ValueError, TypeError):
        raise SigningError("The publisher key is not an Ed25519 public key (PEM, or its 32 bytes in base64url), nor "
                           "a file that holds one.") from None
    return text


def _why_invalid(document: dict[str, Any], trusted: str | None) -> str:
    sig = document.get("signature")
    publisher, wrong = _about(document)
    if wrong:
        return f"{wrong}."
    if (not isinstance(sig, dict) or set(sig) - {"algorithm", "value", "public_key"}
            or sig.get("algorithm") != "ed25519" or not isinstance(sig.get("value"), str)):
        return "its \"signature\" is not an Ed25519 signature as an agent file writes one."
    try:
        if len(base64url(sig["value"])) != 64:
            return "its signature does not have the length of an Ed25519 signature."
    except ValueError:
        return "its signature is not written in base64url."
    if trusted is not None:
        return (f"the signature is not that of the key trusted for {publisher}. The file was changed after it was "
                "signed, or it was not signed by them.")
    return ("the signature is not that of the key the file carries. The file was changed after it was signed, or "
            "the key was replaced.")


def verify_file(path: Path, trusted_publishers: dict[str, str], publisher_key: str | None = None) -> tuple[str, str]:
    """What a Desk trusting ``trusted_publishers`` answers for the file at ``path``, and why, in a sentence.
    ``publisher_key`` is a key trusted for the publisher the file names, in place of one held for them."""
    document = _read_agent_file(path)
    publisher = _publisher(document)
    trusted = dict(trusted_publishers)
    if publisher_key is not None and publisher is not None:
        trusted[publisher] = _publisher_key(publisher_key)
    answer = portable.verify_signature(document, trusted)
    held = trusted.get(publisher) if publisher else None
    if answer == portable.SIGNED_VERIFIED:
        why = f"signed by {publisher}, with the key trusted for them."
    elif answer == portable.UNSIGNED:
        why = "the file has no signature."
    elif answer == portable.SIGNED_UNTRUSTED:
        carried = isinstance(document.get("signature"), dict) and document["signature"].get("public_key")
        why = (f"the file is signed, but no key is trusted for {publisher}. "
               + ("It matches the key the file carries, which shows only that it was not changed since: anybody can "
                  "write both. " if carried else "")
               + "Pass the publisher's key with --publisher-key=<key>, or name it in DESK_STUDIO_TRUSTED_PUBLISHERS.")
    else:
        why = _why_invalid(document, held)
    return answer, why
