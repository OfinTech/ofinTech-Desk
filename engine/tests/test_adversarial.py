"""Adversarial tests: attempts to get around the audit's fixes and the engine's standing controls.

Each test is an attack written to succeed; the assertion is that it does not. Where a probe found that an attack
*was* possible (the zero-width prefix before "=", below), the fix landed with the test. Everything runs against
throw-away engines with mocked services.
"""

from __future__ import annotations

import asyncio
import socket
import ssl
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import httpx2 as httpx

from .helpers import Harness

PW = "Correct-Horse-9"


class NetworkPolicyEvasion(unittest.TestCase):
    """URL parsing and resolution edge cases against the connection-time guard and the save-time policy."""

    def _guard(self):
        from desk_engine.egress import PrivateNetworkGuard

        seen: list[str] = []
        guard = PrivateNetworkGuard(httpx.MockTransport(lambda r: (seen.append(str(r.url)), httpx.Response(200))[1]))
        return guard, seen

    def _get(self, guard, url: str, follow: bool = False) -> int:
        async def go() -> int:
            async with httpx.AsyncClient(transport=guard, follow_redirects=follow) as c:
                return (await c.get(url)).status_code

        return asyncio.run(go())

    def test_address_notations_and_names(self) -> None:
        from desk_engine.egress import EgressBlocked

        guard, seen = self._guard()
        for url in ("http://0x7f.1/", "http://127.1/", "http://2130706433/", "http://[::ffff:7f00:1]/",
                    "http://LOCALHOST./", "http://8.8.8.8@10.0.0.1/", "http://[fe80::1%25eth0]/", "http://[::]/",
                    "http://0.0.0.0/", "http://100.100.100.100/", "http://169.254.169.254:80/latest/",
                    "http://metadata.google.internal/", "http://instance-data/", "http://ollama.lan/",
                    "http://x.home.arpa/", "http://10.0.0.1:65535/", "http://[::ffff:169.254.169.254]/"):
            with self.assertRaises(EgressBlocked, msg=url):
                self._get(guard, url)
        self.assertEqual(seen, [])

    # (an address that carries an internal IPv4 address, one that carries a public one), for each kind of relay
    RELAYED = [
        ("2002:7f00:1::", "2002:808:808::1"),                                                       # 6to4
        ("64:ff9b::a00:1", "64:ff9b::808:808"),                                                     # NAT64
        ("64:ff9b::a9fe:a9fe", "64:ff9b::101:101"),
        ("64:ff9b:1::a00:1", "64:ff9b:1::808:808"),                                                 # own NAT64 prefix: /96
        ("64:ff9b:1:fffe::c0a8:101", "64:ff9b:1:a00::808:808"),
        ("64:ff9b:1:a00:0:100::", "64:ff9b:1:808:8:800::"),                                         # /48
        ("64:ff9b:1:ab0a::1:0:0", "64:ff9b:1:ab08:8:808::"),                                        # /56
        ("64:ff9b:1:abcd:a:0:100:0", "64:ff9b:1:abcd:8:808:800:0"),                                 # /64
        ("2001:0:4136:e378:8000:63bf:f5ff:fffe", "2001:0:4136:e378:8000:63bf:f7f7:f7f7"),           # Teredo: the client
        ("2001:0:a00:1:8000:63bf:f7f7:f7f7", "2001:0:808:808:8000:63bf:f7f7:f7f7"),                 # Teredo: the server
    ]

    def test_the_ipv4_address_inside_a_relay_address_decides(self) -> None:
        from desk_engine.egress import EgressBlocked, host_internal
        from desk_engine.errors import Invalid
        from desk_engine.security import check_outbound_url

        guard, seen = self._guard()
        for internal, public in self.RELAYED:
            with self.assertRaises(EgressBlocked, msg=internal):
                self._get(guard, f"http://[{internal}]/")
            self.assertEqual(self._get(guard, f"http://[{public}]/"), 200, public)
            for address, refused in ((internal, True), (public, False)):
                answer = [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (address, 0, 0, 0))]
                with mock.patch("desk_engine.egress.socket.getaddrinfo", return_value=answer):
                    if refused:
                        with self.assertRaises(EgressBlocked, msg=address):
                            self._get(guard, "http://relayed.example.test/")
                        with self.assertRaises(Invalid, msg=address):
                            check_outbound_url("https://relayed.example.test/", allow_private=False)
                    else:
                        self.assertEqual(self._get(guard, "http://relayed.example.test/"), 200, address)
                        check_outbound_url("https://relayed.example.test/", allow_private=False)
                # a sealed server may only reach its own network, and a relay is not on it
                self.assertFalse(host_internal(address), address)
        self.assertEqual(len(seen), 2 * len(self.RELAYED))

    def test_a_name_that_resolves_to_a_private_address_is_blocked(self) -> None:
        """nip.io-style names and DNS rebinding: whatever the name, the resolved address decides."""
        from desk_engine.egress import EgressBlocked

        guard, seen = self._guard()
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 0))]
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        with mock.patch("desk_engine.egress.socket.getaddrinfo", return_value=private):
            with self.assertRaises(EgressBlocked):
                self._get(guard, "http://10.0.0.1.nip.io/")
            with self.assertRaises(EgressBlocked):
                self._get(guard, "http://rebind.attacker.test/")
        with mock.patch("desk_engine.egress.socket.getaddrinfo", return_value=public):
            self.assertEqual(self._get(guard, "http://honest.example.test/"), 200)
        # a dual answer (one public, one private record) is private
        with mock.patch("desk_engine.egress.socket.getaddrinfo", return_value=public + private):
            with self.assertRaises(EgressBlocked):
                self._get(guard, "http://dual.attacker.test/")
        self.assertEqual(seen, ["http://honest.example.test/"])

    def test_a_name_that_rebinds_after_a_public_answer_is_blocked(self) -> None:
        """The guard used to remember 'external' for 60 seconds, so a name that answered a public address and then an
        internal one was let through on the second request. Each request is judged on a fresh answer."""
        from desk_engine.egress import EgressBlocked

        guard, seen = self._guard()
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]
        metadata = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 0))]
        with mock.patch("desk_engine.egress.socket.getaddrinfo", side_effect=[public, metadata]):
            self.assertEqual(self._get(guard, "http://rebind.attacker.test/"), 200)
            with self.assertRaises(EgressBlocked):
                self._get(guard, "http://rebind.attacker.test/latest/meta-data/")
        self.assertEqual(seen, ["http://rebind.attacker.test/"])

    def test_redirect_from_a_public_host_to_a_private_one_is_blocked(self) -> None:
        from desk_engine.egress import EgressBlocked, PrivateNetworkGuard

        def inner(req: httpx.Request) -> httpx.Response:
            if req.url.host == "public.test":
                return httpx.Response(302, headers={"location": "http://10.0.0.5/secret"})
            return httpx.Response(200, text="private")

        with mock.patch("desk_engine.egress.socket.getaddrinfo", side_effect=OSError):
            with self.assertRaises(EgressBlocked):
                self._get(PrivateNetworkGuard(httpx.MockTransport(inner)), "http://public.test/", follow=True)

    def test_save_time_policy_edge_cases(self) -> None:
        from desk_engine.errors import Invalid
        from desk_engine.security import check_outbound_url

        for url in ("https://example.com@10.0.0.1/", "https://10.0.0.1/", "https://[::1]/", "https://2130706433/",
                    "https://0x7f000001/", "https://100.64.1.1/", "javascript:alert(1)", "http://example.com/",
                    "https://", "https:///path", "ftp://example.com/"):
            with self.assertRaises(Invalid, msg=url):
                check_outbound_url(url, allow_private=False)
        with mock.patch("desk_engine.security.socket.getaddrinfo",
                        return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.16.5.5", 0))]):
            with self.assertRaises(Invalid):
                check_outbound_url("https://corp-name.example/", allow_private=False)


class ConnectionsGoToTheJudgedAddress(unittest.TestCase):
    """The guard with its own transport and real sockets: no answer it has not judged is ever connected to."""

    PUBLIC = "93.184.216.34"

    def setUp(self) -> None:
        self.requests: list[tuple[str, str | None]] = []   # the Host header and the TLS server name of each request

    def _serve(self, tls: ssl.SSLContext | None = None) -> int:
        test = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:
                test.requests.append((self.headers["Host"], getattr(self.connection, "asked_for", None)))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        if tls:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def _get(self, url: str, times: int = 1) -> None:
        from desk_engine.egress import PrivateNetworkGuard

        async def go() -> None:
            async with httpx.AsyncClient(transport=PrivateNetworkGuard(None), timeout=5) as c:
                for _ in range(times):
                    self.assertEqual((await c.get(url)).status_code, 200)

        asyncio.run(go())

    def _resolver(self, *answers: list[str]):
        """Answers in turn, then the last one for ever."""
        left = list(answers)

        def getaddrinfo(host: str, port: object, *args: object, **kw: object) -> list[tuple[object, ...]]:
            ips = left.pop(0) if len(left) > 1 else left[0]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0)) for ip in ips]

        return mock.patch("desk_engine.egress.socket.getaddrinfo", side_effect=getaddrinfo)

    def _reach_the_server_at(self, *addresses: str):
        """Connections to these addresses arrive at the local server; to any other address they are refused."""
        import httpcore2 as httpcore

        self.dialled: list[str] = []
        connect = httpcore.AnyIOBackend.connect_tcp

        async def connect_tcp(backend: object, host: str, port: int, **kw: object) -> object:
            self.dialled.append(host)
            if host not in addresses:
                raise httpcore.ConnectError("refused")
            return await connect(backend, "127.0.0.1", port, **kw)

        return mock.patch.object(httpcore.AnyIOBackend, "connect_tcp", connect_tcp)

    def test_a_second_answer_that_is_internal_is_never_connected_to(self) -> None:
        from desk_engine.egress import EgressBlocked

        port = self._serve()
        with self._resolver([self.PUBLIC], ["127.0.0.1"]), self.assertRaises(EgressBlocked):
            self._get(f"http://rebind.test:{port}/")
        self.assertEqual(self.requests, [])

    def test_the_connection_goes_to_the_address_and_not_to_the_name(self) -> None:
        port = self._serve()
        with self._resolver([self.PUBLIC]), self._reach_the_server_at(self.PUBLIC):
            self._get(f"http://api.test:{port}/", times=2)
        self.assertEqual(self.dialled, [self.PUBLIC])   # the second request reuses the connection
        self.assertEqual(self.requests, [(f"api.test:{port}", None)] * 2)

    def test_the_next_address_is_tried_when_one_does_not_answer(self) -> None:
        port = self._serve()
        with self._resolver(["198.51.100.7", self.PUBLIC]), self._reach_the_server_at(self.PUBLIC):
            with mock.patch("desk_engine.egress._reaches_internal", return_value=False):   # 198.51.100.0/24 is reserved
                self._get(f"http://api.test:{port}/")
        self.assertEqual(self.dialled, ["198.51.100.7", self.PUBLIC])

    def test_a_name_that_does_not_resolve_is_an_ordinary_connection_error(self) -> None:
        from desk_engine.egress import EgressBlocked

        with mock.patch("desk_engine.egress.socket.getaddrinfo", side_effect=OSError):
            with self.assertRaises(httpx.ConnectError) as caught:
                self._get("http://nowhere.test/")
        self.assertNotIsInstance(caught.exception, EgressBlocked)

    def test_tls_names_and_checks_the_host_and_not_the_address(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            pem = self._certificate(Path(folder), "api.test")
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(pem)
            tls.sni_callback = lambda sock, name, ctx: setattr(sock, "asked_for", name)
            port = self._serve(tls)
            with mock.patch.dict("os.environ", {"SSL_CERT_FILE": str(pem)}), self._resolver([self.PUBLIC]), \
                    self._reach_the_server_at(self.PUBLIC):
                self._get(f"https://api.test:{port}/")
                with self.assertRaises(httpx.ConnectError) as caught:   # the certificate is not for this name
                    self._get(f"https://other.test:{port}/")
        self.assertIn("certificate", str(caught.exception).lower())
        self.assertEqual(self.requests, [(f"api.test:{port}", "api.test")])

    def _certificate(self, folder: Path, name: str) -> Path:
        import datetime

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID

        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        now = datetime.datetime.now(datetime.UTC)
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
                .sign(key, hashes.SHA256()))
        pem = folder / "server.pem"
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))
        return pem


