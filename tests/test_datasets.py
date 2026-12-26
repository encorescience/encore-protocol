"""Tests for tools/datasets.py: how datasets are named, keyed and filed."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import datasets  # noqa: E402


def test_another_archive_is_filed_under_archive_and_id():
    key = datasets.parse("example:abc-123")
    assert key == "example:abc-123" and datasets.folder(key) == "example-abc-123"
    assert datasets.parse("example-abc-123") == key and datasets.label(key) == "EXAMPLE:abc-123"


@pytest.mark.parametrize("text", ["3", "dandi:", "../000003", "dandi:00 3", "x"])
def test_anything_else_is_refused(text):
    with pytest.raises(ValueError):
        datasets.parse(text)


def test_targets_carry_their_key_and_folder():
    found = datasets.targets()
    assert found and all(t["key"] == f"{t['archive']}:{t['id']}" and t["folder"] == datasets.folder(t["key"])
                         for t in found)


def test_a_key_ignores_the_case_of_an_identifier_that_ignores_case():
    assert datasets.key_of("ebrains", "Q0FG-1X8") == datasets.key_of("ebrains", "q0fg-1x8") == "ebrains:q0fg-1x8"
    assert datasets.key_of("crcns", "ret-1") == "crcns:ret-1"


def test_staged_files_are_cached_by_version_unless_they_are_large(monkeypatch):
    import stage_files
    target = {"key": "dryad:bvq83bkk9", "id": "bvq83bkk9", "published_version": 7, "files": [{"size": 5}, {"size": None}]}
    monkeypatch.setattr(stage_files.datasets, "targets", lambda: [target])
    keys = ["dandi:000003", "dryad:bvq83bkk9"]
    assert stage_files.cache_outputs(keys) == (
        "key=staged-dryad-bvq83bkk9@7\npaths<<EOF\n/tmp/dryad/bvq83bkk9/7\nEOF")
    assert stage_files.cache_outputs(keys[:1]).startswith("key=\n")          # an archive agents read directly
    target["files"][0]["size"] = stage_files.CACHE_MAX + 1
    assert stage_files.cache_outputs(keys).startswith("key=\n")


def test_staging_skips_archives_agents_read_directly_and_needs_its_secrets(monkeypatch, capsys):
    import stage_files
    monkeypatch.delenv("DRYAD_CLIENT_ID", raising=False)
    monkeypatch.delenv("DRYAD_CLIENT_SECRET", raising=False)
    monkeypatch.setattr(sys, "argv", ["stage_files.py", "000003", "crcns-ret-1", "dryad-bvq83bkk9"])
    assert stage_files.main() == 0
    out = capsys.readouterr().out
    assert "DRYAD:bvq83bkk9: no DRYAD_CLIENT_ID" in out and "000003" not in out and "ret-1" not in out


