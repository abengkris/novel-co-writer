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

    def _json(self, method: str, path: str, payload: Optional[dict] = None) -> Tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={
                "content-type": "application/json",
                "accept": "application/json",
                "authorization": f"Bearer {self.token}",
            },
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
    args = parser.parse_args(argv)

    if args.command == "push":
        base = os.environ.get("NCW_API_BASE")
        token = os.environ.get("NCW_API_TOKEN")
        project_id = os.environ.get("NCW_PROJECT_ID")
        passphrase = os.environ.get("NCW_SYNC_PASSPHRASE")
        salt = os.environ.get("NCW_SYNC_KDF_SALT")
        missing = [name for name, value in (("NCW_API_BASE", base), ("NCW_API_TOKEN", token), ("NCW_PROJECT_ID", project_id), ("NCW_SYNC_PASSPHRASE", passphrase), ("NCW_SYNC_KDF_SALT", salt)) if not value]
        if missing:
            sys.stderr.write("variabel lingkungan belum diisi: " + ", ".join(missing) + "\n")
            return 2
        master = derive_master_key(passphrase, salt)
        keys = derive_subkeys(master)
        client = SyncClient(Path(args.project), project_id, HttpTransport(base, token))
        try:
            summary = client.push(keys.sync_index_key)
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