class AuthenticationAndSessions(unittest.TestCase):
    """Session manipulation on the Team Server."""

    def setUp(self) -> None:
        self.h = Harness("server")
        self.c = self.h.client
        self.origin = {"origin": "https://desk.example.com"}
        r = self.c.post("/api/auth/signup", json={"email": "o@acme.test", "name": "O", "password": PW})
        self.assertEqual(r.status_code, 200, r.text)
        self.token = r.json()["token"]
        self.ws = self.c.post("/api/workspaces", json={"name": "Acme", "base_currency": "USD"}, headers=self.origin).json()["id"]

    def tearDown(self) -> None:
        self.h.close()

    def test_tampered_and_revoked_tokens(self) -> None:
        from starlette.testclient import TestClient

        anon = TestClient(self.h.app, base_url="https://desk.example.com")
        flipped = self.token[:-1] + ("a" if self.token[-1] != "a" else "b")
        for bad in (flipped, self.token.upper(), self.token + "x", self.token[:-1], "", "Bearer"):
            r = anon.get("/api/w/" + self.ws, headers={"authorization": f"Bearer {bad}"})
            self.assertEqual(r.status_code, 401, bad)
        self.assertEqual(anon.get(f"/api/w/{self.ws}?token={self.token}").status_code, 401)   # never from the query
        self.assertEqual(anon.get("/api/w/" + self.ws, headers={"authorization": f"Bearer {self.token}"}).status_code, 200)
        # after sign-out the same token is dead everywhere, cookie and bearer alike
        self.assertEqual(self.c.post("/api/auth/logout", headers=self.origin).status_code, 200)
        self.assertEqual(anon.get("/api/w/" + self.ws, headers={"authorization": f"Bearer {self.token}"}).status_code, 401)
        self.assertEqual(self.c.get("/api/w/" + self.ws).status_code, 401)

    def test_absolute_cap_and_idle_timeout_delete_the_session(self) -> None:
        from desk_engine.security import token_hash

        db = self.h.engine.db
        sid = token_hash(self.token)
        db.execute("UPDATE sessions SET last_seen = last_seen - 7200 WHERE id = ?", (sid,))
        r = self.c.get("/api/w/" + self.ws)
        self.assertEqual((r.status_code, r.json()["error"]), (401, "session_idle"))
        self.assertIsNone(db.one("SELECT 1 FROM sessions WHERE id = ?", (sid,)))   # deleted, not just refused

    def test_cookie_writes_need_the_origin_and_cannot_use_a_forged_header(self) -> None:
        body = {"name": "B", "base_currency": "USD"}
        self.assertEqual(self.c.post("/api/workspaces", json=body).status_code, 403)
        for h in ({"origin": "null"}, {"origin": "https://desk.example.com%2e"},
                  {"origin": "https://xn--desk.example.com"}, {"referer": "https://desk.example.com.attacker.test/"},
                  {"origin": "https://attacker.test", "referer": "https://desk.example.com/"}):
            self.assertEqual(self.c.post("/api/workspaces", json=body, headers=h).status_code, 403, h)
        self.assertEqual(self.c.post("/api/workspaces", json=body, headers=self.origin).status_code, 200)

    def test_a_body_that_is_not_json_is_refused_whatever_is_wrong_with_it(self) -> None:
        # malformed, not UTF-8, or nested deeper than it can be read: each is the caller's mistake (422) and never an
        # error of the server, signed in or not
        json_type = {"content-type": "application/json"}
        for raw in (b"{not json", b'{"email": "\xff"}', b"[" * 100_000 + b"]" * 100_000,
                    b'{"email": ' + b"[" * 100_000 + b"]" * 100_000 + b"}"):
            r = self.c.post("/api/auth/login", content=raw, headers=self.origin | json_type)
            self.assertEqual((r.status_code, r.json()["error"]), (422, "invalid"), raw[:20])
            r = self.c.post(f"/api/w/{self.ws}/invites", content=raw, headers=self.origin | json_type)
            self.assertEqual((r.status_code, r.json()["error"]), (422, "invalid"), raw[:20])
        self.assertEqual(self.c.get("/api/session").status_code, 200)

    def test_role_escalation_attempts(self) -> None:
        from starlette.testclient import TestClient

        inv = self.c.post(f"/api/w/{self.ws}/invites", json={"email": "v@acme.test", "role": "viewer"}, headers=self.origin).json()
        viewer = TestClient(self.h.app, base_url="https://desk.example.com")
        self.assertEqual(viewer.post("/api/auth/signup", json={"email": "v@acme.test", "name": "V", "password": PW,
                                                               "invite_token": inv["link"].rsplit("/", 1)[1]}).status_code, 200)
        vid = viewer.get("/api/session").json()["user"]["id"]
        # a viewer cannot promote herself, invite, change settings, add providers, or enable skills
        for method, path, body in (("PATCH", f"/api/w/{self.ws}/members/{vid}", {"role": "owner"}),
                                   ("POST", f"/api/w/{self.ws}/invites", {"email": "x@acme.test", "role": "admin"}),
                                   ("PATCH", f"/api/w/{self.ws}", {"name": "pwned"}),
                                   ("POST", f"/api/w/{self.ws}/providers", {"kind": "openai_compatible", "label": "x",
                                                                           "base_url": "https://llm.test/v1", "api_key": "k"}),
                                   ("PUT", f"/api/w/{self.ws}/skills/builtin:month-end-close/enabled", {"enabled": False}),
                                   ("POST", "/api/admin/users/u_x/reset-link", None)):
            r = viewer.request(method, path, json=body, headers=self.origin)
            self.assertEqual(r.status_code, 403, (method, path, r.text))
        # the oversight desk shows team activity from the audit log, which only admins read
        self.assertEqual(viewer.get(f"/api/w/{self.ws}/oversight").status_code, 403)
        self.assertEqual(viewer.get(f"/api/w/{self.ws}/audit").status_code, 403)
        self.assertEqual(self.c.get(f"/api/w/{self.ws}/oversight").status_code, 200)
        # the invite token cannot be redeemed twice or by another e-mail
        other = TestClient(self.h.app, base_url="https://desk.example.com")
        r = other.post("/api/auth/signup", json={"email": "w@acme.test", "name": "W", "password": PW,
                                                 "invite_token": inv["link"].rsplit("/", 1)[1]})
        self.assertEqual(r.status_code, 422)


