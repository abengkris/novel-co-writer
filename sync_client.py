# language: en
"""Sync client for ``.ncw/`` to ncw-cloud, end-to-end encrypted.

The flow matches what the server tests: build a local manifest, ask ``/plan``,
upload ciphertext straight to R2 through presigned URLs, then ``/commit``. The
server never sees plaintext: only ``content_id`` (a client-keyed HMAC over the
plaintext digest) and ciphertext are sent.

Transport and key derivation use the standard library only. AES-256-GCM
encryption uses the ``cryptography`` package when installed; without it the
client refuses to upload, because uploading plaintext breaks the E2EE promise.
``PlaintextCipher`` is for tests only and must be requested explicitly.

Run as a module::

    NCW_API_BASE=https://api.novelcowriter.com NCW_API_TOKEN=ncw_live_... \
    NCW_PROJECT_ID=<uuid> NCW_SYNC_PASSPHRASE=... \
    python3 -m sync_client push --project /path/to/novel
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid as uuidlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import messages
import sync_merge

# BLUEPRINT 5.1: same parameters as the TypeScript and browser implementations.
PBKDF2_ITERATIONS = 600_000
KEY_BYTES = 32
IV_BYTES = 12
GCM_TAG_BYTES = 16
MAX_FILE_BYTES = 64 * 1024 * 1024

#: HKDF labels. This is protocol, not a comment: one changed letter means
#: every file already uploaded can no longer be opened.
HKDF_INFO = {
    "project_wrap": "ncw-dek-wrap",
    "sync_index": "ncw-sync-index",
    "recovery": "ncw-recovery",
    # SyncIndexKey is now derived from the DEK, not the passphrase. If it
    # depended on the passphrase, a device recovered with a recovery code
    # would produce a different content_id for the same content, making the
    # whole manuscript look conflicted. New label, because the old key differs.
    "sync_index_from_dek": "ncw-sync-index-dek",
}

#: What is synced, relative to the project root.
SYNCED_PATTERNS = (
    "chapters/*.md",
    "scenes/*.md",
    ".ncw/project.json",
    ".ncw/codex.json",
    ".ncw/publishing.json",
)

#: Never synced: UI state, snapshot history, and secrets.
NEVER_SYNC_EXACT = (".ncw/workspace.json", ".ncw/secrets.env")
NEVER_SYNC_PREFIX = (".ncw/history/",)


# ---------------------------------------------------------------------------
# Key derivation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Subkeys:
    project_wrap_key: bytes
    sync_index_key: bytes
    recovery_key: bytes


def derive_master_key(passphrase: str, kdf_salt_b64: str, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    """Turn passphrase + account salt into a 32-byte MasterKey.

    The salt comes from ``users.kdf_salt``, issued once per account, so two
    people with the same passphrase still get different keys.
    """
    if not passphrase:
        raise ValueError("passphrase tidak boleh kosong")
    try:
        salt = base64.b64decode(kdf_salt_b64, validate=True)
    except Exception as exc:  # noqa: BLE001 - pesannya harus jelas untuk pengguna
        raise ValueError("kdf_salt bukan base64 yang sah") from exc
    if len(salt) < 16:
        raise ValueError("kdf_salt harus minimal 16 byte setelah didekode")
    if iterations < 1:
        raise ValueError("iterations harus bilangan bulat positif")
    # NFKC, same as the TypeScript-side normalization, or the keys differ.
    normalized = unicodedata_normalize(passphrase)
    return hashlib.pbkdf2_hmac("sha256", normalized.encode("utf-8"), salt, iterations, KEY_BYTES)


def unicodedata_normalize(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKC", text)


def _hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """HKDF-SHA256 (RFC 5869). The stdlib does not provide it, and this is ten lines."""
    if len(ikm) == 0:
        raise ValueError("ikm tidak boleh kosong")
    # An empty salt is treated as HashLen zero bytes, and HMAC already pads
    # short keys with zeros, so b"" and b"\x00"*32 yield the same PRK.
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    okm = b""
    block = b""
    counter = 1
    while len(okm) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        okm += block
        counter += 1
    return okm[:length]


def derive_subkeys(master_key: bytes) -> Subkeys:
    if len(master_key) != KEY_BYTES:
        raise ValueError(f"masterKey harus {KEY_BYTES} byte, bukan {len(master_key)}")
    return Subkeys(
        project_wrap_key=_hkdf_sha256(master_key, b"", HKDF_INFO["project_wrap"].encode(), KEY_BYTES),
        sync_index_key=_hkdf_sha256(master_key, b"", HKDF_INFO["sync_index"].encode(), KEY_BYTES),
        recovery_key=_hkdf_sha256(master_key, b"", HKDF_INFO["recovery"].encode(), KEY_BYTES),
    )


def sync_index_key_from_dek(dek: bytes) -> bytes:
    """SyncIndexKey from the DEK, not the passphrase.

    ``content_id`` is what the server compares to decide what changed. If the
    key depended on the passphrase, a device recovered with a recovery code
    would compute a different id for the same content, and the whole manuscript
    would be reported as conflicted — exactly what happened in drill M2.1b.

    The DEK is the project's real identity: it survives a passphrase change,
    and only its holder can derive it.
    """
    if len(dek) != KEY_BYTES:
        raise ValueError(f"dek harus {KEY_BYTES} byte, bukan {len(dek)}")
    return _hkdf_sha256(dek, b"", HKDF_INFO["sync_index_from_dek"].encode(), KEY_BYTES)


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def file_aad(project_id: str, path: str, file_uuid: str) -> bytes:
    """AAD that binds ciphertext to its slot, so files cannot be swapped."""
    if not project_id or not path or not file_uuid:
        raise ValueError("project_id, path, dan file_uuid wajib untuk AAD")
    return f"{project_id}|{path}|{file_uuid}".encode("utf-8")


def file_uuid_for(project_id: str, path: str) -> str:
    """A stable UUID per (project, path), derived so it need not be stored.

    The AAD must be identical each time the same file is re-encrypted, or old
    ciphertext cannot be opened. Deriving it from the name avoids extra state
    and still stays unknown to the server.
    """
    return str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, f"ncw:{project_id}:{path}"))


def content_id(sync_index_key: bytes, plaintext_sha256: bytes) -> str:
    """base64(HMAC-SHA256(SyncIndexKey, plaintext digest)). This is what the server sees."""
    if len(sync_index_key) != KEY_BYTES:
        raise ValueError(f"sync_index_key harus {KEY_BYTES} byte")
    if len(plaintext_sha256) != 32:
        raise ValueError("plaintext_sha256 harus 32 byte")
    return base64.b64encode(hmac.new(sync_index_key, plaintext_sha256, hashlib.sha256).digest()).decode("ascii")


# ---------------------------------------------------------------------------
# Cipher
# ---------------------------------------------------------------------------


class AesGcmCipher:
    """AES-256-GCM via ``cryptography``. A random 96-bit IV per file.

    The object format in R2 is ``IV || ciphertext || tag`` so one object carries
    everything needed to open it, without a side table.
    """

    iv_prefix_len = IV_BYTES

    def __init__(self) -> None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        except ImportError as exc:  # pragma: no cover - bergantung lingkungan
            raise RuntimeError(
                "sinkronisasi terenkripsi butuh paket 'cryptography'. "
                "Pasang dengan: pip install 'novel-co-writer[sync]'"
            ) from exc
        self._aesgcm = AESGCM

    def sealed_length(self, plaintext_len: int) -> int:
        # IV + tag live in the object; this length is what the PUT URL signs.
        return plaintext_len + IV_BYTES + GCM_TAG_BYTES

    def seal(self, dek: bytes, plaintext: bytes, aad: bytes) -> Tuple[str, str]:
        iv = os.urandom(IV_BYTES)
        ciphertext = self._aesgcm(dek).encrypt(iv, plaintext, aad)
        return base64.b64encode(iv).decode("ascii"), base64.b64encode(ciphertext).decode("ascii")

    def open(self, dek: bytes, iv_b64: str, ciphertext_b64: str, aad: bytes) -> bytes:
        return self._aesgcm(dek).decrypt(base64.b64decode(iv_b64), base64.b64decode(ciphertext_b64), aad)


class PlaintextCipher:
    """No encryption. For tests only; the client rejects it by default."""

    iv_prefix_len = 0

    def sealed_length(self, plaintext_len: int) -> int:
        return plaintext_len

    def seal(self, dek: bytes, plaintext: bytes, aad: bytes) -> Tuple[str, str]:
        return "", base64.b64encode(plaintext).decode("ascii")

    def open(self, dek: bytes, iv_b64: str, ciphertext_b64: str, aad: bytes) -> bytes:
        return base64.b64decode(ciphertext_b64)


# ---------------------------------------------------------------------------
# Local manifest
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LocalFile:
    path: str
    data: bytes
    content_id: str
    plaintext_sha256: bytes


def _is_never_synced(rel_path: str) -> bool:
    if rel_path in NEVER_SYNC_EXACT:
        return True
    return any(rel_path.startswith(prefix) for prefix in NEVER_SYNC_PREFIX)


def collect_paths(project_dir: Path) -> List[str]:
    """Relative paths that may be synced, sorted and without duplicates."""
    root = Path(project_dir)
    found: List[str] = []
    seen = set()
    for pattern in SYNCED_PATTERNS:
        for path in sorted(root.glob(pattern)):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            if _is_never_synced(rel) or rel in seen:
                continue
            seen.add(rel)
            found.append(rel)
    # Alphabetical order keeps diffs, logs, and state stable across runs.
    return sorted(found)


def build_manifest(project_dir: Path, sync_index_key: bytes) -> List[LocalFile]:
    root = Path(project_dir)
    manifest: List[LocalFile] = []
    for rel in collect_paths(root):
        data = (root / rel).read_bytes()
        if len(data) > MAX_FILE_BYTES:
            raise ValueError(f"{rel} melebihi batas {MAX_FILE_BYTES} byte")
        digest = sha256(data)
        manifest.append(LocalFile(path=rel, data=data, content_id=content_id(sync_index_key, digest), plaintext_sha256=digest))
    return manifest


# ---------------------------------------------------------------------------
# Local state (in .ncw/workspace.json, never synced)
# ---------------------------------------------------------------------------


@dataclass
class SyncState:
    base_revision: int = 0
    files: Dict[str, str] = field(default_factory=dict)  # path -> content_id terakhir yang disepakati

    @classmethod
    def load(cls, project_dir: Path) -> "SyncState":
        workspace = Path(project_dir) / ".ncw" / "workspace.json"
        doc = _read_json(workspace)
        sync = doc.get("sync") or {}
        files = sync.get("files") or {}
        return cls(base_revision=int(sync.get("baseRevision", 0)), files={str(k): str(v) for k, v in files.items()})

    def save(self, project_dir: Path) -> None:
        workspace = Path(project_dir) / ".ncw" / "workspace.json"
        doc = _read_json(workspace)
        doc["sync"] = {"baseRevision": self.base_revision, "files": dict(sorted(self.files.items()))}
        workspace.parent.mkdir(parents=True, exist_ok=True)
        tmp = workspace.with_name(workspace.name + ".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(workspace)


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------------------
# Transport HTTP
# ---------------------------------------------------------------------------


class SyncHttpError(Exception):
    def __init__(self, status: int, code: Optional[str], payload: dict) -> None:
        super().__init__(f"HTTP {status}" + (f" {code}" if code else ""))
        self.status = status
        self.code = code
        self.payload = payload


class SyncConflict(Exception):
    """There is a conflict that must not be overwritten silently."""

    def __init__(self, conflicts: Sequence[dict], latest_revision: int) -> None:
        super().__init__(f"{len(conflicts)} konflik pada revisi server {latest_revision}")
        self.conflicts = list(conflicts)
        self.latest_revision = latest_revision


def _safe_url(url: str) -> str:
    """Only https, or plain http on loopback.

    A presigned URL comes from the server; a hostile or misconfigured answer
    must not turn into a ``file://`` read or an arbitrary-host fetch.
    """
    parts = urllib.parse.urlsplit(str(url))
    host = (parts.hostname or "").lower()
    if parts.scheme == "https":
        return url
    if parts.scheme == "http" and host in ("localhost", "127.0.0.1", "::1"):
        return url
    raise ValueError(f"unsupported URL scheme: {parts.scheme or '(none)'}")


class HttpTransport:
    """A ``urllib.request`` wrapper for /plan, /commit, and presigned URLs."""

    def __init__(self, base_url: str, token: str, timeout: float = 30.0) -> None:
        self.base = _safe_url(base_url).rstrip("/")
        self.token = token
        self.timeout = timeout

    def _json(self, method: str, path: str, payload: Optional[dict] = None, device_id: Optional[str] = None) -> Tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "accept": "application/json",
            "authorization": f"Bearer {self.token}",
        }
        # Send content-type only when there is a body. A bodyless DELETE with
        # content-type: application/json makes Fastify try to parse an empty body
        # and answer 400 "malformed request" before the route runs.
        if data is not None:
            headers["content-type"] = "application/json"
        if device_id:
            headers["x-ncw-device"] = device_id
        request = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read()
                return response.status, (json.loads(body) if body else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                payload_out = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload_out = {}
            code = (payload_out.get("error") or {}).get("code")
            raise SyncHttpError(exc.code, code, payload_out) from exc

    def plan(self, project_id: str, base_revision: int, files: Sequence[dict]) -> dict:
        return self._json("POST", f"/v1/sync/{project_id}/plan", {"base_revision": base_revision, "files": list(files)})[1]

    def commit(self, project_id: str, base_revision: int, files: Sequence[dict]) -> dict:
        return self._json("POST", f"/v1/sync/{project_id}/commit", {"base_revision": base_revision, "files": list(files)})[1]

    def get_key(self, project_id: str, device_id: str) -> dict:
        return self._json("GET", f"/v1/sync/{project_id}/key", None, device_id)[1]

    def post_key(self, project_id: str, device_id: str, payload: dict) -> dict:
        return self._json("POST", f"/v1/sync/{project_id}/key", payload, device_id)[1]

    def list_devices(self, project_id: str, device_id: str) -> dict:
        return self._json("GET", f"/v1/sync/{project_id}/devices", None, device_id)[1]

    def revoke_device(self, project_id: str, device_id: str, target: str) -> dict:
        return self._json("DELETE", f"/v1/sync/{project_id}/devices/{target}", None, device_id)[1]

    def get_recovery(self, project_id: str, device_id: str) -> dict:
        return self._json("GET", f"/v1/sync/{project_id}/recovery", None, device_id)[1]

    def put_recovery(self, project_id: str, device_id: str, payload: dict) -> dict:
        return self._json("PUT", f"/v1/sync/{project_id}/recovery", payload, device_id)[1]

    def post_passphrase(self, project_id: str, device_id: str, payload: dict) -> dict:
        return self._json("POST", f"/v1/sync/{project_id}/passphrase", payload, device_id)[1]

    def put_presigned(self, url: str, headers: Dict[str, str], body: bytes) -> None:
        request = urllib.request.Request(_safe_url(url), data=body, method="PUT",
                                         headers=dict(headers))
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            if response.status not in (200, 201):
                raise SyncHttpError(response.status, "put_failed", {})

    def get_presigned(self, url: str) -> bytes:
        with urllib.request.urlopen(_safe_url(url), timeout=self.timeout) as response:
            return response.read()


# ---------------------------------------------------------------------------
# Debounce
# ---------------------------------------------------------------------------


class Debouncer:
    """Coalesce rapid triggers into one call after a delay.

    Used by the watcher: one editor save fires several events, but only one
    upload after the user stops typing is wanted.
    """

    def __init__(self, delay_seconds: float, func: Callable[[], None]) -> None:
        self._delay = delay_seconds
        self._func = func
        self._lock = threading.Lock()
        self._timer: Optional[threading.Timer] = None

    def trigger(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            timer = threading.Timer(self._delay, self._fire)
            timer.daemon = True
            self._timer = timer
            timer.start()

    def _fire(self) -> None:
        with self._lock:
            self._timer = None
        self._func()

    def cancel(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------


@dataclass
class PushSummary:
    revision: int
    uploaded: List[str] = field(default_factory=list)
    deleted: List[str] = field(default_factory=list)
    downloaded: List[str] = field(default_factory=list)
    unchanged: int = 0
    #: Conflicts merged automatically (zero words lost).
    merged: List[str] = field(default_factory=list)
    #: Conflicts that could not be merged; `<path>.conflict.md` is written for each.
    conflicted: List[str] = field(default_factory=list)


class SyncClient:
    def __init__(
        self,
        project_dir: Path,
        project_id: str,
        transport: HttpTransport,
        cipher=None,
        dek: Optional[bytes] = None,
    ) -> None:
        self.root = Path(project_dir)
        self.project_id = project_id
        self.transport = transport
        self.cipher = cipher or AesGcmCipher()
        self._dek = dek
        self._registered = False

    # The per-project DEK lives in .ncw/secrets.env, never synced.
    def dek(self) -> bytes:
        if self._dek is not None:
            return self._dek
        secrets = self.root / ".ncw" / "secrets.env"
        existing = _read_env_value(secrets, "NCW_SYNC_DEK")
        if existing:
            decoded = base64.b64decode(existing)
            if len(decoded) != KEY_BYTES:
                raise ValueError("NCW_SYNC_DEK harus 32 byte setelah didekode")
            self._dek = decoded
            return decoded
        generated = os.urandom(KEY_BYTES)
        _write_env_value(secrets, "NCW_SYNC_DEK", base64.b64encode(generated).decode("ascii"))
        self._dek = generated
        return generated

    def device_id(self) -> str:
        """A stable device name, created once per project directory.

        Not a device fingerprint: just a row name, so one device can be revoked
        without disturbing the others.
        """
        secrets = self.root / ".ncw" / "secrets.env"
        existing = _read_env_value(secrets, "NCW_SYNC_DEVICE_ID")
        if existing:
            return existing
        # Short + random prefix: unique enough, claims no identity.
        generated = "dev-" + base64.urlsafe_b64encode(os.urandom(9)).decode("ascii").rstrip("=")
        _write_env_value(secrets, "NCW_SYNC_DEVICE_ID", generated)
        return generated

    def open_key(self, passphrase: str, kdf_salt_b64: Optional[str] = None) -> bytes:
        """Open the project DEK, or create and register a new one.

        This is what lets sync be used on more than one device. Before this,
        the DEK existed only in ``.ncw/secrets.env`` on the machine that made it,
        so a second device had no way to open it.

        Order:
        1. If the DEK is already on disk, use it. No network call.
        2. Fetch the salt and wrap from the server. Any device that knows the
           passphrase derives the same ``project_wrap_key``, so another device's
           wrap can be opened here.
        3. If no wrap exists at all, create a new DEK and register it.
        """
        secrets = self.root / ".ncw" / "secrets.env"
        device = self.device_id()

        if _read_env_value(secrets, "NCW_SYNC_DEK"):
            # A device that already has the DEK: still register its wrap if
            # it has none yet. Without this step, every user who existed before
            # this feature would forever be unopenable on a second device.
            dek = self.dek()
            salt = kdf_salt_b64 or _read_env_value(secrets, "NCW_SYNC_KDF_SALT")
            if not salt:
                salt = self.transport.get_key(self.project_id, device).get("kdf_salt")
            if salt:
                self.register_wrap(passphrase, salt)
            return dek

        remote = self.transport.get_key(self.project_id, device)

        # Salt: from the server if the project has one, otherwise from the
        # argument or the local store. A different salt means a different wrap
        # key, so picking one at random on a second device locks that device
        # out of the wraps that already exist.
        remote_salt = remote.get("kdf_salt")
        if remote_salt and kdf_salt_b64 and remote_salt != kdf_salt_b64:
            # Overwriting silently would make this device use a key nobody can
            # open. Better to stop and name the cause.
            raise ValueError(
                "salt proyek di server berbeda dengan salt yang diberikan; "
                "gunakan frasa sandi proyek ini, atau kosongkan NCW_SYNC_KDF_SALT"
            )
        salt = remote_salt or kdf_salt_b64 or _read_env_value(secrets, "NCW_SYNC_KDF_SALT")
        if not salt:
            salt = base64.b64encode(os.urandom(16)).decode("ascii")

        master = derive_master_key(passphrase, salt)
        keys = derive_subkeys(master)
        cipher = self.cipher

        wrap = remote.get("wrap")
        if wrap:
            try:
                dek = cipher.open(keys.project_wrap_key, wrap["iv"], wrap["ciphertext"], self._wrap_aad())
            except Exception as exc:  # InvalidTag dan sejenisnya
                raise ValueError(
                    "frasa sandi tidak cocok dengan kunci proyek ini, "
                    "atau bungkusnya rusak; tidak ada yang diubah"
                ) from exc
            if len(dek) != KEY_BYTES:
                raise ValueError(f"DEK hasil buka harus {KEY_BYTES} byte")
            _write_env_value(secrets, "NCW_SYNC_DEK", base64.b64encode(dek).decode("ascii"))
            _write_env_value(secrets, "NCW_SYNC_KDF_SALT", salt)
            self._dek = dek
            # Register our own wrap too. Without this, this device only rides
            # on another device's wrap, and revoking that device also locks
            # this one out of its own manuscript.
            self.register_wrap(passphrase, salt)
            return dek

        # No wrap yet: this DEK becomes the project key.
        dek = os.urandom(KEY_BYTES)
        iv_b64, wrapped_b64 = cipher.seal(keys.project_wrap_key, dek, self._wrap_aad())
        try:
            self.transport.post_key(
                self.project_id,
                device,
                {"kdf_salt": salt, "device_id": device, "wrap_iv": iv_b64, "wrapped_dek": wrapped_b64},
            )
        except SyncHttpError as exc:
            # 409 salt_conflict means another device wrote a salt first.
            # Saving the local DEK now would give the project two keys.
            if exc.status == 409:
                raise ValueError(
                    "proyek ini sudah punya frasa sandi lain; jalankan ulang dengan frasa sandi yang sama"
                ) from exc
            raise
        _write_env_value(secrets, "NCW_SYNC_DEK", base64.b64encode(dek).decode("ascii"))
        _write_env_value(secrets, "NCW_SYNC_KDF_SALT", salt)
        self._dek = dek
        self._registered = True
        return dek

    def _wrap_aad(self) -> bytes:
        """AAD binding the wrap to its project, so a wrap cannot be swapped."""
        return f"ncw-dek-wrap|{self.project_id}".encode("utf-8")

    def _recovery_aad(self) -> bytes:
        """Separate AAD: a recovery wrap cannot be used as an ordinary wrap."""
        return f"ncw-recovery-wrap|{self.project_id}".encode("utf-8")

    # --- recovery code -----------------------------------------------------
    #
    # A recovery code is 20 random bytes in base32, written by the user on paper.
    # It must work when the passphrase is forgotten, so it is derived with its
    # own salt (projects.recovery_salt) and never touches kdf_salt.

    @staticmethod
    def generate_recovery_code() -> str:
        raw = os.urandom(20)
        body = base64.b32encode(raw).decode("ascii").rstrip("=")
        # Grouped four letters at a time so it can be read back from paper without error.
        return "-".join(body[i : i + 4] for i in range(0, len(body), 4))

    @staticmethod
    def normalize_recovery_code(code: str) -> str:
        cleaned = "".join(ch for ch in code.upper() if ch.isalnum())
        if len(cleaned) != 32:
            raise ValueError("kode pemulihan harus 32 karakter (tanpa tanda hubung)")
        return cleaned

    def _recovery_key(self, code: str, salt_b64: str) -> bytes:
        normalized = self.normalize_recovery_code(code)
        master = derive_master_key(normalized, salt_b64)
        return derive_subkeys(master).recovery_key

    def set_recovery(self, code: Optional[str] = None) -> str:
        """Create (or replace) a recovery code and store its wrap on the server.

        Return the code in the form the user must write down. The code itself is
        never sent to the server: only the DEK wrap under its derived key is sent.
        """
        code = code or self.generate_recovery_code()
        normalized = self.normalize_recovery_code(code)

        remote = self.transport.get_recovery(self.project_id, self.device_id())
        salt = remote.get("recovery_salt")
        if not salt:
            salt = base64.b64encode(os.urandom(16)).decode("ascii")

        key = self._recovery_key(normalized, salt)
        iv_b64, wrapped_b64 = self.cipher.seal(key, self.dek(), self._recovery_aad())
        try:
            self.transport.put_recovery(
                self.project_id,
                self.device_id(),
                {"recovery_salt": salt, "wrap_iv": iv_b64, "wrapped_dek": wrapped_b64},
            )
        except SyncHttpError as exc:
            if exc.status == 409:
                raise ValueError(
                    "proyek ini sudah punya salt pemulihan lain; kode lama tidak bisa diganti dari sini"
                ) from exc
            raise

        secrets = self.root / ".ncw" / "secrets.env"
        _write_env_value(secrets, "NCW_RECOVERY_SALT", salt)
        return code

    def recover(self, code: str) -> bytes:
        """Open the DEK with a recovery code, without the passphrase.

        This is the path used when the passphrase is lost. On success the DEK is
        saved to ``.ncw/secrets.env`` so the next sync runs normally; the user
        still needs to set a new passphrase to use another device.
        """
        remote = self.transport.get_recovery(self.project_id, self.device_id())
        salt = remote.get("recovery_salt")
        wrap = remote.get("wrap")
        if not salt or not wrap:
            raise ValueError(
                "proyek ini belum punya kode pemulihan; tidak ada yang bisa dipakai untuk memulihkan"
            )

        key = self._recovery_key(code, salt)
        try:
            dek = self.cipher.open(key, wrap["iv"], wrap["ciphertext"], self._recovery_aad())
        except Exception as exc:
            raise ValueError(
                "kode pemulihan tidak cocok dengan proyek ini; tidak ada yang diubah"
            ) from exc
        if len(dek) != KEY_BYTES:
            raise ValueError(f"DEK hasil pemulihan harus {KEY_BYTES} byte")

        secrets = self.root / ".ncw" / "secrets.env"
        _write_env_value(secrets, "NCW_SYNC_DEK", base64.b64encode(dek).decode("ascii"))
        _write_env_value(secrets, "NCW_RECOVERY_SALT", salt)
        # Also fetch the project passphrase salt. The DEK is recovered, but push
        # still derives SyncIndexKey from the passphrase, so that salt is required
        # here. If the entered passphrase is wrong, sync_index_key differs and
        # content_id no longer matches the stored one: the server answers with a
        # conflict instead of overwriting, so this mistake does not corrupt data.
        if not _read_env_value(secrets, "NCW_SYNC_KDF_SALT"):
            project_salt = self.transport.get_key(self.project_id, self.device_id()).get("kdf_salt")
            if project_salt:
                _write_env_value(secrets, "NCW_SYNC_KDF_SALT", project_salt)
        self._dek = dek
        return dek

    def list_devices(self) -> List[dict]:
        return list(self.transport.list_devices(self.project_id, self.device_id()).get("devices") or [])

    def revoke_device(self, target: str) -> bool:
        """Revoke one device. Not this device itself, and not recovery."""
        if target == "recovery":
            raise ValueError("bungkus pemulihan bukan perangkat; ganti lewat kode pemulihan")
        if target == self.device_id():
            raise ValueError(
                "ini perangkat yang sedang dipakai; mencabutnya membuat perangkat ini kehilangan akses"
            )
        result = self.transport.revoke_device(self.project_id, self.device_id(), target)
        return bool(result.get("revoked"))

    def change_passphrase(self, new_passphrase: str) -> dict:
        """Change the project passphrase without changing the content key.

        The DEK does not change, so already-encrypted text stays readable and
        the recovery wrap still works (it uses its own salt). Only the passphrase
        salt and each device's wrap change, because all are sealed under a key
        derived from the passphrase.

        This is the only way to truly lock out a device that already holds the
        DEK: once the passphrase changes, the old wrap cannot be opened with the
        new passphrase, and the new wrap exists only on devices resealed with it.
        """
        if len(new_passphrase) < 12:
            raise ValueError("frasa sandi baru minimal 12 karakter")
        if new_passphrase.strip() == "":
            raise ValueError("frasa sandi baru tidak boleh kosong")

        secrets = self.root / ".ncw" / "secrets.env"
        old_salt = _read_env_value(secrets, "NCW_SYNC_KDF_SALT")
        if not old_salt:
            old_salt = self.transport.get_key(self.project_id, self.device_id()).get("kdf_salt")
        if not old_salt:
            raise ValueError("proyek ini belum punya frasa sandi; tidak ada yang bisa diganti")

        # The DEK must already be open: otherwise there is nothing to reseal,
        # and guessing would lock every device out of its manuscript.
        dek = self.dek()

        perangkat = [d for d in self.list_devices() if d.get("kind") == "device"]
        if not perangkat:
            raise ValueError("tidak ada perangkat terdaftar untuk disegel ulang")

        new_salt = base64.b64encode(os.urandom(16)).decode("ascii")
        new_key = derive_subkeys(derive_master_key(new_passphrase, new_salt)).project_wrap_key

        wraps = []
        for d in perangkat:
            iv_b64, wrapped_b64 = self.cipher.seal(new_key, dek, self._wrap_aad())
            wraps.append({"device_id": d["device_id"], "wrap_iv": iv_b64, "wrapped_dek": wrapped_b64})

        result = self.transport.post_passphrase(
            self.project_id,
            self.device_id(),
            {"old_salt": old_salt, "new_salt": new_salt, "wraps": wraps},
        )
        # The local salt changes too, or the next push uses the old salt and
        # produces a content_id that does not match the stored one.
        _write_env_value(secrets, "NCW_SYNC_KDF_SALT", new_salt)
        return {"devices": int(result.get("devices", len(wraps)))}

    def register_wrap(self, passphrase: str, kdf_salt_b64: str) -> bool:
        """Register a wrap for the DEK this device already holds.

        Used by the first device after this feature lands: the DEK is already on
        disk but the server has no wrap, so other devices cannot open it. Returns
        True when a new wrap is created.
        """
        if self._registered:
            return False
        secrets = self.root / ".ncw" / "secrets.env"
        existing = _read_env_value(secrets, "NCW_SYNC_WRAP_REGISTERED")
        if existing == self.project_id:
            return False
        device = self.device_id()
        master = derive_master_key(passphrase, kdf_salt_b64)
        keys = derive_subkeys(master)
        iv_b64, wrapped_b64 = self.cipher.seal(keys.project_wrap_key, self.dek(), self._wrap_aad())
        try:
            result = self.transport.post_key(
                self.project_id,
                device,
                {"kdf_salt": kdf_salt_b64, "device_id": device, "wrap_iv": iv_b64, "wrapped_dek": wrapped_b64},
            )
        except SyncHttpError as exc:
            if exc.status == 409:
                raise ValueError(
                    "proyek ini sudah punya frasa sandi lain; bungkus tidak didaftarkan"
                ) from exc
            raise
        if result.get("status") in ("created", "unchanged"):
            _write_env_value(secrets, "NCW_SYNC_WRAP_REGISTERED", self.project_id)
            self._registered = True
            return True
        return False

    def push(self, sync_index_key: bytes) -> PushSummary:
        # At most two rounds: the second exists only if the first merged a
        # conflict, because file contents changed and the plan the server
        # accepted must be recomputed from the new contents.
        summary, _ = self._push_once(sync_index_key, allow_merge=True)
        return summary

    def _push_once(self, sync_index_key: bytes, *, allow_merge: bool) -> Tuple[PushSummary, bool]:
        """One push round. The second return value marks that a merge happened."""
        state = SyncState.load(self.root)
        manifest = build_manifest(self.root, sync_index_key)
        on_disk = {item.path for item in manifest}
        deleted = sorted(path for path in state.files if path not in on_disk)

        plan_files = [{"path": item.path, "content_id": item.content_id, "size_bytes": self.cipher.sealed_length(len(item.data))} for item in manifest]
        if deleted:
            plan_files.extend({"path": path, "content_id": "", "size_bytes": 0, "deleted": True} for path in deleted)

        plan = self.transport.plan(self.project_id, state.base_revision, plan_files)
        latest_revision = int(plan.get("latest_revision", state.base_revision))

        conflicts = list(plan.get("conflicts") or [])
        downloads = list(plan.get("downloads") or [])
        # A download is applied only if the local file has not changed since the
        # last sync. If the local side changed too, that is a conflict, not an overwrite.
        by_path = {item.path: item for item in manifest}
        pending_downloads: List[dict] = []
        for entry in downloads:
            path = entry["path"]
            local = by_path.get(path)
            known = state.files.get(path)
            if local is not None and known is not None and local.content_id != known:
                conflicts.append({"path": path, "server_revision": entry.get("revision"), "url": entry.get("url")})
            else:
                pending_downloads.append(entry)

        merged: List[str] = []
        conflicted: List[str] = []
        if conflicts:
            # Try to merge first: real manuscript conflicts are far more often
            # two edits in different paragraphs than clashing sentences.
            sisa = []
            for conflict in conflicts:
                if allow_merge and self._try_merge(conflict, local_by_path=by_path):
                    merged.append(conflict["path"])
                else:
                    sisa.append(conflict)
            if sisa:
                for conflict in sisa:
                    self._backup_local(conflict["path"])
                    self._write_conflict_file(conflict, local_by_path=by_path)
                    conflicted.append(conflict["path"])
                raise SyncConflict(sisa, latest_revision)

        if merged:
            # Merging means the local contents now carry the server changes, so
            # the local base moves to the server revision just read. Without this
            # step, the next commit is sent with the old base and the server
            # answers 409 even though nothing collided.
            state.base_revision = latest_revision
            state.save(self.root)
            berikut, _ = self._push_once(sync_index_key, allow_merge=False)
            berikut.merged = merged + berikut.merged
            return berikut, True

        uploaded: List[str] = []
        downloaded: List[str] = []
        dek = self.dek()
        commit_files: List[dict] = []
        upload_by_path = {entry["path"]: entry for entry in plan.get("uploads") or []}
        for item in manifest:
            entry = upload_by_path.get(item.path)
            if entry is None:
                continue
            aad = file_aad(self.project_id, item.path, file_uuid_for(self.project_id, item.path))
            iv_b64, ciphertext_b64 = self.cipher.seal(dek, item.data, aad)
            # Object format: IV || ciphertext||tag. Self-contained, no side table.
            body = (base64.b64decode(iv_b64) if iv_b64 else b"") + base64.b64decode(ciphertext_b64)
            expected = int(entry.get("size_bytes", len(body)))
            if len(body) != expected:
                raise RuntimeError(f"ukuran objek {item.path} ({len(body)}) tidak sama dengan yang ditandatangani ({expected})")
            self.transport.put_presigned(entry["url"], entry.get("headers") or {}, body)
            commit_files.append(
                {"path": item.path, "content_id": item.content_id, "ciphertext_sha256": sha256(body).hex()}
            )
            uploaded.append(item.path)

        for entry in pending_downloads:
            path = entry["path"]
            raw = self.transport.get_presigned(entry["url"])
            aad = file_aad(self.project_id, path, file_uuid_for(self.project_id, path))
            ivlen = getattr(self.cipher, "iv_prefix_len", IV_BYTES)
            iv_b64 = base64.b64encode(raw[:ivlen]).decode("ascii") if ivlen else ""
            body_b64 = base64.b64encode(raw[ivlen:]).decode("ascii")
            plaintext = self.cipher.open(dek, iv_b64, body_b64, aad)
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(plaintext)
            downloaded.append(path)

        if deleted:
            commit_files.extend({"path": path, "content_id": "", "ciphertext_sha256": ""} for path in deleted)

        if commit_files:
            result = self.transport.commit(self.project_id, state.base_revision, commit_files)
            state.base_revision = int(result.get("revision", latest_revision))
        else:
            # Nothing to send. Calling /commit with the old base only yields a
            # 409 even when the local contents already match the server, so the
            # base is set to the server revision and no request is sent.
            state.base_revision = latest_revision
        for item in manifest:
            state.files[item.path] = item.content_id
            # Base for the next round: what the server just agreed on.
            self._save_base(item.path)
        for entry in pending_downloads:
            path = entry["path"]
            if (self.root / path).exists():
                state.files[path] = content_id(sync_index_key, sha256((self.root / path).read_bytes()))
                self._save_base(path)
        for path in deleted:
            state.files.pop(path, None)
            basis = self.root / ".ncw" / "history" / (path.replace("/", "__") + ".base")
            if basis.exists():
                basis.unlink()
        state.save(self.root)

        return PushSummary(
            revision=state.base_revision,
            uploaded=uploaded,
            deleted=deleted,
            downloaded=downloaded,
            unchanged=max(0, len(manifest) - len(uploaded)),
            merged=merged,
            conflicted=conflicted,
        ), False

    def _backup_local(self, path: str) -> None:
        """Copy the local version to .ncw/history/ before anything can overwrite it."""
        source = self.root / path
        if not source.exists():
            return
        history = self.root / ".ncw" / "history"
        history.mkdir(parents=True, exist_ok=True)
        stamp = time_now_stamp()
        safe = path.replace("/", "__")
        (history / f"{safe}.{stamp}.local").write_bytes(source.read_bytes())

    def _try_merge(self, conflict: dict, *, local_by_path: Dict[str, LocalFile]) -> bool:
        """Merge one conflict when its base is known. True on success.

        The common base is the last copy both sides agreed on, stored in
        `.ncw/history/`. Without a base, a three-way merge is impossible:
        choosing one version would discard someone's writing, so the caller
        writes `.conflict.md` and stops.
        """
        path = conflict["path"]
        target = self.root / path
        local_file = local_by_path.get(path)
        if local_file is None or not target.exists():
            return False

        base_text = self._base_snapshot(path)
        if base_text is None:
            return False

        url = conflict.get("url")
        if not url:
            return False
        server = self.transport.get_presigned(url)
        if server is None:
            return False

        dek = self.dek()
        aad = file_aad(self.project_id, path, file_uuid_for(self.project_id, path))
        ivlen = getattr(self.cipher, "iv_prefix_len", IV_BYTES)
        iv_b64 = base64.b64encode(server[:ivlen]).decode("ascii") if ivlen else ""
        body_b64 = base64.b64encode(server[ivlen:]).decode("ascii")
        remote_text = self.cipher.open(dek, iv_b64, body_b64, aad)

        base_lines = base_text.decode("utf-8").splitlines(keepends=True)
        local_lines = target.read_bytes().decode("utf-8").splitlines(keepends=True)
        remote_lines = remote_text.decode("utf-8").splitlines(keepends=True)

        result = sync_merge.merge3(base_lines, local_lines, remote_lines)
        if not result.clean:
            return False

        # The merge result is written to the local file; the next upload carries
        # that merged version, not the pre-merge one.
        target.write_bytes(result.text().encode("utf-8"))
        return True

    def _base_snapshot(self, path: str) -> Optional[bytes]:
        """Common base: the file contents at the last agreed revision.

        Stored in `.ncw/history/<path>.base` on a successful commit. Deliberately
        not the `.local` copy: that is the just-edited, not-yet-agreed version,
        so using it as the base would make every edit look like a two-sided edit.
        """
        basis = self.root / ".ncw" / "history" / (path.replace("/", "__") + ".base")
        if not basis.is_file():
            return None
        return basis.read_bytes()

    def _save_base(self, path: str) -> None:
        """Save the just-committed contents as the base for the next round."""
        source = self.root / path
        if not source.exists():
            return
        history = self.root / ".ncw" / "history"
        history.mkdir(parents=True, exist_ok=True)
        (history / (path.replace("/", "__") + ".base")).write_bytes(source.read_bytes())

    def _write_conflict_file(self, conflict: dict, *, local_by_path: Dict[str, LocalFile]) -> None:
        """Write `<name>.conflict.md` holding both full versions.

        This is the last resort: merging failed, so both versions are saved side
        by side for the writer to choose from. Nothing is overwritten and nothing
        is discarded.
        """
        path = conflict["path"]
        target = self.root / path
        if not target.exists():
            return
        lokal = target.read_bytes().decode("utf-8", errors="replace")

        remote = ""
        url = conflict.get("url")
        if url:
            try:
                raw = self.transport.get_presigned(url)
                dek = self.dek()
                aad = file_aad(self.project_id, path, file_uuid_for(self.project_id, path))
                ivlen = getattr(self.cipher, "iv_prefix_len", IV_BYTES)
                iv_b64 = base64.b64encode(raw[:ivlen]).decode("ascii") if ivlen else ""
                body_b64 = base64.b64encode(raw[ivlen:]).decode("ascii")
                remote = self.cipher.open(dek, iv_b64, body_b64, aad).decode("utf-8", errors="replace")
            except Exception:  # noqa: BLE001 - tanpa versi server pun, versi lokal tetap disimpan
                remote = "(versi server tidak bisa dibaca)\n"

        name = Path(path)
        file = name.with_name(name.stem + ".conflict.md")
        content = sync_merge.conflict_file(
            lokal.splitlines(keepends=True),
            remote.splitlines(keepends=True),
            local_label="lokal",
            remote_label="server",
        )
        (self.root / file).write_text(content, encoding="utf-8")


def time_now_stamp() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _read_env_value(path: Path, key: str) -> Optional[str]:
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def _write_env_value(path: Path, key: str, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith(key + "=")]
    lines.append(f"{key}={value}")
    # Create the temp file with mode 0600 from the start: chmod after a
    # plain write leaves a window where the secret is world-readable.
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        os.chmod(str(tmp), 0o600)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    os.replace(str(tmp), str(path))


# ---------------------------------------------------------------------------
# Thin CLI
# ---------------------------------------------------------------------------


def _global_lang(argumen: Sequence[str]) -> Optional[str]:
    """Read --lang only before the subcommand.

    No other global flag exists here, and ``--project`` belongs to a
    subcommand, so the first non-flag token ends the scan.
    """
    i = 0
    while i < len(argumen):
        a = argumen[i]
        if a.startswith("--lang="):
            return a.split("=", 1)[1]
        if a == "--lang" and i + 1 < len(argumen):
            return argumen[i + 1]
        if not a.startswith("-"):
            break
        i += 1
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    argumen = list(sys.argv[1:] if argv is None else argv)
    # argparse text is parse-time: the language must be chosen first.
    messages.begin(_global_lang(argumen))
    messages.use_project(messages.project_language("."))
    parser = argparse.ArgumentParser(
        prog="sync_client", description=messages.t("help.sync.description")
    )
    parser.add_argument("--lang", help=messages.t("help.sync.lang"))
    sub = parser.add_subparsers(dest="command", required=True)
    push = sub.add_parser("push", help=messages.t("help.sync.push"))
    push.add_argument("--project", required=True, help=messages.t("help.sync.project"))
    devices = sub.add_parser("devices", help=messages.t("help.sync.devices"))
    devices.add_argument("--project", required=True, help=messages.t("help.sync.project"))
    revoke = sub.add_parser("revoke", help=messages.t("help.sync.revoke"))
    revoke.add_argument("--project", required=True, help=messages.t("help.sync.project"))
    revoke.add_argument("--device", required=True, help=messages.t("help.sync.device"))
    recovery = sub.add_parser("recovery", help=messages.t("help.sync.recovery"))
    recovery.add_argument("--project", required=True, help=messages.t("help.sync.project"))
    ganti = sub.add_parser("passphrase", help=messages.t("help.sync.passphrase"))
    ganti.add_argument("--project", required=True, help=messages.t("help.sync.project"))
    recover = sub.add_parser("recover", help=messages.t("help.sync.recover"))
    recover.add_argument("--project", required=True, help=messages.t("help.sync.project"))
    recover.add_argument("--code", required=True, help=messages.t("help.sync.code"))
    args = parser.parse_args(argumen)

    if args.command in ("devices", "revoke"):
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        missing = [n for n, v in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id)) if not v]
        if missing:
            sys.stderr.write(messages.t("sync.missing_env", names=", ".join(missing)) + "\n")
            return 2
        assert base and token and project_id
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            if args.command == "devices":
                rows = client.list_devices()
                if not rows:
                    sys.stdout.write(messages.t("sync.no_devices") + "\n")
                for row in rows:
                    tanda = messages.t("sync.this_device") if row["device_id"] == client.device_id() else ""
                    sys.stdout.write(
                        messages.t(
                            "sync.device_row",
                            device_id=row["device_id"],
                            kind=row["kind"],
                            created_at=row["created_at"],
                            mark=tanda,
                        )
                        + "\n"
                    )
                return 0
            dicabut = client.revoke_device(args.device)
            sys.stdout.write(
                messages.t("sync.revoked" if dicabut else "sync.revoke_missing", device=args.device)
                + "\n"
            )
            return 0
        except ValueError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 4

    if args.command == "passphrase":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        old = os.environ.get("NCW_SYNC_PASSPHRASE")
        baru = os.environ.get("NCW_SYNC_NEW_PASSPHRASE")
        missing = [
            n
            for n, v in (
                ("NCW_API_BASE", base),
                ("NCW_API_TOKEN", token),
                ("NCW_PROJECT_ID", project_id),
                ("NCW_SYNC_PASSPHRASE", old),
                ("NCW_SYNC_NEW_PASSPHRASE", baru),
            )
            if not v
        ]
        if missing:
            sys.stderr.write(messages.t("sync.missing_env", names=", ".join(missing)) + "\n")
            return 2
        assert base and token and project_id and old and baru
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            client.open_key(old)
            result = client.change_passphrase(baru)
        except ValueError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 4
        sys.stdout.write(
            messages.t("sync.passphrase_changed", devices=result["devices"]) + "\n"
        )
        sys.stdout.write(messages.t("sync.passphrase_warning") + "\n")
        return 0

    if args.command == "recover":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        missing = [n for n, v in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id)) if not v]
        if missing:
            sys.stderr.write(messages.t("sync.missing_env", names=", ".join(missing)) + "\n")
            return 2
        assert base and token and project_id
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            client.recover(args.code)
        except ValueError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 4
        sys.stdout.write(messages.t("sync.recovered") + "\n")
        return 0

    if args.command == "recovery":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        passphrase = os.environ.get("NCW_SYNC_PASSPHRASE")
        missing = [
            n
            for n, v in (
                ("NCW_API_BASE", base),
                ("NCW_API_TOKEN", token),
                ("NCW_PROJECT_ID", project_id),
                ("NCW_SYNC_PASSPHRASE", passphrase),
            )
            if not v
        ]
        if missing:
            sys.stderr.write(messages.t("sync.missing_env", names=", ".join(missing)) + "\n")
            return 2
        assert base and token and project_id and passphrase
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            client.open_key(passphrase)
            code = client.set_recovery()
        except ValueError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 4
        # The code is printed once, to stdout, because only the user may keep it.
        sys.stdout.write(messages.t("sync.recovery_code", code=code) + "\n")
        sys.stdout.write(messages.t("sync.recovery_keep") + "\n")
        return 0

    if args.command == "push":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        passphrase = os.environ.get("NCW_SYNC_PASSPHRASE")
        # Salt is no longer required from the environment: the server stores it
        # per project, and a second device must use that salt, not make a new one.
        salt = os.environ.get("NCW_SYNC_KDF_SALT")
        missing = [name for name, value in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id), ("NCW_SYNC_PASSPHRASE", passphrase)) if not value]
        if missing:
            sys.stderr.write(messages.t("sync.missing_env", names=", ".join(missing)) + "\n")
            return 2
        # Required variables are already checked above; this only narrows the type.
        assert base and token and project_id and passphrase
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            # open_key picks the salt (from the server if the project has one),
            # opens the existing DEK, or creates and registers a new one.
            client.open_key(passphrase, salt)
            resolved_salt = _read_env_value(client.root / ".ncw" / "secrets.env", "NCW_SYNC_KDF_SALT")
            if not resolved_salt:
                sys.stderr.write(messages.t("sync.salt_missing") + "\n")
                return 4
            # A device made before this feature has the DEK on disk but no wrap
            # on the server; without this, a second device still cannot open it.
            client.register_wrap(passphrase, resolved_salt)
            # content_id is derived from the DEK, not the passphrase, so a device
            # recovered with a recovery code recognizes the same files.
            summary = client.push(sync_index_key_from_dek(client.dek()))
        except ValueError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 5
        except SyncConflict as conflict:
            sys.stderr.write(
                messages.t("sync.conflict", count=len(conflict.conflicts)) + "\n"
            )
            for item in conflict.conflicts:
                sys.stderr.write(messages.t("sync.conflict_path", path=item.get("path")) + "\n")
            return 3
        except SyncHttpError as error:
            sys.stderr.write(messages.t("sync.failed", error=error) + "\n")
            return 4
        sys.stdout.write(
            messages.t(
                "sync.push_summary",
                revision=summary.revision,
                uploaded=len(summary.uploaded),
                deleted=len(summary.deleted),
                downloaded=len(summary.downloaded),
                unchanged=summary.unchanged,
            )
            + "\n"
        )
        return 0
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
