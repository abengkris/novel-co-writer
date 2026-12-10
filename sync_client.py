"""Klien sinkronisasi ``.ncw/`` ke ncw-cloud, terenkripsi ujung ke ujung.

Alur yang dijalankan sama dengan yang diuji di server: susun manifes lokal, minta
``/plan``, unggah ciphertext langsung ke R2 lewat URL presigned, lalu ``/commit``.
Server tidak pernah melihat plaintext: yang dikirim hanya ``content_id`` (HMAC
ber-kunci klien atas digest plaintext) dan ciphertext.

Transport dan turunan kunci memakai standard library saja. Enkripsi AES-256-GCM
memakai paket ``cryptography`` bila terpasang; tanpa itu klien menolak mengunggah,
karena mengunggah plaintext bertentangan dengan janji E2EE. ``PlaintextCipher``
hanya untuk pengujian dan harus diminta secara eksplisit.

Jalankan sebagai modul::

    NCW_API_BASE=https://api.novelcowriter.com NCW_API_TOKEN=ncw_live_... \
    NCW_PROJECT_ID=<uuid> NCW_SYNC_PASSPHRASE=... \
    python3 -m sync_client push --project /jalur/ke/novel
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
import urllib.request
import uuid as uuidlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import sync_merge

# BLUEPRINT 5.1: parameter yang sama dengan implementasi TypeScript dan browser.
PBKDF2_ITERATIONS = 600_000
KEY_BYTES = 32
IV_BYTES = 12
GCM_TAG_BYTES = 16
MAX_FILE_BYTES = 64 * 1024 * 1024

#: Label HKDF. Ini bagian protokol, bukan komentar: satu huruf berubah berarti
#: semua berkas yang sudah diunggah tidak bisa dibuka lagi.
HKDF_INFO = {
    "project_wrap": "ncw-dek-wrap",
    "sync_index": "ncw-sync-index",
    "recovery": "ncw-recovery",
    # SyncIndexKey kini diturunkan dari DEK, bukan dari frasa sandi. Kalau ia
    # bergantung pada frasa sandi, perangkat yang pulih dengan kode pemulihan
    # menghasilkan content_id yang berbeda untuk isi yang sama, sehingga seluruh
    # manuskrip tampak berkonflik. Label baru, karena kunci lamanya berbeda.
    "sync_index_from_dek": "ncw-sync-index-dek",
}

#: Yang disinkronkan, relatif terhadap akar proyek.
SYNCED_PATTERNS = (
    "chapters/*.md",
    "scenes/*.md",
    ".ncw/project.json",
    ".ncw/codex.json",
    ".ncw/publishing.json",
)

#: Yang tidak pernah disinkronkan: state UI, riwayat snapshot, dan rahasia.
NEVER_SYNC_EXACT = (".ncw/workspace.json", ".ncw/secrets.env")
NEVER_SYNC_PREFIX = (".ncw/history/",)


# ---------------------------------------------------------------------------
# Turunan kunci
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Subkeys:
    project_wrap_key: bytes
    sync_index_key: bytes
    recovery_key: bytes


def derive_master_key(passphrase: str, kdf_salt_b64: str, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    """passphrase + salt akun menjadi MasterKey 32 byte.

    Salt berasal dari ``users.kdf_salt``, diterbitkan sekali per akun, sehingga
    dua orang dengan passphrase sama tetap mendapat kunci berbeda.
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
    # NFKC, sama dengan normalisasi di sisi TypeScript, kalau tidak kunci berbeda.
    normalized = unicodedata_normalize(passphrase)
    return hashlib.pbkdf2_hmac("sha256", normalized.encode("utf-8"), salt, iterations, KEY_BYTES)