class FilesAndTraversal(unittest.TestCase):
    def test_storage_keys_and_download_names(self) -> None:
        from desk_engine.errors import Invalid
        from desk_engine.storage import check_key

        for key in ("../x", "documents/../secrets", "documents/ws/..", "/etc/passwd", "documents/ws/a\\..\\b",
                    "documents/ws/%2e%2e/x", "documents/ws/" + "a" * 600, "documents/ws/a\x00b"):
            with self.assertRaises(Invalid, msg=key):
                check_key(key)
        check_key("documents/ws_1/doc_1")

        h = Harness()
        try:
            ws = h.setup_workspace(with_model=False)
            r = h.api("POST", f"/api/w/{ws}/documents", files=[("files", ('../../etc/passwd"; x=".md', b"# hi"))])
            did = r["added"][0]["id"]
            resp = h.client.get(f"/api/w/{ws}/documents/{did}/file")
            self.assertEqual(resp.status_code, 200)
            cd = resp.headers["content-disposition"]
            name = cd.split('filename="', 1)[1].rstrip('"')
            self.assertFalse(any(ch in name for ch in '/\\"\r\n;'), name)   # no path, no header break-out
            self.assertTrue(cd.startswith("attachment;"))
            self.assertEqual(h.client.get(f"/api/w/{ws}/documents/../../health").status_code, 404)
            self.assertEqual(h.client.get(f"/api/w/{ws}/documents/doc_%2e%2e/file").status_code, 404)
        finally:
            h.close()

    def test_invisible_characters_before_a_formula_prefix(self) -> None:
        from desk_engine.files.cells import csv_safe

        for v in ("﻿=1+1", "​=HYPERLINK(1)", "‌+cmd", "⁠-1", "­@SUM"):
            self.assertEqual(csv_safe(v), "'" + v, repr(v))
        for v in (" =1+1", "\n=1+1", "＝1+1", "x=1"):   # a spreadsheet reads these as text already
            self.assertEqual(csv_safe(v), v, repr(v))


