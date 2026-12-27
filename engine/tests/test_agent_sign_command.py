"""``python -m desk_engine agent sign`` and ``agent verify`` (issue #249): an agent file signed and checked from the
command line, in place of the Python one-liner in docs/agent-studio/07-agent-configuration-schema.md.

What is signed and what a Desk answers stay those of ``studio/portable.py``; these tests hold the command to them,
and to the private key being used and nothing else. Every name and key is made up, and every key is made for the test.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from desk_engine.__main__ import main
from desk_engine.studio import portable

ABOUT = {"id": "treasury-watcher", "version": "1.0.0", "category": "treasury", "publisher": "Acme Treasury",
         "language": "en"}


def an_agent_file(about: dict[str, Any] | None = ABOUT) -> dict[str, Any]:
    document: dict[str, Any] = {"format": portable.FORMAT, "format_version": portable.FORMAT_VERSION,
                                "config": {"name": "Treasury watcher", "description": "Watches the bank balance."}}
    if about is not None:
        document["about"] = dict(about)
    return document


def pem(key: Any) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def public_b64(key: Ed25519PrivateKey) -> str:
    return base64.urlsafe_b64encode(key.public_key().public_bytes_raw()).decode("ascii")


class AgentCommand(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.key = Ed25519PrivateKey.generate()
        self.key_path = self.write_key(self.key)
        self.file = self.dir / "treasury-watcher.agent.json"
        self.file.write_text(json.dumps(an_agent_file()), encoding="utf-8")
        env = mock.patch.dict(os.environ)        # restored after the test, whatever it sets
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DESK_STUDIO_TRUSTED_PUBLISHERS", None)

    def write_key(self, key: Any, name: str = "publisher-key.pem", mode: int = 0o600) -> Path:
        path = self.dir / name
        path.write_bytes(pem(key))
        path.chmod(mode)
        return path

    def run_command(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        code: Any = 0
        with contextlib.redirect_stdout(out):
            try:
                main(list(argv))
            except SystemExit as exc:
                code = exc.code
        if isinstance(code, str):           # a message given to SystemExit is printed and exits with 1
            out.write(code)
            code = 1
        return int(code or 0), out.getvalue()

    def sign(self, *extra: str) -> tuple[int, str]:
        return self.run_command("agent", "sign", str(self.file), "--key", str(self.key_path), *extra)

    def verify(self, *extra: str) -> tuple[int, str]:
        return self.run_command("agent", "verify", str(self.file), *extra)

    def document(self) -> dict[str, Any]:
        return json.loads(self.file.read_text(encoding="utf-8"))


class Sign(AgentCommand):
    def test_the_signature_is_the_one_a_desk_verifies_and_signing_twice_gives_one_answer(self) -> None:
        code, out = self.sign()
        self.assertEqual(0, code, out)
        first = self.document()["signature"]
        self.assertEqual("ed25519", first["algorithm"])
        self.assertEqual(public_b64(self.key), first["public_key"])
        self.assertIn(public_b64(self.key), out)
        self.assertEqual("verified", portable.verify_signature(self.document(), {"Acme Treasury": public_b64(self.key)}))

        self.assertEqual(0, self.sign()[0])
        self.assertEqual(first, self.document()["signature"])

    def test_the_private_key_is_never_printed_nor_written_into_the_file(self) -> None:
        code, out = self.sign()
        self.assertEqual(0, code, out)
        raw = self.key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                     serialization.NoEncryption())
        written = self.file.read_text(encoding="utf-8")
        for secret in (pem(self.key).decode(), base64.urlsafe_b64encode(raw).decode().rstrip("="),
                       base64.b64encode(raw).decode().rstrip("="), raw.hex(), "PRIVATE KEY"):
            self.assertNotIn(secret, out)
            self.assertNotIn(secret, written)

    @unittest.skipUnless(os.name == "posix", "Windows does not keep group and other permission bits")
    def test_a_key_file_other_people_can_read_is_refused_before_anything_is_signed(self) -> None:
        before = self.file.read_text(encoding="utf-8")
        for mode in (0o644, 0o640, 0o604):
            self.key_path.chmod(mode)
            code, out = self.sign()
            self.assertEqual(1, code)
            self.assertIn("can be read by other people", out)
            self.assertIn("chmod 600", out)
            self.assertEqual(before, self.file.read_text(encoding="utf-8"))

    def test_a_key_that_is_not_ed25519_is_refused(self) -> None:
        self.key_path = self.write_key(ec.generate_private_key(ec.SECP256R1()), "ec.pem")
        code, out = self.sign()
        self.assertEqual(1, code)
        self.assertIn("not an Ed25519 key", out)
        self.assertNotIn("signature", self.document())

    def test_a_file_that_names_no_publisher_or_is_no_agent_file_is_not_signed(self) -> None:
        self.file.write_text(json.dumps(an_agent_file(about=None)), encoding="utf-8")
        code, out = self.sign()
        self.assertEqual(1, code)
        self.assertIn("names no publisher", out)

        self.file.write_text(json.dumps(an_agent_file(about=ABOUT | {"id": "x"})), encoding="utf-8")
        code, out = self.sign()
        self.assertEqual(1, code)
        self.assertIn("about.id", out)

        self.file.write_text(json.dumps({"name": "not an agent"}), encoding="utf-8")
        code, out = self.sign()
        self.assertEqual(1, code)
        self.assertIn("is not an agent's file", out)

    def test_a_file_that_is_not_utf8_text_is_refused_in_a_sentence(self) -> None:
        self.file.write_bytes(b"\xff\xfe" + json.dumps(an_agent_file()).encode("utf-16-le"))
        for run in (self.sign, self.verify):
            code, out = run()
            self.assertEqual(1, code)
            self.assertIn("is not UTF-8 text", out)


class Verify(AgentCommand):
    def test_verified_with_the_publishers_key_given_or_held_and_only_then_exit_zero(self) -> None:
        self.assertEqual(0, self.sign()[0])
        code, out = self.verify(f"--publisher-key={public_b64(self.key)}")
        self.assertEqual((0, "verified"), (code, out.split(":")[0]), out)
        self.assertIn("Acme Treasury", out)

        key_file = self.dir / "acme.pub"
        key_file.write_bytes(self.key.public_key().public_bytes(serialization.Encoding.PEM,
                                                                serialization.PublicFormat.SubjectPublicKeyInfo))
        self.assertEqual(0, self.verify(f"--publisher-key={key_file}")[0])

        os.environ["DESK_STUDIO_TRUSTED_PUBLISHERS"] = f"Acme Treasury={public_b64(self.key)}"
        self.assertEqual(0, self.verify()[0])

    def test_a_public_key_that_starts_with_a_dash_is_given_with_an_equals_sign(self) -> None:
        # About 1 base64url key in 64 starts with "-"; "--publisher-key <key>" would read it as an option.
        while not public_b64(key := Ed25519PrivateKey.generate()).startswith("-"):
            pass
        self.key_path = self.write_key(key, name="dash-key.pem")
        code, out = self.sign()
        self.assertEqual(0, code, out)
        self.assertIn(public_b64(key), out)
        code, out = self.verify(f"--publisher-key={public_b64(key)}")
        self.assertEqual((0, "verified"), (code, out.split(":")[0]), out)

    def test_untrusted_when_no_key_is_held_for_the_publisher_and_says_why(self) -> None:
        self.assertEqual(0, self.sign()[0])
        code, out = self.verify()
        self.assertEqual(1, code)
        self.assertTrue(out.startswith("untrusted:"), out)
        self.assertIn("no key is trusted for Acme Treasury", out)
        self.assertIn("--publisher-key", out)

    def test_a_changed_file_or_another_key_is_invalid_and_says_why(self) -> None:
        self.assertEqual(0, self.sign()[0])
        changed = self.document()
        changed["config"]["name"] = "Treasury watcheX"
        self.file.write_text(json.dumps(changed), encoding="utf-8")
        code, out = self.verify(f"--publisher-key={public_b64(self.key)}")
        self.assertEqual(1, code)
        self.assertTrue(out.startswith("invalid:"), out)
        self.assertIn("changed after it was signed", out)

        code, out = self.verify()           # no trusted key: held against the key the file carries
        self.assertEqual(1, code)
        self.assertTrue(out.startswith("invalid:"), out)
        self.assertIn("the key the file carries", out)

        self.assertEqual(0, self.sign()[0])
        code, out = self.verify(f"--publisher-key={public_b64(Ed25519PrivateKey.generate())}")
        self.assertEqual(1, code)
        self.assertIn("not signed by them", out)

    def test_what_is_not_a_signature_is_invalid_with_its_reason(self) -> None:
        for signature, reason in (({"algorithm": "rsa", "value": "AAAA"}, "not an Ed25519 signature"),
                                  ({"algorithm": "ed25519", "value": "abc"}, "length"),
                                  ({"algorithm": "ed25519", "value": "not base64url!"}, "base64url")):
            self.file.write_text(json.dumps(an_agent_file() | {"signature": signature}), encoding="utf-8")
            code, out = self.verify()
            self.assertEqual(1, code)
            self.assertTrue(out.startswith("invalid:"), out)
            self.assertIn(reason, out)

    def test_an_unsigned_file_is_none_and_not_zero(self) -> None:
        code, out = self.verify()
        self.assertEqual((1, "none"), (code, out.split(":")[0]))

    def test_a_publisher_key_that_is_not_one_is_refused(self) -> None:
        self.assertEqual(0, self.sign()[0])
        code, out = self.verify("--publisher-key=not-a-key")
        self.assertEqual(1, code)
        self.assertIn("not an Ed25519 public key", out)

    def test_a_publisher_key_file_in_binary_der_is_refused_in_a_sentence(self) -> None:
        self.assertEqual(0, self.sign()[0])
        der = self.dir / "publisher.der"
        der.write_bytes(self.key.public_key().public_bytes(serialization.Encoding.DER,
                                                           serialization.PublicFormat.SubjectPublicKeyInfo))
        code, out = self.verify(f"--publisher-key={der}")
        self.assertEqual(1, code)
        self.assertIn("is not text", out)

    def test_usage_is_shown_for_anything_else(self) -> None:
        for argv in (("agent",), ("agent", "verify"), ("agent", "seal", str(self.file))):
            code, out = self.run_command(*argv)
            self.assertEqual(1, code)
            self.assertIn("usage: desk_engine agent sign", out)
        code, out = self.run_command("agent", "sign", str(self.file))
        self.assertEqual(1, code)
        self.assertIn("--key", out)


if __name__ == "__main__":
    unittest.main()
