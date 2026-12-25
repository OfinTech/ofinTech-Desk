"""Engine settings, read once from the environment.

Two modes share one code base:

* ``desktop`` — started by the desktop app as a local sidecar. Binds to 127.0.0.1 only, one local
  user, authenticated with a per-launch token the desktop app passes in ``DESK_LOCAL_TOKEN``.
* ``server`` — the Team Server. Accounts, invitations, roles, webhooks for WhatsApp and Telegram.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ConfigError

VERSION = "1.6.0"


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, default)
    value = value.strip()
    # A value that is only an inline comment is treated as empty.
    return "" if value.startswith("#") else value


def _bool(name: str, default: bool) -> bool:
    raw = _env(name)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


IDLE_MIN, IDLE_MAX = 30, 45   # the inactivity window an operator may choose on a Team Server, in minutes


def _idle_minutes(value: int, mode: str) -> int:
    """The inactivity window is a security setting with a bounded range: an operator may lengthen it to 45 minutes
    for a team that needs it, never beyond, and may not shorten it below 30 or switch it off on a server."""
    if mode == "desktop":
        return value
    if value < IDLE_MIN or value > IDLE_MAX:
        clamped = max(IDLE_MIN, min(IDLE_MAX, value)) if value else IDLE_MIN
        logging.getLogger("desk").warning("DESK_SESSION_IDLE_MINUTES=%s is outside %s-%s; using %s", value, IDLE_MIN, IDLE_MAX, clamped)
        return clamped
    return value


def _hours(name: str, default: int, mode: str, lo: int, hi: int) -> int:
    """An absolute session lifetime in hours, bounded on a Team Server. ``DESK_SESSION_DAYS`` from earlier releases
    is still read (days × 24) so an existing install keeps working, with a warning to move to hours."""
    raw = _env(name, "")
    if not raw and name == "DESK_SESSION_HOURS" and _env("DESK_SESSION_DAYS", ""):
        days = _minutes_or_days("DESK_SESSION_DAYS", "0")
        logging.getLogger("desk").warning("DESK_SESSION_DAYS is replaced by DESK_SESSION_HOURS; using %s hours", days * 24 if days else default)
        raw = str(days * 24) if days else ""
    if raw and not raw.isdigit():
        raise ConfigError(f"{name} must be a whole number of hours, not {raw!r}.")
    value = int(raw) if raw else default
    if mode == "desktop":
        return value
    if value < lo or value > hi:
        clamped = max(lo, min(hi, value)) if value else default
        logging.getLogger("desk").warning("%s=%s is outside %s-%s; using %s", name, value, lo, hi, clamped)
        return clamped
    return value


def _minutes_or_days(name: str, default: str) -> int:
    """A session limit: whole and never negative. These two knobs gate signing in, so a typo must stop
    the engine with a readable reason rather than lock everybody out or quietly remove the limit."""
    raw = _env(name, default)
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number of minutes or days, not {raw!r}.") from None
    if value < 0:
        raise ConfigError(f"{name} cannot be negative; use 0 to turn the limit off.")
    return value


def _bounded(name: str, default: int, lo: int, hi: int) -> int:
    """A whole number an operator may set within a range. One that is not a number stops the engine with a readable
    reason; one outside the range is brought to the nearer end of it, with a warning."""
    raw = _env(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, not {raw!r}.") from None
    if value < lo or value > hi:
        clamped = max(lo, min(hi, value))
        logging.getLogger("desk").warning("%s=%s is outside %s-%s; using %s", name, value, lo, hi, clamped)
        return clamped
    return value


def _retry_after(name: str, default: tuple[int, int], lo: int, hi: int) -> tuple[int, int]:
    """The seconds from a failure to the second try and to the third: two whole numbers, e.g. ``300,1800``."""
    raw = _env(name)
    if not raw:
        return default
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) != len(default) or not all(p.isdigit() for p in parts):
        raise ConfigError(f"{name} must be two whole numbers of seconds with a comma between them, such as "
                          f"{default[0]},{default[1]}, not {raw!r}.")
    waits = [int(p) for p in parts]
    clamped = [max(lo, min(hi, w)) for w in waits]
    if clamped != waits:
        logging.getLogger("desk").warning("%s=%s is outside %s-%s; using %s,%s", name, raw, lo, hi, *clamped)
    return clamped[0], clamped[1]


def _trusted_publishers(name: str) -> dict[str, str]:
    """The publishers of agent files this Desk trusts, each with its Ed25519 public key (PEM, or its 32 bytes in
    base64url): a JSON object, or ``Publisher=key`` pairs with commas between them. A key that is not one stops the
    engine here, by the publisher's name, and not later when somebody opens a file."""
    from .publisher_keys import public_key

    raw = _env(name)
    if not raw:
        return {}
    out: dict[str, str] = {}
    if raw.startswith("{"):
        try:
            parsed = json.loads(raw)
        except ValueError as exc:
            raise ConfigError(f"{name} must be a JSON object, or Publisher=key pairs with commas between them.") from exc
        if not isinstance(parsed, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()):
            raise ConfigError(f"{name} must give each publisher's name a public key, both as text.")
        pairs = list(parsed.items())
    else:
        pairs = []
        for item in filter(None, (part.strip() for part in raw.split(","))):
            if "=" not in item:
                raise ConfigError(f"{name}: write each entry as Publisher=public_key.")
            pairs.append(tuple(item.split("=", 1)))
    for publisher, key in pairs:
        publisher, key = publisher.strip(), key.strip()
        if not publisher or not key:
            raise ConfigError(f"{name}: every entry needs a publisher's name and a public key.")
        if publisher in out:
            raise ConfigError(f"{name} names the publisher {publisher!r} twice.")
        try:
            public_key(key)
        except (ValueError, TypeError) as exc:
            raise ConfigError(f"{name}: the key for {publisher!r} is not an Ed25519 public key "
                              "(PEM, or its 32 bytes in base64url).") from exc
        out[publisher] = key
    return out