class ConcurrencyAndTransactions(unittest.TestCase):
    def test_two_turns_on_one_thread_cannot_both_start(self) -> None:
        from desk_engine.errors import Conflict

        h = Harness(script=["one", "two"])
        try:
            ws = h.setup_workspace()
            t = h.api("POST", f"/api/w/{ws}/threads", json={})
            wsrow = h.engine.db.one("SELECT * FROM workspaces WHERE id = ?", (ws,))

            def both() -> list[str]:
                out = []
                for text in ("first", "second"):
                    try:
                        out.append(h.engine.agent.start_turn(wsrow, "u_local", t["id"], text))
                    except Conflict as exc:
                        out.append(exc.code or "conflict")
                return out

            result = h.client.portal.call(both)    # on the engine's own loop, back to back without yielding
            self.assertTrue(result[0].startswith("run_"))
            self.assertEqual(result[1], "thread_busy")
            self.assertEqual(h.engine.db.scalar("SELECT COUNT(*) FROM agent_runs WHERE thread_id = ?", (t["id"],)), 1)
        finally:
            h.close()

    def test_a_failed_import_leaves_nothing_behind(self) -> None:
        from desk_engine.data import store

        h = Harness()
        try:
            ws = h.setup_workspace(with_model=False)
            before = {r["name"] for r in h.engine.db.all("SELECT name FROM sqlite_master WHERE type = 'table'")}
            cols = [{"key": "c0", "name": "a", "type": "number"}, {"key": "c1", "name": "b", "type": "text"}]
            with self.assertRaises(Exception):
                store.create_dataset(h.engine, ws, name="Broken", source="csv", columns=cols,
                                     rows=[[1, "x"], [2, "y", "too", "many"]])
            after = {r["name"] for r in h.engine.db.all("SELECT name FROM sqlite_master WHERE type = 'table'")}
            self.assertEqual(after, before)                                            # no ds_* table survived
            self.assertEqual(h.engine.db.scalar("SELECT COUNT(*) FROM datasets WHERE workspace_id = ?", (ws,)), 0)
            # the connection is usable again right away
            ds = store.create_dataset(h.engine, ws, name="Good", source="csv", columns=cols, rows=[[1, "x"]])
            self.assertEqual(ds["row_count"], 1)
        finally:
            h.close()


