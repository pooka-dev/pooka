"""Attachment fingerprints used by uploads and notice scans."""

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import file_storage


def test_fingerprint_with_differing_handle_creation_time_matches_path_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "notice.txt"
    path.write_bytes(b"synthetic notice")
    expected = file_storage.file_signature(path.stat())

    def handle_stat(fd: int) -> SimpleNamespace:
        stat = path.stat()
        return SimpleNamespace(
            st_dev=stat.st_dev,
            st_ino=stat.st_ino,
            st_size=stat.st_size,
            st_mtime_ns=stat.st_mtime_ns,
            st_ctime_ns=stat.st_ctime_ns + 1_000_000,
        )

    monkeypatch.setattr(file_storage.os, "fstat", handle_stat)

    result = file_storage.fingerprint(path)

    assert result["signature"] == expected
    assert result["sha256"] == hashlib.sha256(b"synthetic notice").hexdigest()


def test_fingerprint_of_a_handle_to_another_file_raises_os_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "notice.txt"
    path.write_bytes(b"synthetic notice")
    stat = path.stat()
    replaced = SimpleNamespace(
        st_dev=stat.st_dev,
        st_ino=stat.st_ino + 1,
        st_size=stat.st_size,
        st_mtime_ns=stat.st_mtime_ns,
        st_ctime_ns=stat.st_ctime_ns,
    )
    monkeypatch.setattr(file_storage.os, "fstat", lambda fd: replaced)

    with pytest.raises(OSError, match="changed while hashing"):
        file_storage.fingerprint(path)


def test_fingerprint_of_a_file_appended_while_hashing_raises_os_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "notice.txt"
    path.write_bytes(b"synthetic notice")
    digest = hashlib.file_digest

    def append_then_digest(stream, name):
        with path.open("ab") as writer:
            writer.write(b" appended")
        return digest(stream, name)

    monkeypatch.setattr(file_storage.hashlib, "file_digest", append_then_digest)

    with pytest.raises(OSError, match="changed while hashing"):
        file_storage.fingerprint(path)
