"""Tests for the OpenNeuro adapter (tools/archives/openneuro.py, docs/archives/openneuro.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402


def test_an_openneuro_dataset_is_named_by_its_accession_and_pinned_by_its_snapshot():
    key = datasets.parse("OPENNEURO:ds002778")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "openneuro:ds002778" and found["folder"] == "openneuro-ds002778"
    assert datasets.label(key) == "OPENNEURO:ds002778" and datasets.parse("openneuro-ds002778") == key
    assert found["doi"] == f'10.18112/openneuro.ds002778.v{found["published_version"]}'
    assert f'snapshot(datasetId: "ds002778", tag: "{found["published_version"]}")' in datasets.access(key)
    assert "{" in datasets.access(key) and "files(recursive: true)" in datasets.access(key)


def test_openneuro_targets_are_bids_datasets_with_a_readable_paper_and_checksums():
    from archives import ALL
    from paper_match import PREPRINTS
    found = [t for t in datasets.targets() if t["archive"] == "openneuro"]
    assert len(found) >= 3 and ALL["openneuro"].stage is None and not ALL["openneuro"].secrets
    assert {m for t in found for m in t["modalities"]} >= {"eeg", "ieeg", "mri"}
    for t in found:
        assert t["data_standards"][0] == "BIDS" and len(t["git_commit"]) == 40, t["id"]
        # The full text is read from PubMed Central, or from Europe PMC for a dataset whose paper is so far only a
        # preprint (OPENNEURO:ds007806).
        assert any(p["pmcid"] or p["doi"].startswith(PREPRINTS) for p in t["papers"]), t["id"]
        # participants.tsv is recommended by BIDS, not required, and some datasets have none (OPENNEURO:ds005233).
        assert any(f["path"] == "dataset_description.json" for f in t["files"]), t["id"]
        assert all(len(f.get("md5") or f.get("sha256") or f.get("git_sha1") or "") in (32, 40, 64)
                   for f in t["files"]), t["id"]


@pytest.mark.parametrize("builder", ["build_openneuro_targets", "build_sparc_targets"])
def test_a_builder_knows_both_biorxiv_prefixes(builder):
    # bioRxiv and medRxiv DOIs begin with 10.64898 since 2025, with 10.1101 before.
    import importlib
    hosts = importlib.import_module(builder).PREPRINTS
    assert "10.64898/2025.12.03.691778".startswith(hosts) and "10.1101/2024.10.11.617828".startswith(hosts)
    assert not "10.1016/j.cub.2023.12.063".startswith(hosts)


@pytest.mark.parametrize("text, expected", [
    ("ds002778", ("ds002778", None, "")),
    ("ds004752:1.0.1", ("ds004752", "1.0.1", "")),
    ("10.18112/openneuro.ds000228.v1.1.1=10.1038/s41467-018-03399-2", ("ds000228", "1.1.1", "10.1038/s41467-018-03399-2")),
    ("https://openneuro.org/datasets/ds000117/versions/1.0.5/", ("ds000117", "1.0.5", "")),
    ("https://openneuro.org/datasets/ds000117", ("ds000117", None, "")),
])
def test_the_openneuro_builder_takes_an_accession_a_doi_or_a_page(text, expected):
    import build_openneuro_targets
    assert build_openneuro_targets.parse(text) == expected


@pytest.mark.parametrize("file, expected", [
    ({"id": "MD5E-s4317--9c94ab9a8c2877fe9dd9b1c39a3afead.pos", "annexed": True},
     {"md5": "9c94ab9a8c2877fe9dd9b1c39a3afead"}),
    ({"id": "SHA256E-s10--" + "a" * 64 + ".edf", "annexed": True}, {"sha256": "a" * 64}),
    ({"id": "5a2f8ffa3892e0073152c2362e4e545e5eaa89de", "annexed": False},
     {"git_sha1": "5a2f8ffa3892e0073152c2362e4e545e5eaa89de"}),
])
def test_an_openneuro_file_id_is_its_checksum(file, expected):
    import build_openneuro_targets
    assert build_openneuro_targets.checksum(file) == expected


def test_the_openneuro_builder_finds_papers_and_bids_kinds():
    import build_openneuro_targets as b
    assert b.papers_in(["see https://www.nature.com/articles/s41467-018-03399-2",
                        "doi:10.18112/openneuro.ds000228.v1.1.1", "eLife 11:e78677. https://doi.org/10.7554/eLife.78677."]) \
        == ["10.1038/s41467-018-03399-2", "10.7554/elife.78677"]
    assert b.kind_of("sub-01/ses-01/ieeg/sub-01_ses-01_task-verbalWM_run-01_events.tsv") == "events.tsv"
    assert b.kind_of("dataset_description.json") == "dataset_description.json"
    assert b.kind_of("derivatives/sub-01/beamforming/sub-01-task-verbalWM-LCMVsources.mat") == "derivatives/beamforming/*.mat"
