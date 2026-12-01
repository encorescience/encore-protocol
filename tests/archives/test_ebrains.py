"""Tests for the EBRAINS adapter (tools/archives/ebrains.py, docs/archives/ebrains.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402


def test_an_ebrains_dataset_is_named_by_its_doi_and_read_by_its_kg_id():
    key = datasets.parse("EBRAINS:Q0FG-1X8")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "ebrains:q0fg-1x8" and found["folder"] == "ebrains-q0fg-1x8"
    assert datasets.label(key) == "EBRAINS:Q0FG-1X8" and datasets.parse("ebrains-q0fg-1x8") == key
    assert f'/public/datasets/{found["kg_id"]}/' in datasets.access(key)