class WebhookLeakage(unittest.TestCase):
    def test_outgoing_payloads_carry_no_credentials(self) -> None:
        from desk_engine.webhooks import _clean

        payload = {"token": "secret1", "api_key": "k", "nested": {"password": "p", "ok": 1, "Authorization": "Bearer x",
                                                                 "client_secret": "cs", "refresh_token": "rt", "X-Api-Key": "xk"},
                   "url": "https://h/x?access_token=abc#frag", "list": [{"secret_id": "sec_1", "label": "fine"}],
                   "name": "Acme", "rows": 12}
        out = _clean(payload)
        text = str(out)
        for needle in ("secret1", "Bearer x", "'k'", "'p'", "sec_1", "'cs'", "'rt'", "'xk'", "access_token", "abc"):
            self.assertNotIn(needle, text, needle)
        self.assertEqual(out["url"], "https://h/x")
        self.assertEqual(out["nested"]["ok"], 1)
        self.assertEqual((out["name"], out["rows"], out["list"][0]["label"]), ("Acme", 12, "fine"))


class MaliciousOfficeFiles(unittest.TestCase):
    """XXE: a .docx or .xlsx whose XML declares external entities and an external DTD. Nothing in the engine turns
    entity resolution off; it rests on the pinned python-docx, lxml and openpyxl keeping their safe defaults. This
    fails if an upgrade ever reads a local file into the text or fetches an address while parsing."""

    SECRET = "XXE-SECRET-7f3a"

    def setUp(self) -> None:
        import tempfile
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from pathlib import Path

        self.dir = tempfile.mkdtemp()
        secret = Path(self.dir) / "secret.txt"
        secret.write_text(self.SECRET)
        hits = self.hits = []

        class Listen(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"<!ENTITY leak 'fetched'>")

            def log_message(self, *args) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Listen)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        web = f"http://127.0.0.1:{self.server.server_port}"
        self.doctype = (f'<!DOCTYPE x SYSTEM "{web}/dtd" [<!ENTITY file SYSTEM "{secret.as_uri()}">'
                        f'<!ENTITY web SYSTEM "{web}/entity">]>')

    def tearDown(self) -> None:
        import shutil

        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _poison(self, data: bytes, member: str) -> bytes:
        """The same archive with the DOCTYPE in ``member`` and both entities where the text MARKER was."""
        import io
        import zipfile

        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                body = zin.read(item.filename)
                if item.filename == member:
                    xml = body.decode()
                    self.assertIn("MARKER", xml)
                    head, rest = xml.split("?>", 1) if xml.startswith("<?xml") else ("", xml)
                    xml = (head + "?>" if head else "") + self.doctype + rest.replace("MARKER", "MARKER &file;&web;")
                    body = xml.encode()
                zout.writestr(item, body)
        return out.getvalue()

    def _read(self, read, data: bytes) -> str:
        from desk_engine.errors import Invalid

        try:
            return repr(read(data))
        except Invalid as exc:
            return f"refused: {exc}"

    def _assert_nothing_leaked(self, text: str) -> None:
        self.assertNotIn(self.SECRET, text)
        self.assertNotIn("fetched", text)
        self.assertEqual(self.hits, [], "the parser fetched an address while reading the file")

    def test_word_document(self) -> None:
        import io

        import docx

        from desk_engine.knowledge.extract import extract

        doc, buf = docx.Document(), io.BytesIO()
        doc.add_paragraph("MARKER")
        doc.save(buf)
        data = self._poison(buf.getvalue(), "word/document.xml")
        text = self._read(lambda d: [s.text for s in extract(d, "x.docx")], data)
        self.assertIn("MARKER", text)
        self._assert_nothing_leaked(text)

    def test_excel_workbook(self) -> None:
        import io

        from openpyxl import Workbook

        from desk_engine.data.importer import read_workbook
        from desk_engine.knowledge.extract import extract

        wb, buf = Workbook(), io.BytesIO()
        wb.active["A1"] = "MARKER"
        wb.save(buf)
        data = self._poison(buf.getvalue(), "xl/sharedStrings.xml")
        for name, read in (("document upload", lambda d: [s.text for s in extract(d, "x.xlsx")]),
                           ("dataset import", lambda d: [t.raw for t in read_workbook(d, "x.xlsx")])):
            with self.subTest(name):
                text = self._read(read, data)
                self.assertIn("MARKER", text)       # read, not refused: the test would prove nothing otherwise
                self._assert_nothing_leaked(text)


if __name__ == "__main__":
    unittest.main()
