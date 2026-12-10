"""Gabungan tiga arah tingkat baris untuk `.ncw/` (BLUEPRINT 5.1 butir 6).

Kenapa tingkat baris, bukan karakter: satu paragraf satu baris adalah aturan
penulisan proyek ini. Selama aturan itu dipegang, dua orang yang menyunting
paragraf berbeda tidak pernah bersinggungan, dan gabungannya tepat. Teks yang
di-hard-wrap merusak asumsi ini, jadi UI harus memperingatkannya.

Kenapa tidak memakai pustaka: repo ini stdlib-only, dan `difflib` sudah punya
mesin pembanding yang dibutuhkan. Yang ditulis di sini hanya penggabungnya.

Kegagalan yang dijaga: **tidak ada kata yang boleh hilang diam-diam.** Bila dua
sisi menyunting daerah yang sama, hasilnya bukan pilihan salah satu, melainkan
konflik yang dilaporkan, dan pemanggil menyimpan kedua versi.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import List, Sequence, Tuple


@dataclass(frozen=True)
class Change:
    """Satu suntingan terhadap basis: baris [start, end) diganti `lines`."""

    start: int
    end: int
    lines: Tuple[str, ...]

    @property
    def is_insertion(self) -> bool:
        return self.start == self.end


@dataclass
class Conflict:
    """Daerah yang disunting dua sisi dengan hasil berbeda."""

    base_start: int
    base_end: int
    local: List[str]
    remote: List[str]
    merged: List[str] = field(default_factory=list)


@dataclass
class MergeResult:
    lines: List[str]
    conflicts: List[Conflict]

    @property
    def clean(self) -> bool:
        return not self.conflicts

    def text(self) -> str:
        return "".join(self.lines)


def _changes(base: Sequence[str], other: Sequence[str]) -> List[Change]:
    matcher = difflib.SequenceMatcher(None, list(base), list(other), autojunk=False)
    out: List[Change] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        out.append(Change(i1, i2, tuple(other[j1:j2])))
    return out


def _overlaps(a: Change, b: Change) -> bool:
    """Apakah dua suntingan menyentuh baris basis yang sama?

    Penyisipan (start == end) tidak menempati baris apa pun, jadi dua penyisipan
    di titik berbeda tidak pernah bertabrakan. Dua penyisipan di titik yang sama
    bertabrakan hanya bila isinya berbeda: itu dua penulis menulis paragraf baru
    di tempat yang sama, dan memilih salah satu berarti membuang tulisan orang.
    """
    if a.is_insertion and b.is_insertion:
        if a.start != b.start:
            return False
        return a.lines != b.lines
    if a.is_insertion:
        return b.start < a.start < b.end
    if b.is_insertion:
        return a.start < b.start < a.end
    return a.start < b.end and b.start < a.end


def merge3(base: Sequence[str], local: Sequence[str], remote: Sequence[str]) -> MergeResult:
    """Gabungkan dua suntingan terhadap satu basis bersama.

    `local` adalah versi di perangkat ini, `remote` versi yang ada di server.
    Keduanya dibandingkan terhadap `base`, satu-satunya versi yang pernah
    disepakati kedua sisi.
    """
    base = list(base)
    local = list(local)
    remote = list(remote)

    # Tidak ada perubahan di salah satu sisi: hasilnya sisi yang berubah, dan itu
    # bukan konflik. Diperiksa lebih dulu supaya kasus paling umum tidak melewati
    # penggabung sama sekali.
    if local == base:
        return MergeResult(lines=list(remote), conflicts=[])
    if remote == base:
        return MergeResult(lines=list(local), conflicts=[])
    if local == remote:
        return MergeResult(lines=list(local), conflicts=[])

    a_changes = _changes(base, local)
    b_changes = _changes(base, remote)

    out: List[str] = []
    conflicts: List[Conflict] = []
    pos = 0
    i = j = 0

    while i < len(a_changes) or j < len(b_changes):
        a = a_changes[i] if i < len(a_changes) else None
        b = b_changes[j] if j < len(b_changes) else None

        # Baris basis sebelum suntingan berikutnya disalin apa adanya.
        nxt = min(x.start for x in (a, b) if x is not None)
        if nxt > pos:
            out.extend(base[pos:nxt])
            pos = nxt

        # Kumpulkan suntingan yang saling bertabrakan menjadi satu daerah.
        #
        # Hanya suntingan yang benar-benar bertabrakan yang boleh masuk klaster yang
        # sama. Kalau setiap pasangan diambil berurutan tanpa syarat, suntingan baris
        # 1 dan baris 3 akan dianggap satu daerah, lalu dua perubahan yang sebenarnya
        # tidak bersinggungan dilaporkan sebagai konflik.
        cluster_a: List[Change] = []
        cluster_b: List[Change] = []

        if a is not None and b is not None and _overlaps(a, b):
            cluster_a.append(a)
            cluster_b.append(b)
            i += 1
            j += 1
        elif a is not None and (b is None or a.start <= b.start):
            cluster_a.append(a)
            i += 1
        elif b is not None:
            cluster_b.append(b)
            j += 1
        else:  # pragma: no cover - tidak mungkin: loop hanya jalan bila ada isi
            break

        changed = True
        while changed:
            changed = False
            # Perluas selama suntingan berikutnya menabrak apa pun yang sudah ada.
            while i < len(a_changes) and any(_overlaps(a_changes[i], x) for x in cluster_b):
                cluster_a.append(a_changes[i])
                i += 1
                changed = True
            while j < len(b_changes) and any(_overlaps(b_changes[j], x) for x in cluster_a):
                cluster_b.append(b_changes[j])
                j += 1
                changed = True

        region_start = min(x.start for x in cluster_a + cluster_b)
        region_end = max(x.end for x in cluster_a + cluster_b)

        # Baris basis di antara awal daerah dan suntingan pertama ikut disalin,
        # karena daerah bisa dimulai sebelum suntingan (kasus penyisipan).
        if region_start > pos:
            out.extend(base[pos:region_start])
            pos = region_start

        local_block = _apply(base, cluster_a, region_start, region_end)
        remote_block = _apply(base, cluster_b, region_start, region_end)

        if cluster_a and cluster_b and local_block != remote_block:
            conflict = Conflict(
                base_start=region_start,
                base_end=region_end,
                local=list(local_block),
                remote=list(remote_block),
            )
            conflicts.append(conflict)
            out.extend(local_block)  # versi lokal dipertahankan di tempatnya
        elif cluster_a:
            out.extend(local_block)
        else:
            out.extend(remote_block)

        pos = region_end

    out.extend(base[pos:])
    return MergeResult(lines=out, conflicts=conflicts)


def _apply(base: List[str], changes: Sequence[Change], start: int, end: int) -> List[str]:
    """Terapkan suntingan satu sisi pada daerah [start, end) dari basis."""
    block: List[str] = []
    cursor = start
    for change in sorted(changes, key=lambda c: (c.start, c.end)):
        if change.start > cursor:
            block.extend(base[cursor : change.start])
        block.extend(change.lines)
        cursor = max(cursor, change.end)
    if cursor < end:
        block.extend(base[cursor:end])
    return block


def conflict_file(local: Sequence[str], remote: Sequence[str], local_label: str = "lokal", remote_label: str = "server") -> str:
    """Isi `<nama>.conflict.md`: kedua versi utuh, dengan penanda yang jelas.

    Ditulis begini supaya pembaca bisa memilih sendiri, dan supaya pemeriksa
    "nol kata hilang" bisa memastikan tidak ada yang terbuang.
    """
    out: List[str] = []
    out.append(f"<<<<<<< {local_label}\n")
    out.extend(local)
    if out and not out[-1].endswith("\n"):
        out[-1] += "\n"
    out.append("=======\n")
    out.extend(remote)
    if out and not out[-1].endswith("\n"):
        out[-1] += "\n"
    out.append(f">>>>>>> {remote_label}\n")
    return "".join(out)