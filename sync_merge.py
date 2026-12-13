# language: en
"""Line-level three-way merge for `.ncw/` (BLUEPRINT 5.1 item 6).

Why line level, not character level: one paragraph per line is this project's
writing rule. As long as that rule holds, two people editing different
paragraphs never touch the same lines, and the merge is exact. Hard-wrapped
text breaks that assumption, so the UI must warn about it.

Why no library: this repo is stdlib-only, and `difflib` already has the
comparison engine needed. Only the merger is written here.

Failure this guards against: **no word may disappear silently.** When both
sides edit the same region, the result is not one side's choice but a reported
conflict, and the caller keeps both versions.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import List, Sequence, Tuple


@dataclass(frozen=True)
class Change:
    """One edit against the base: lines [start, end) replaced by `lines`."""

    start: int
    end: int
    lines: Tuple[str, ...]

    @property
    def is_insertion(self) -> bool:
        return self.start == self.end


@dataclass
class Conflict:
    """A region edited by both sides with a different result."""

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
    """Do two edits touch the same base line?

    Insertions (start == end) occupy no line, so two insertions at different
    points never collide. Two insertions at the same point collide only when
    their content differs: two writers wrote a new paragraph in the same place,
    and picking one means discarding someone's writing.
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
    """Merge two edits against one shared base.

    `local` is the version on this device, `remote` the version on the server.
    Both are compared against `base`, the only version both sides ever agreed
    on.
    """
    base = list(base)
    local = list(local)
    remote = list(remote)

    # No change on one side: the result is the side that changed, and that is
    # not a conflict. Checked first so the most common case never goes through
    # the merger at all.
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

        # Base lines before the next edit are copied as-is.
        nxt = min(x.start for x in (a, b) if x is not None)
        if nxt > pos:
            out.extend(base[pos:nxt])
            pos = nxt

        # Collect colliding edits into one region.
        #
        # Only edits that actually collide may join the same cluster. If every
        # pair were taken in sequence without a condition, an edit on line 1
        # and one on line 3 would be treated as one region, and two changes
        # that do not actually touch would be reported as a conflict.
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
        else:  # pragma: no cover - impossible: the loop only runs when there is content
            break

        changed = True
        while changed:
            changed = False
            # Expand while the next edit hits anything already in the cluster.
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

        # Base lines between the region start and the first edit are copied too,
        # because the region can start before the edit (insertion case).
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
            out.extend(local_block)  # keep the local version in place
        elif cluster_a:
            out.extend(local_block)
        else:
            out.extend(remote_block)

        pos = region_end

    out.extend(base[pos:])
    return MergeResult(lines=out, conflicts=conflicts)


def _apply(base: List[str], changes: Sequence[Change], start: int, end: int) -> List[str]:
    """Apply one side's edits to the base region [start, end)."""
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
    """Content of `<name>.conflict.md`: both versions intact, with clear markers.

    Written this way so the reader can choose, and so the "zero words lost"
    checker can confirm nothing was dropped.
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