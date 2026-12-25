"""Read Sophia's binary diagnostic journal (events.N.v1) as its text form."""

import os
from pathlib import Path

from records import U64, InvalidEvidence

SEGMENTS = 4
SEGMENT_LIMIT = 15 * 1024 * 1024
# Tag, record prefix and field order from Sophia diagnostics/journal/panel.rs.
PANEL = {
    0x11: ("sophia_shell_native_binding schema=1",
           "connection_epoch content_grant_epoch output candidate_generation native_owner "
           "native_frame head target_generation heads mode_refresh_millihz"),
    0x12: ("sophia_shell_native_completion schema=1",
           "output native_owner native_frame heads monotonic_usec timestamp_source "
           "missing_kernel_timestamp drm_timestamp_monotonic"),
    0x13: ("sophia_live_shell_content schema=1 status=prepared",
           "output candidate_generation staging_bytes resident_bytes retiring_bytes backing_bytes"),
    0x14: ("sophia_live_shell_content schema=1 status=presented",
           "output candidate_generation presentation_epoch staging_bytes resident_bytes "
           "retiring_bytes backing_bytes connection_epoch content_grant_epoch"),
}


class Partial(Exception):
    pass


def number(data, at):
    value = 0
    for shift in range(0, 70, 7):
        if at >= len(data):
            raise Partial
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            if value > U64 or (shift and not byte):
                break
            return value, at
    raise InvalidEvidence("invalid journal number")


def row(data, at):
    tag = data[at]
    if tag != 0x10 and tag not in PANEL:
        raise InvalidEvidence("unknown journal record kind")
    size, at = number(data, at + 1)
    stamps = []
    for _ in range(3):
        value, at = number(data, at)
        stamps.append(value)
    end = at + size
    if size > 8192:
        raise InvalidEvidence("oversized journal record")
    if end > len(data):
        raise Partial
    if tag == 0x10:
        text = data[at:end].decode("utf-8", errors="strict")
        if not text.startswith("sophia_") or not text.isprintable():
            raise InvalidEvidence("invalid journal text")
    else:
        prefix, names = PANEL[tag]
        words = [prefix]
        for name in names.split():
            value, at = number(data[:end], at)
            if name == "timestamp_source":
                value = ("observation_fallback", "kernel")[value]
            words.append(f"{name}={value}")
        if at != end:
            raise InvalidEvidence("journal record length differs from its fields")
        text = " ".join(words)
    return stamps, text, end


class Tail:
    """New rows of a running session's journal, cheap enough to poll."""

    def __init__(self, directory):
        self.newest = Path(directory) / "events.0.v1"
        self.stream, self.rest = self.newest.open("rb"), b""

    def close(self):
        self.stream.close()

    def poll(self):
        found = []
        while True:
            rotated = self.newest.stat().st_ino != os.fstat(self.stream.fileno()).st_ino
            data, at = self.rest + self.stream.read(), 0
            while at < len(data):
                try:
                    _, text, at = row(data, at)
                except Partial:
                    break
                found.append(text)
            self.rest = data[at:]
            if not rotated:
                return found
            if self.rest:
                raise InvalidEvidence("journal segment ended inside a record")
            self.stream.close()
            self.stream = self.newest.open("rb")


def lines(directory, *, live=False):
    """Oldest first: `sequence<TAB>utc_msec<TAB>boot_msec<TAB>record`.

    Only a live journal's newest segment may end in an unfinished record.
    """
    directory = Path(directory)
    if live:
        newest = directory / "events.0.v1"
        for _ in range(5):
            before = newest.stat().st_ino
            result = read_segments(directory, live)
            if newest.stat().st_ino == before:
                return result
        raise InvalidEvidence("journal kept rotating while it was read")
    return read_segments(directory, live)


def read_segments(directory, live):
    if (directory / "events-format").read_bytes() != b"sophia-events-v1\n":
        raise InvalidEvidence("unsupported journal format")
    result, last = [], 0
    for index in reversed(range(SEGMENTS)):
        path = directory / f"events.{index}.v1"
        if not path.exists():
            continue
        with path.open("rb") as stream:
            data = stream.read(SEGMENT_LIMIT + 1)
        if len(data) > SEGMENT_LIMIT:
            raise InvalidEvidence("journal segment exceeds its limit")
        at = 0
        while at < len(data):
            try:
                stamps, text, at = row(data, at)
            except Partial:
                if live and index == 0:
                    break
                raise InvalidEvidence("journal ends inside a record") from None
            if stamps[0] <= last:
                raise InvalidEvidence("journal sequence regressed")
            last = stamps[0]
            result.append("\t".join([*map(str, stamps), text]))
    if not result:
        raise InvalidEvidence("empty journal")
    return result