def unicodedata_normalize(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKC", text)


def _hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    """HKDF-SHA256 (RFC 5869). Stdlib tidak menyediakannya, dan ini sepuluh baris."""
    if len(ikm) == 0:
        raise ValueError("ikm tidak boleh kosong")
    # Salt kosong diperlakukan sebagai HashLen byte nol, dan HMAC sudah memad
    # kunci pendek dengan nol, jadi b"" dan b"\x00"*32 menghasilkan PRK yang sama.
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
    """SyncIndexKey dari DEK, bukan dari frasa sandi.

    ``content_id`` adalah yang dibandingkan server untuk memutuskan apa yang berubah.
    Kalau kuncinya bergantung pada frasa sandi, perangkat yang pulih memakai kode
    pemulihan akan menghitung id berbeda untuk isi yang sama, dan seluruh manuskrip
    dilaporkan sebagai konflik — persis yang terjadi di drill M2.1b.

    DEK adalah identitas proyek yang sebenarnya: ia bertahan saat frasa sandi
    diganti, dan hanya pemegangnya yang bisa menurunkannya.
    """
    if len(dek) != KEY_BYTES:
        raise ValueError(f"dek harus {KEY_BYTES} byte, bukan {len(dek)}")
    return _hkdf_sha256(dek, b"", HKDF_INFO["sync_index_from_dek"].encode(), KEY_BYTES)


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def file_aad(project_id: str, path: str, file_uuid: str) -> bytes:
    """AAD yang mengikat ciphertext ke slotnya, supaya berkas tidak bisa ditukar."""
    if not project_id or not path or not file_uuid:
        raise ValueError("project_id, path, dan file_uuid wajib untuk AAD")
    return f"{project_id}|{path}|{file_uuid}".encode("utf-8")


def file_uuid_for(project_id: str, path: str) -> str:
    """UUID stabil per (proyek, path), diturunkan agar tidak perlu disimpan.

    AAD harus sama setiap kali berkas yang sama dienkripsi ulang, kalau tidak
    ciphertext lama tidak bisa dibuka. Menurunkannya dari nama menghindari state
    tambahan dan tetap tidak diketahui server.
    """
    return str(uuidlib.uuid5(uuidlib.NAMESPACE_URL, f"ncw:{project_id}:{path}"))


def content_id(sync_index_key: bytes, plaintext_sha256: bytes) -> str:
    """base64(HMAC-SHA256(SyncIndexKey, digest plaintext)). Ini yang dilihat server."""
    if len(sync_index_key) != KEY_BYTES:
        raise ValueError(f"sync_index_key harus {KEY_BYTES} byte")
    if len(plaintext_sha256) != 32:
        raise ValueError("plaintext_sha256 harus 32 byte")
    return base64.b64encode(hmac.new(sync_index_key, plaintext_sha256, hashlib.sha256).digest()).decode("ascii")


# ---------------------------------------------------------------------------
# Cipher
# ---------------------------------------------------------------------------


class AesGcmCipher:
    """AES-256-GCM lewat ``cryptography``. IV acak 96-bit per berkas.

    Format objek di R2 adalah ``IV || ciphertext || tag`` supaya satu objek cukup
    membawa semua yang dibutuhkan untuk membukanya, tanpa tabel samping.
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
        # IV + tag ikut di objek; panjang inilah yang ditandatangani di URL PUT.
        return plaintext_len + IV_BYTES + GCM_TAG_BYTES

    def seal(self, dek: bytes, plaintext: bytes, aad: bytes) -> Tuple[str, str]:
        iv = os.urandom(IV_BYTES)
        ciphertext = self._aesgcm(dek).encrypt(iv, plaintext, aad)
        return base64.b64encode(iv).decode("ascii"), base64.b64encode(ciphertext).decode("ascii")

    def open(self, dek: bytes, iv_b64: str, ciphertext_b64: str, aad: bytes) -> bytes:
        return self._aesgcm(dek).decrypt(base64.b64decode(iv_b64), base64.b64decode(ciphertext_b64), aad)


class PlaintextCipher:
    """Tanpa enkripsi. Hanya untuk pengujian; klien menolaknya secara default."""

    iv_prefix_len = 0

    def sealed_length(self, plaintext_len: int) -> int:
        return plaintext_len

    def seal(self, dek: bytes, plaintext: bytes, aad: bytes) -> Tuple[str, str]:
        return "", base64.b64encode(plaintext).decode("ascii")

    def open(self, dek: bytes, iv_b64: str, ciphertext_b64: str, aad: bytes) -> bytes:
        return base64.b64decode(ciphertext_b64)


# ---------------------------------------------------------------------------
# Manifes lokal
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
    """Path relatif yang boleh disinkronkan, terurut dan tanpa duplikat."""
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
    # Urut alfabetis supaya diff, log, dan state stabil antar-jalan.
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
# State lokal (di .ncw/workspace.json, tidak pernah disinkronkan)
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
    """Ada konflik yang tidak boleh ditimpa diam-diam."""

    def __init__(self, conflicts: Sequence[dict], latest_revision: int) -> None:
        super().__init__(f"{len(conflicts)} konflik pada revisi server {latest_revision}")
        self.conflicts = list(conflicts)
        self.latest_revision = latest_revision


class HttpTransport:
    """Pembungkus ``urllib.request`` untuk /plan, /commit, dan URL presigned."""

    def __init__(self, base_url: str, token: str, timeout: float = 30.0) -> None:
        self.base = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _json(self, method: str, path: str, payload: Optional[dict] = None, device_id: Optional[str] = None) -> Tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "accept": "application/json",
            "authorization": f"Bearer {self.token}",
        }
        # Hanya kirim content-type bila memang ada body. DELETE tanpa body disertai
        # content-type: application/json membuat Fastify mencoba mem-parse body kosong
        # dan menjawab 400 "malformed request" sebelum rute dijalankan.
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
        request = urllib.request.Request(url, data=body, method="PUT", headers=dict(headers))
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            if response.status not in (200, 201):
                raise SyncHttpError(response.status, "put_failed", {})

    def get_presigned(self, url: str) -> bytes:
        with urllib.request.urlopen(url, timeout=self.timeout) as response:
            return response.read()


# ---------------------------------------------------------------------------
# Debounce
# ---------------------------------------------------------------------------


class Debouncer:
    """Menggabungkan pemicu beruntun menjadi satu panggilan setelah jeda.

    Dipakai watcher: satu penyimpanan editor memicu beberapa event, tetapi yang
    diinginkan hanya satu unggahan setelah pengguna berhenti mengetik.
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
# Klien
# ---------------------------------------------------------------------------


@dataclass
class PushSummary:
    revision: int
    uploaded: List[str] = field(default_factory=list)
    deleted: List[str] = field(default_factory=list)
    downloaded: List[str] = field(default_factory=list)
    unchanged: int = 0
    #: Konflik yang berhasil digabung otomatis (nol kata hilang).
    merged: List[str] = field(default_factory=list)
    #: Konflik yang tidak bisa digabung; `<path>.conflict.md` ditulis untuk tiap ini.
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

    # DEK per proyek disimpan di .ncw/secrets.env, tidak pernah disinkronkan.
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
        """Nama perangkat yang stabil, dibuat sekali per direktori proyek.

        Bukan sidik jari perangkat: hanya nama baris, supaya satu perangkat bisa
        dicabut tanpa mengganggu yang lain.
        """
        secrets = self.root / ".ncw" / "secrets.env"
        existing = _read_env_value(secrets, "NCW_SYNC_DEVICE_ID")
        if existing:
            return existing
        # Prefix pendek + acak: cukup unik, tidak mengklaim identitas apa pun.
        generated = "dev-" + base64.urlsafe_b64encode(os.urandom(9)).decode("ascii").rstrip("=")
        _write_env_value(secrets, "NCW_SYNC_DEVICE_ID", generated)
        return generated

    def open_key(self, passphrase: str, kdf_salt_b64: Optional[str] = None) -> bytes:
        """Buka DEK proyek, atau buat dan daftarkan yang baru.

        Inilah yang membuat sinkronisasi bisa dipakai lebih dari satu perangkat.
        Sebelum ini, DEK hanya ada di ``.ncw/secrets.env`` mesin yang membuatnya,
        sehingga perangkat kedua tidak punya cara membukanya.

        Urutannya:
        1. Bila DEK sudah ada di disk, pakai itu. Tidak ada panggilan jaringan.
        2. Ambil salt dan bungkus dari server. Perangkat mana pun yang tahu frasa
           sandi menurunkan ``project_wrap_key`` yang sama, jadi bungkus milik
           perangkat lain bisa dibuka di sini.
        3. Bila belum ada bungkus sama sekali, buat DEK baru dan daftarkan.
        """
        secrets = self.root / ".ncw" / "secrets.env"
        device = self.device_id()

        if _read_env_value(secrets, "NCW_SYNC_DEK"):
            # Perangkat yang sudah punya DEK: tetap daftarkan bungkusnya kalau
            # belum. Tanpa langkah ini, setiap pengguna yang ada sebelum fitur ini
            # akan selamanya tidak bisa dibuka perangkat kedua.
            dek = self.dek()
            salt = kdf_salt_b64 or _read_env_value(secrets, "NCW_SYNC_KDF_SALT")
            if not salt:
                salt = self.transport.get_key(self.project_id, device).get("kdf_salt")
            if salt:
                self.register_wrap(passphrase, salt)
            return dek

        remote = self.transport.get_key(self.project_id, device)

        # Salt: dari server bila proyek sudah punya, kalau tidak dari argumen atau
        # yang tersimpan lokal. Salt yang berbeda berarti wrap key berbeda, jadi
        # memilihnya secara acak di perangkat kedua akan mengunci perangkat itu
        # keluar dari bungkus yang sudah ada.
        remote_salt = remote.get("kdf_salt")
        if remote_salt and kdf_salt_b64 and remote_salt != kdf_salt_b64:
            # Menimpa diam-diam akan membuat perangkat ini memakai kunci yang tidak
            # bisa dibuka siapa pun. Lebih baik berhenti dan menyebut sebabnya.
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
            # Daftarkan bungkus sendiri juga. Tanpa ini perangkat ini hanya
            # menumpang bungkus perangkat lain, dan mencabut perangkat itu ikut
            # mengunci yang ini keluar dari manuskripnya sendiri.
            self.register_wrap(passphrase, salt)
            return dek

        # Belum ada bungkus: DEK ini yang akan menjadi kunci proyek.
        dek = os.urandom(KEY_BYTES)
        iv_b64, wrapped_b64 = cipher.seal(keys.project_wrap_key, dek, self._wrap_aad())
        try:
            self.transport.post_key(
                self.project_id,
                device,
                {"kdf_salt": salt, "device_id": device, "wrap_iv": iv_b64, "wrapped_dek": wrapped_b64},
            )
        except SyncHttpError as exc:
            # 409 salt_conflict berarti perangkat lain menulis salt lebih dulu.
            # Menyimpan DEK lokal sekarang akan membuat proyek punya dua kunci.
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
        """AAD mengikat bungkus ke proyeknya, supaya bungkus tidak bisa ditukar."""
        return f"ncw-dek-wrap|{self.project_id}".encode("utf-8")

    def _recovery_aad(self) -> bytes:
        """AAD terpisah: bungkus pemulihan tidak bisa dipakai sebagai bungkus biasa."""
        return f"ncw-recovery-wrap|{self.project_id}".encode("utf-8")

    # --- kode pemulihan ----------------------------------------------------
    #
    # Kode pemulihan adalah 20 byte acak dalam base32, ditulis pengguna di kertas.
    # Ia harus bekerja ketika frasa sandi sudah tidak diingat, jadi ia diturunkan
    # dengan salt sendiri (projects.recovery_salt) dan tidak menyentuh kdf_salt.

    @staticmethod
    def generate_recovery_code() -> str:
        raw = os.urandom(20)
        body = base64.b32encode(raw).decode("ascii").rstrip("=")
        # Dikelompokkan empat huruf supaya bisa dibaca ulang dari kertas tanpa salah.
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
        """Buat (atau ganti) kode pemulihan dan simpan bungkusnya di server.

        Mengembalikan kode dalam bentuk yang harus ditulis pengguna. Kode ini tidak
        pernah dikirim ke server: yang dikirim hanya bungkus DEK di bawah kunci
        turunannya.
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
        """Buka DEK memakai kode pemulihan, tanpa frasa sandi.

        Ini jalur yang dipakai ketika frasa sandi hilang. Kalau berhasil, DEK
        disimpan ke ``.ncw/secrets.env`` sehingga sinkronisasi berikutnya berjalan
        normal; pengguna tetap perlu menetapkan frasa sandi baru kalau mau memakai
        perangkat lain.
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
        # Ambil juga salt frasa sandi proyek. DEK sudah pulih, tetapi push masih
        # menurunkan SyncIndexKey dari frasa sandi, jadi salt itu wajib ada di sini.
        # Kalau frasa sandi yang dimasukkan salah, sync_index_key akan berbeda dan
        # content_id tidak cocok dengan yang tersimpan: server akan menjawab konflik,
        # bukan menimpa, jadi kesalahan ini tidak merusak data.
        if not _read_env_value(secrets, "NCW_SYNC_KDF_SALT"):
            project_salt = self.transport.get_key(self.project_id, self.device_id()).get("kdf_salt")
            if project_salt:
                _write_env_value(secrets, "NCW_SYNC_KDF_SALT", project_salt)
        self._dek = dek
        return dek

    def list_devices(self) -> List[dict]:
        return list(self.transport.list_devices(self.project_id, self.device_id()).get("devices") or [])

    def revoke_device(self, target: str) -> bool:
        """Cabut satu perangkat. Bukan perangkat ini sendiri, dan bukan pemulihan."""
        if target == "recovery":
            raise ValueError("bungkus pemulihan bukan perangkat; ganti lewat kode pemulihan")
        if target == self.device_id():
            raise ValueError(
                "ini perangkat yang sedang dipakai; mencabutnya membuat perangkat ini kehilangan akses"
            )
        result = self.transport.revoke_device(self.project_id, self.device_id(), target)
        return bool(result.get("revoked"))

    def change_passphrase(self, new_passphrase: str) -> dict:
        """Ganti frasa sandi proyek tanpa mengganti kunci isi.

        DEK tidak berubah, jadi naskah yang sudah terenkripsi tetap terbaca dan
        bungkus pemulihan tetap berlaku (ia memakai salt sendiri). Yang berubah
        hanya salt frasa sandi dan bungkus setiap perangkat, karena semuanya
        disegel di bawah kunci turunan frasa sandi.

        Inilah satu-satunya cara benar-benar mengunci perangkat yang sudah
        menyimpan DEK: setelah frasa sandi berganti, bungkus lama tidak bisa
        dibuka dengan frasa sandi baru, dan bungkus baru hanya ada di perangkat
        yang ikut disegel ulang.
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

        # DEK harus sudah terbuka: tanpa itu tidak ada yang bisa disegel ulang,
        # dan menebak akan mengunci semua perangkat keluar dari naskahnya.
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

        hasil = self.transport.post_passphrase(
            self.project_id,
            self.device_id(),
            {"old_salt": old_salt, "new_salt": new_salt, "wraps": wraps},
        )
        # Salt lokal ikut berganti, kalau tidak push berikutnya memakai salt lama
        # dan menghasilkan content_id yang tidak cocok dengan yang tersimpan.
        _write_env_value(secrets, "NCW_SYNC_KDF_SALT", new_salt)
        return {"devices": int(hasil.get("devices", len(wraps)))}

    def register_wrap(self, passphrase: str, kdf_salt_b64: str) -> bool:
        """Daftarkan bungkus untuk DEK yang sudah dimiliki perangkat ini.

        Dipakai perangkat pertama setelah fitur ini ada: DEK-nya sudah di disk,
        tetapi server belum punya bungkus, sehingga perangkat lain tidak bisa
        membukanya. Mengembalikan True bila bungkus baru dibuat.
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
        # Dua putaran paling banyak: putaran kedua hanya ada bila yang pertama
        # berhasil menggabungkan konflik, karena isi berkas berubah dan rencana
        # yang diterima server harus dihitung ulang dari isi yang baru.
        summary, _ = self._push_once(sync_index_key, allow_merge=True)
        return summary

    def _push_once(self, sync_index_key: bytes, *, allow_merge: bool) -> Tuple[PushSummary, bool]:
        """Satu putaran push. Kembalian kedua menandai bahwa gabungan terjadi."""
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
        # Unduhan hanya diterapkan bila berkas lokal belum berubah sejak sinkron
        # terakhir. Kalau lokal juga berubah, itu konflik, bukan timpa.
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
            # Coba gabung lebih dulu: konflik nyata pada manuskrip jauh lebih sering
            # berupa dua suntingan di paragraf berbeda daripada tabrakan kalimat.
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
            # Menggabung berarti isi lokal sekarang memuat perubahan server, jadi
            # basis lokal berpindah ke revisi server yang baru saja dibaca. Tanpa
            # langkah ini, commit berikutnya dikirim dengan basis lama dan server
            # menjawab 409 meski tidak ada yang bertabrakan.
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
            # Format objek: IV || ciphertext||tag. Self-contained, tanpa tabel samping.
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
            # Tidak ada yang perlu dikirim. Memanggil /commit dengan basis lama hanya
            # menghasilkan 409 meski isi lokal sudah sama dengan server, jadi basis
            # disamakan dengan revisi server dan tidak ada permintaan dikirim.
            state.base_revision = latest_revision
        for item in manifest:
            state.files[item.path] = item.content_id
            # Basis untuk putaran berikutnya: yang baru saja disepakati server.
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
        """Salin versi lokal ke .ncw/history/ sebelum apa pun bisa menimpanya."""
        source = self.root / path
        if not source.exists():
            return
        history = self.root / ".ncw" / "history"
        history.mkdir(parents=True, exist_ok=True)
        stamp = time_now_stamp()
        safe = path.replace("/", "__")
        (history / f"{safe}.{stamp}.local").write_bytes(source.read_bytes())

    def _try_merge(self, conflict: dict, *, local_by_path: Dict[str, LocalFile]) -> bool:
        """Gabungkan satu konflik bila dasarnya diketahui. True bila berhasil.

        Basis bersama adalah salinan terakhir yang disepakati kedua sisi, dan itu
        disimpan di `.ncw/history/`. Tanpa basis, penggabungan tiga arah tidak
        mungkin: memilih salah satu versi berarti membuang tulisan orang, jadi
        pemanggil menulis `.conflict.md` dan berhenti.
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

        hasil = sync_merge.merge3(base_lines, local_lines, remote_lines)
        if not hasil.clean:
            return False

        # Hasil gabungan ditulis ke berkas lokal; unggahan berikutnya akan membawa
        # versi gabungan itu, bukan versi pra-gabung.
        target.write_bytes(hasil.text().encode("utf-8"))
        return True

    def _base_snapshot(self, path: str) -> Optional[bytes]:
        """Basis bersama: isi berkas pada revisi terakhir yang disepakati.

        Disimpan di `.ncw/history/<path>.base` saat commit berhasil. Sengaja bukan
        salinan `.local`: itu versi yang baru saja disunting dan belum disepakati,
        sehingga memakainya sebagai basis membuat setiap suntingan tampak seperti
        suntingan kedua sisi.
        """
        basis = self.root / ".ncw" / "history" / (path.replace("/", "__") + ".base")
        if not basis.is_file():
            return None
        return basis.read_bytes()

    def _save_base(self, path: str) -> None:
        """Simpan isi yang baru saja di-commit sebagai basis untuk putaran berikutnya."""
        source = self.root / path
        if not source.exists():
            return
        history = self.root / ".ncw" / "history"
        history.mkdir(parents=True, exist_ok=True)
        (history / (path.replace("/", "__") + ".base")).write_bytes(source.read_bytes())

    def _write_conflict_file(self, conflict: dict, *, local_by_path: Dict[str, LocalFile]) -> None:
        """Tulis `<nama>.conflict.md` berisi kedua versi utuh.

        Ini jalur terakhir: penggabungan gagal, jadi kedua versi disimpan berdampingan
        supaya penulis memilih sendiri. Tidak ada yang ditimpa, dan tidak ada yang
        dibuang.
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

        nama = Path(path)
        berkas = nama.with_name(nama.stem + ".conflict.md")
        isi = sync_merge.conflict_file(
            lokal.splitlines(keepends=True),
            remote.splitlines(keepends=True),
            local_label="lokal",
            remote_label="server",
        )
        (self.root / berkas).write_text(isi, encoding="utf-8")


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
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# CLI tipis
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="sync_client", description="Sinkronisasi .ncw/ ke ncw-cloud (E2EE).")
    sub = parser.add_subparsers(dest="command", required=True)
    push = sub.add_parser("push", help="unggah perubahan lokal ke server")
    push.add_argument("--project", required=True, help="akar proyek novel")
    devices = sub.add_parser("devices", help="daftar perangkat yang bisa membuka proyek ini")
    devices.add_argument("--project", required=True)
    revoke = sub.add_parser("revoke", help="cabut satu perangkat")
    revoke.add_argument("--project", required=True)
    revoke.add_argument("--device", required=True, help="device_id yang dicabut")
    recovery = sub.add_parser("recovery", help="buat atau ganti kode pemulihan")
    recovery.add_argument("--project", required=True)
    ganti = sub.add_parser("passphrase", help="ganti frasa sandi proyek")
    ganti.add_argument("--project", required=True)
    recover = sub.add_parser("recover", help="buka kunci dengan kode pemulihan (frasa sandi lupa)")
    recover.add_argument("--project", required=True)
    recover.add_argument("--code", required=True, help="kode pemulihan yang Anda tulis")
    args = parser.parse_args(argv)

    if args.command in ("devices", "revoke"):
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        missing = [n for n, v in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id)) if not v]
        if missing:
            sys.stderr.write("variabel lingkungan belum diisi: " + ", ".join(missing) + "\n")
            return 2
        assert base and token and project_id
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            if args.command == "devices":
                rows = client.list_devices()
                if not rows:
                    sys.stdout.write("belum ada perangkat terdaftar\n")
                for row in rows:
                    tanda = " (perangkat ini)" if row["device_id"] == client.device_id() else ""
                    sys.stdout.write(f"{row['device_id']}  {row['kind']}  {row['created_at']}{tanda}\n")
                return 0
            dicabut = client.revoke_device(args.device)
            sys.stdout.write(
                f"{args.device}: {'dicabut' if dicabut else 'tidak ditemukan (sudah tercabut)'}\n"
            )
            return 0
        except ValueError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 4

    if args.command == "passphrase":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        lama = os.environ.get("NCW_SYNC_PASSPHRASE")
        baru = os.environ.get("NCW_SYNC_NEW_PASSPHRASE")
        missing = [
            n
            for n, v in (
                ("NCW_API_BASE", base),
                ("NCW_API_TOKEN", token),
                ("NCW_PROJECT_ID", project_id),
                ("NCW_SYNC_PASSPHRASE", lama),
                ("NCW_SYNC_NEW_PASSPHRASE", baru),
            )
            if not v
        ]
        if missing:
            sys.stderr.write("variabel lingkungan belum diisi: " + ", ".join(missing) + "\n")
            return 2
        assert base and token and project_id and lama and baru
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            client.open_key(lama)
            hasil = client.change_passphrase(baru)
        except ValueError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 4
        sys.stdout.write(
            f"frasa sandi diganti; {hasil['devices']} perangkat disegel ulang dengan salt baru\n"
        )
        sys.stdout.write("perangkat yang tidak ikut diganti tidak bisa membuka naskah lagi\n")
        return 0

    if args.command == "recover":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        missing = [n for n, v in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id)) if not v]
        if missing:
            sys.stderr.write("variabel lingkungan belum diisi: " + ", ".join(missing) + "\n")
            return 2
        assert base and token and project_id
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            client.recover(args.code)
        except ValueError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 4
        sys.stdout.write("kunci dibuka dengan kode pemulihan; DEK disimpan di .ncw/secrets.env\n")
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
            sys.stderr.write("variabel lingkungan belum diisi: " + ", ".join(missing) + "\n")
            return 2
        assert base and token and project_id and passphrase
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            client.open_key(passphrase)
            code = client.set_recovery()
        except ValueError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 5
        except SyncHttpError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 4
        # Kode dicetak sekali, ke stdout, karena hanya pengguna yang boleh menyimpannya.
        sys.stdout.write(f"kode pemulihan: {code}\n")
        sys.stdout.write("tulis kode ini di tempat aman; tanpa frasa sandi dan tanpa kode ini, naskah tidak bisa dibuka\n")
        return 0

    if args.command == "push":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        passphrase = os.environ.get("NCW_SYNC_PASSPHRASE")
        # Salt tidak lagi wajib dari lingkungan: server menyimpannya per proyek,
        # dan perangkat kedua harus memakai salt itu, bukan membuat yang baru.
        salt = os.environ.get("NCW_SYNC_KDF_SALT")
        missing = [name for name, value in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id), ("NCW_SYNC_PASSPHRASE", passphrase)) if not value]
        if missing:
            sys.stderr.write("variabel lingkungan belum diisi: " + ", ".join(missing) + "\n")
            return 2
        # Variabel yang wajib sudah dijaga di atas; di sini hanya mempersempit tipe.
        assert base and token and project_id and passphrase
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            # open_key memilih salt (dari server bila proyek sudah punya), membuka
            # DEK yang ada, atau membuat dan mendaftarkan yang baru.
            client.open_key(passphrase, salt)
            resolved_salt = _read_env_value(client.root / ".ncw" / "secrets.env", "NCW_SYNC_KDF_SALT")
            if not resolved_salt:
                sys.stderr.write("salt tidak ditemukan setelah membuka kunci\n")
                return 4
            # Perangkat yang dibuat sebelum fitur ini punya DEK di disk tetapi
            # belum punya bungkus di server; tanpa ini perangkat kedua tetap
            # tidak bisa membukanya.
            client.register_wrap(passphrase, resolved_salt)
            # content_id diturunkan dari DEK, bukan frasa sandi, supaya perangkat
            # yang pulih dengan kode pemulihan mengenali berkas yang sama.
            summary = client.push(sync_index_key_from_dek(client.dek()))
        except ValueError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 5
        except SyncConflict as conflict:
            sys.stderr.write(f"konflik: {len(conflict.conflicts)} berkas; versi lokal disalin ke .ncw/history/\n")
            for item in conflict.conflicts:
                sys.stderr.write(f"  {item.get('path')}\n")
            return 3
        except SyncHttpError as error:
            sys.stderr.write(f"gagal: {error}\n")
            return 4
        sys.stdout.write(
            f"revisi {summary.revision}: {len(summary.uploaded)} diunggah, {len(summary.deleted)} dihapus, "
            f"{len(summary.downloaded)} diunduh, {summary.unchanged} tidak berubah\n"
        )
        return 0
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