# The range an operator may set each bound of the Agent Studio in (docs/agent-studio/14-deployment.md).
STUDIO_TESTS_AT_ONCE = (1, 32)
STUDIO_TESTS_KEPT = (1, 200)
STUDIO_RUN_SECONDS = (300, 7 * 24 * 3600)     # five minutes to a week
STUDIO_TEST_SECONDS = (60, 24 * 3600)         # a minute to a day
STUDIO_RETRY_AFTER = (10, 24 * 3600)          # each wait: ten seconds to a day
STUDIO_TEAM_STEPS_AT_ONCE = (1, 12)           # 12 is the most steps a plan holds (studio/config.MAX_TEAM_STEPS)


@dataclass(frozen=True)
class Settings:
    mode: str
    data_dir: Path
    host: str
    port: int
    public_url: str
    site_url: str
    master_key: bytes
    local_token: str
    open_signup: bool
    allow_stdio_mcp: bool
    allow_private_network_urls: bool
    ui_dir: Path | None
    session_hours: int = 12         # absolute lifetime of an interactive session (Team Server: 1 to 24)
    admin_session_hours: int = 8    # … for a person who is admin or owner anywhere (Team Server: 1 to session_hours)
    reauth_minutes: int = 10        # how recently a person must have proved who they are for a high-risk action
    session_idle_minutes: int = 30  # sign out after this long with no activity (Team Server: 30 to 45; 0 = never)
    max_upload_mb: int = 25
    knowledge_cache_mb: int = 512    # memory for cached embedding matrices across all workspaces (0 = no limit)
    whatsapp_graph_version: str = "v26.0"
    log_level: str = "info"
    extra: dict[str, str] = field(default_factory=dict)
    storage: dict[str, Any] = field(default_factory=lambda: {"kind": "local", "encrypt": True})
    sealed: bool = False                     # DESK_SEALED: no connection outside the private network (egress.py)
    # DESK_AGENTS_STOPPED: the operator's stop. No agent of any workspace runs while it is set, and no screen and
    # no route lifts it (studio/governance.py).
    agents_stopped: bool = False
    egress_allow: tuple[str, ...] = ()       # DESK_EGRESS_ALLOW: hosts a sealed server may still reach
    # The Agent Studio's bounds. The defaults are the values it was built and tested with. The pages say the values
    # that are set.
    studio_tests_at_once: int = 4            # DESK_STUDIO_TESTS_AT_ONCE: tests under way on a Desk at the same moment
    studio_tests_kept: int = 20              # DESK_STUDIO_TESTS_KEPT: the newest tests kept for an agent
    studio_run_seconds: int = 24 * 3600      # DESK_STUDIO_RUN_SECONDS: a real run still open this long is ended
    studio_test_seconds: int = 3600          # DESK_STUDIO_TEST_SECONDS: and a test
    # DESK_STUDIO_RETRY_AFTER: seconds from a failure to the second try, and to the third. One fewer than the tries
    # (studio/schedule.MAX_ATTEMPTS).
    studio_retry_after: tuple[int, int] = (300, 1800)
    studio_team_steps_at_once: int = 3       # DESK_STUDIO_TEAM_STEPS_AT_ONCE: steps of one team's run under way at once
    # DESK_TRUSTED_PROXIES: the proxies whose X-Forwarded-For names the client. Never "anyone": a header a client
    # writes itself would then decide the address every per-address limit counts and the audit log records.
    trusted_proxies: str = "127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7"
    studio_trusted_publishers: dict[str, str] = field(default_factory=dict)

    @property
    def is_desktop(self) -> bool:
        return self.mode == "desktop"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "desk.sqlite3"

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def oauth_redirect_uri(self) -> str:
        return f"{self.public_url.rstrip('/')}/oauth/callback"


