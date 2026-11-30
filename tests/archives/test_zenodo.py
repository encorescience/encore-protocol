"""Tests for the Zenodo adapter (tools/archives/zenodo.py, docs/archives/zenodo.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402
import paper_match as pm  # noqa: E402
from matching import paper, text  # noqa: E402


def test_a_zenodo_record_is_named_and_pinned_by_its_record_id_and_read_directly():
    from archives import ALL
    key = datasets.parse("ZENODO:3924718")
    assert key == "zenodo:3924718" and datasets.folder(key) == "zenodo-3924718" and datasets.parse("zenodo-3924718") == key
    assert datasets.label(key) == "ZENODO:3924718" and datasets.archive_name(key) == "Zenodo"
    zenodo = ALL["zenodo"]
    assert zenodo.stage is None and not zenodo.secrets and zenodo.builder == "tools/build_zenodo_targets.py"
    assert zenodo.url.format(id="3924718") == "https://zenodo.org/records/3924718"
    access = zenodo.access.format(id="3924718")
    assert "https://zenodo.org/api/records/3924718/files/<key>/content" in access and "10.5281/zenodo.3924718" in access


def test_zenodo_targets_are_open_datasets_pinned_by_record_with_md5s():
    # targets/zenodo.json, when the registry has one (tools/build_zenodo_targets.py writes it).
    found = [t for t in datasets.targets() if t["archive"] == "zenodo"]
    for t in found:
        assert t["id"].isdigit() and t["published_version"] == t["id"] and t["papers"], t["id"]
        assert t["doi"] == f'10.5281/zenodo.{t["id"]}' and t["concept_id"], t["id"]
        assert all(len(f["md5"] or "") == 32 for f in t["files"]), t["id"]


def test_a_zenodo_record_is_named_by_its_page_or_doi_or_another_version_of_its_deposit():
    # tools/paper_match.py: a paper may cite the concept DOI, or a version other than the one pinned.
    assert pm.archives_named("Data: https://zenodo.org/records/3924718 and doi:10.5281/zenodo.17624449; "
                             "code at https://zenodo.org/record/555.") == ["Zenodo:3924718", "Zenodo:17624449",
                                                                           "Zenodo:555"]
    zenodo = {"archive": "zenodo", "id": "3924718", "key": "zenodo:3924718", "folder": "zenodo-3924718",
              "name": "A deposit", "papers": [], "concept_id": "3924717", "version_ids": ["3924718", "4000001"]}
    by_concept = pm.check(zenodo, paper("10.1/a", relation="Describes"), text("Data: 10.5281/zenodo.3924717."))
    assert by_concept["checks"]["names_this"] and by_concept["checks"]["names_others"] == []
    other = pm.check(zenodo, paper("10.1/a", relation="Describes"), text("Data: 10.5281/zenodo.123456."))
    assert not other["checks"]["names_this"] and other["checks"]["names_others"] == ["Zenodo:123456"]
