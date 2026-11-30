"""Tests for the OSF adapter (tools/archives/osf.py, docs/archives/osf.md): how its datasets are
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


def test_an_osf_project_is_named_by_its_guid_in_lower_case_and_read_directly():
    from archives import ALL
    key = datasets.parse("OSF:QPC2D")
    assert key == "osf:qpc2d" and datasets.folder(key) == "osf-qpc2d" and datasets.parse("osf-qpc2d") == key
    assert datasets.label(key) == "OSF:qpc2d" and datasets.archive_name(key) == "OSF"
    osf = ALL["osf"]
    assert osf.stage is None and not osf.secrets and osf.builder == "tools/build_osf_targets.py"
    assert {"api.osf.io", "files.osf.io"} <= set(osf.hosts)
    access = osf.access.format(id="qpc2d", api_type="registrations", published_version="2023-02-03T04:05:06")
    assert "https://api.osf.io/v2/registrations/qpc2d/files/" in access and "?version=<version>" in access


def test_osf_downloads_reach_its_object_storage_and_are_read_at_a_given_size():
    # https://osf.io/download/<id>/ redirects through files.osf.io to Oracle Cloud object storage
    # (idvyorynw6xy.compat.objectstorage.us-ashburn-1.oraclecloud.com and the like), so the sandbox must allow it.
    # WaterButler answers HEAD with the size of a file's first version, so fsspec must be given the size, or it
    # stops reading a later, larger version at the first version's size.
    from archives import ALL
    osf = ALL["osf"]
    assert "*.oraclecloud.com" in osf.hosts and "storage.googleapis.com" not in osf.hosts
    access = osf.access.format(id="qpc2d", api_type="nodes", published_version="2024-10-30T12:29:01")
    assert "size=<size>" in access and "sha256" in access and "has no version" in access


def test_osf_targets_pin_each_file_by_its_version_and_hashes():
    # targets/osf.json, when the registry has one (tools/build_osf_targets.py writes it).
    found = [t for t in datasets.targets() if t["archive"] == "osf"]
    for t in found:
        assert t["key"] == f'osf:{t["id"]}' and t["id"] == t["id"].lower() and len(t["id"]) == 5
        assert t["api_type"] in ("nodes", "registrations") and t["published_version"] and t["papers"]
        assert all(f["version"] for f in t["files"] if f["provider"] == "osfstorage")
        assert f'https://api.osf.io/v2/{t["api_type"]}/{t["id"]}/files/' in datasets.access(t["key"])


def test_an_osf_project_is_named_by_its_page_or_doi_and_not_by_a_word_that_spells_its_guid():
    # tools/paper_match.py: an OSF GUID is five letters and digits, which an ordinary word can spell; a paper names
    # the project by its page on osf.io or its DOI. A preprint's DOI on OSF (PsyArXiv's) names the preprint.
    assert pm.archives_named("Data: https://osf.io/AbCdE/ and 10.17605/OSF.IO/XYZ23; preprint 10.31234/osf.io/pre12; "
                             "see https://osf.io/preprints/psyarxiv/pre12.") == ["OSF:abcde", "OSF:xyz23"]
    osf = {"archive": "osf", "id": "stage", "key": "osf:stage", "folder": "osf-stage", "name": "A project",
           "papers": []}
    linked = pm.check(osf, paper("10.1/a", relation="Describes"), text("Data: https://osf.io/stage/."))
    assert linked["checks"]["names_this"] and linked["verdict"] == "primary"
    by_chance = pm.check(osf, paper("10.1/a", relation="Describes"), text("At this stage, mice were trained."))
    assert not by_chance["checks"]["names_this"] and "verdict" not in by_chance