def _decode_key(raw: str) -> bytes:
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except (ValueError, TypeError) as exc:  # pragma: no cover - defensive
        raise ConfigError("DESK_MASTER_KEY must be base64 (32 bytes)") from exc
    if len(key) != 32:
        raise ConfigError("DESK_MASTER_KEY must decode to exactly 32 bytes")
    return key


def _secret(name: str) -> str:
    """NAME or NAME_FILE (Docker secrets)."""
    path = _env(name + "_FILE")
    if path:
        try:
            return Path(path).read_text().strip()
        except OSError as exc:
            raise ConfigError(f"{name}_FILE points to a file that cannot be read") from exc
    return _env(name)


def storage_settings() -> dict[str, Any]:
    kind = _env("DESK_STORAGE", "local").lower()
    if kind not in {"local", "s3"}:
        raise ConfigError("DESK_STORAGE must be 'local' or 's3'")
    out: dict[str, Any] = {"kind": kind, "encrypt": _bool("DESK_STORAGE_ENCRYPTION", True),
                           "allow_plaintext": _bool("DESK_STORAGE_ALLOW_PLAINTEXT", False)}
    if kind == "s3":
        endpoint = _env("DESK_S3_ENDPOINT")
        out.update(endpoint=endpoint, bucket=_env("DESK_S3_BUCKET"), region=_env("DESK_S3_REGION", "us-east-1"),
                   access_key=_secret("DESK_S3_ACCESS_KEY"), secret_key=_secret("DESK_S3_SECRET_KEY"),
                   prefix=_env("DESK_S3_PREFIX"), path_style=_bool("DESK_S3_PATH_STYLE", bool(endpoint)),
                   create_bucket=_bool("DESK_S3_CREATE_BUCKET", False), sse=_env("DESK_S3_SSE"))
        if not out["bucket"] or not out["access_key"] or not out["secret_key"]:
            raise ConfigError("DESK_STORAGE=s3 needs DESK_S3_BUCKET, DESK_S3_ACCESS_KEY and DESK_S3_SECRET_KEY")
    return out


