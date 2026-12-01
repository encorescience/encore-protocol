"""Tests for the CRCNS adapter (tools/archives/crcns.py, docs/archives/crcns.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402


def test_a_crcns_dataset_is_a_target_with_its_own_page():
    ret = next(t for t in datasets.targets() if t["key"] == "crcns:ret-1")
    assert ret["folder"] == "crcns-ret-1" and datasets.label(ret["key"]) == "CRCNS:ret-1"
    assert datasets.url(ret["key"]) == "https://crcns.org/data-sets/retina/ret-1"
    assert "crcnsarchive" in datasets.access(ret["key"])