def load_settings(env_overrides: dict[str, str] | None = None) -> Settings:
    if env_overrides:
        os.environ.update(env_overrides)
    mode = _env("DESK_MODE", "desktop").lower()
    if mode not in {"desktop", "server"}:
        raise ConfigError("DESK_MODE must be 'desktop' or 'server'")

    default_dir = Path.home() / ".ofintech-desk" if mode == "desktop" else Path("/var/lib/ofintech-desk")
    data_dir = Path(_env("DESK_DATA_DIR") or default_dir).expanduser()

    host = _env("DESK_HOST", "127.0.0.1")
    if mode == "desktop" and host not in {"127.0.0.1", "localhost", "::1"}:
        raise ConfigError("desktop mode only binds to the loopback interface")
    port = int(_env("DESK_PORT", "0" if mode == "desktop" else "8700"))

    raw_key = _secret("DESK_MASTER_KEY")  # or DESK_MASTER_KEY_FILE (a Docker secret)
    dev = _bool("DESK_DEV", False)
    if dev and mode == "server":
        raise ConfigError("DESK_DEV is for development on one computer; remove it from a Team Server's settings.")
    if raw_key:
        master_key = _decode_key(raw_key)
    elif dev:
        # development only: a key stored next to the data, never used in a packaged build
        key_file = data_dir / "dev-master.key"
        data_dir.mkdir(parents=True, exist_ok=True)
        if not key_file.exists():
            key_file.write_text(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
            key_file.chmod(0o600)
        master_key = _decode_key(key_file.read_text().strip())
    else:
        raise ConfigError(
            "DESK_MASTER_KEY is required (32 random bytes, base64). The desktop app provides it "
            "from the operating system's secure storage; on a server generate it with "
            "`python -m desk_engine keygen`."
        )

    local_token = _env("DESK_LOCAL_TOKEN")
    if mode == "desktop" and len(local_token) < 32:
        if dev:
            local_token = local_token or "dev-local-token-" + "0" * 32
        else:
            raise ConfigError("DESK_LOCAL_TOKEN (32+ characters) is required in desktop mode")

    public_url = _env("DESK_PUBLIC_URL")
    if not public_url:
        if mode == "server":
            raise ConfigError("DESK_PUBLIC_URL is required in server mode, e.g. https://desk.example.com")
    elif mode == "server" and not public_url.startswith("https://") and not _bool("DESK_ALLOW_HTTP", False):
        raise ConfigError("DESK_PUBLIC_URL must be an https:// address on a Team Server (session cookies are Secure). "
                          "Set DESK_ALLOW_HTTP=true only for a test install on a private network.")
        public_url = ""  # filled in by the app once the port is known

    site_url = _env("DESK_SITE_URL").strip().rstrip("/")
    if site_url and not re.match(r"^https?://[^/\s]+$", site_url):
        raise ConfigError("DESK_SITE_URL is the origin of the public website, e.g. https://ofintech.ai")
    if site_url and mode == "server" and not site_url.startswith("https://") and not _bool("DESK_ALLOW_HTTP", False):
        raise ConfigError("DESK_SITE_URL must be an https:// address on a Team Server")

    ui = _env("DESK_UI_DIR")
    ui_dir = Path(ui) if ui else None

    return Settings(
        mode=mode,
        data_dir=data_dir,
        host=host,
        port=port,
        public_url=public_url,
        site_url=site_url,
        master_key=master_key,
        local_token=local_token,
        open_signup=_bool("DESK_OPEN_SIGNUP", False),
        allow_stdio_mcp=_bool("DESK_ALLOW_STDIO_MCP", mode == "desktop"),
        allow_private_network_urls=_bool("DESK_ALLOW_PRIVATE_URLS", mode == "desktop"),
        ui_dir=ui_dir,
        session_hours=_hours("DESK_SESSION_HOURS", 12, mode, 1, 24),
        admin_session_hours=_hours("DESK_ADMIN_SESSION_HOURS", 8, mode, 1, 24),
        reauth_minutes=max(1, min(60, _minutes_or_days("DESK_REAUTH_MINUTES", "10") or 10)),
        session_idle_minutes=_idle_minutes(_minutes_or_days("DESK_SESSION_IDLE_MINUTES", "30"), mode),
        max_upload_mb=int(_env("DESK_MAX_UPLOAD_MB", "25")),
        knowledge_cache_mb=int(_env("DESK_KNOWLEDGE_CACHE_MB", "512")),
        whatsapp_graph_version=_env("DESK_WHATSAPP_GRAPH_VERSION", "v26.0"),
        log_level=_env("DESK_LOG_LEVEL", "info"),
        storage=storage_settings(),
        sealed=_bool("DESK_SEALED", False),
        agents_stopped=_bool("DESK_AGENTS_STOPPED", False),
        egress_allow=tuple(h.strip().lower() for h in _env("DESK_EGRESS_ALLOW", "").split(",") if h.strip()),
        studio_tests_at_once=_bounded("DESK_STUDIO_TESTS_AT_ONCE", Settings.studio_tests_at_once,
                                      *STUDIO_TESTS_AT_ONCE),
        studio_tests_kept=_bounded("DESK_STUDIO_TESTS_KEPT", Settings.studio_tests_kept, *STUDIO_TESTS_KEPT),
        studio_run_seconds=_bounded("DESK_STUDIO_RUN_SECONDS", Settings.studio_run_seconds, *STUDIO_RUN_SECONDS),
        studio_test_seconds=_bounded("DESK_STUDIO_TEST_SECONDS", Settings.studio_test_seconds, *STUDIO_TEST_SECONDS),
        studio_retry_after=_retry_after("DESK_STUDIO_RETRY_AFTER", Settings.studio_retry_after, *STUDIO_RETRY_AFTER),
        studio_team_steps_at_once=_bounded("DESK_STUDIO_TEAM_STEPS_AT_ONCE", Settings.studio_team_steps_at_once,
                                           *STUDIO_TEAM_STEPS_AT_ONCE),
        trusted_proxies=_env("DESK_TRUSTED_PROXIES", "") or Settings.trusted_proxies,
        studio_trusted_publishers=_trusted_publishers("DESK_STUDIO_TRUSTED_PUBLISHERS"),
    )
