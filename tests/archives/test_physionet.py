"""Tests for the PhysioNet adapter (tools/archives/physionet.py, docs/archives/physionet.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402
import paper_match as pm  # noqa: E402
from matching import paper, text  # noqa: E402


def test_a_physionet_project_is_named_by_its_slug_and_pinned_by_its_version_and_read_directly():
    from archives import ALL
    key = datasets.parse("PHYSIONET:sleep-accel")
    assert key == "physionet:sleep-accel" and datasets.folder(key) == "physionet-sleep-accel"
    assert datasets.parse("physionet-sleep-accel") == key and datasets.key_of_folder("physionet-sleep-accel") == key
    assert datasets.label(key) == "PHYSIONET:sleep-accel" and datasets.archive_name(key) == "PhysioNet"
    physionet = ALL["physionet"]
    assert physionet.stage is None and not physionet.secrets
    assert physionet.builder == "tools/build_physionet_targets.py"
    assert physionet.url.format(id="sleep-accel") == "https://physionet.org/content/sleep-accel/"
    assert {"physionet.org", "*.amazonaws.com"} <= set(physionet.hosts)   # /files/ redirects to the bucket on S3
    access = physionet.access.format(id="sleep-accel", published_version="1.0.0", doi="10.13026/hmhs-py35")
    assert "https://physionet.org/files/sleep-accel/1.0.0/SHA256SUMS.txt" in access and "{" not in access
    assert "https://physionet.org/files/sleep-accel/1.0.0/<path>" in access and "SHA-256" in access
    assert 'pn_dir="sleep-accel/1.0.0"' in access and "(1.0.0, DOI 10.13026/hmhs-py35)" in access


def test_physionet_targets_are_open_projects_pinned_by_version_with_sha256s():
    # targets/physionet.json, when the registry has one (tools/build_physionet_targets.py writes it). A project that
    # needs credentialing, training or a signed data use agreement is not a target.
    found = [t for t in datasets.targets() if t["archive"] == "physionet"]
    for t in found:
        assert t["access_policy"] == "Open" and not t["dua"], t["id"]
        assert re.fullmatch(r"[a-z0-9][a-z0-9-]*", t["id"]) and re.fullmatch(r"[0-9][0-9.]*", t["published_version"]), t["id"]
        assert t["url"] == f'https://physionet.org/content/{t["id"]}/{t["published_version"]}/', t["id"]
        assert t["doi"].startswith("10.13026/") and t["doi"] in t["version_dois"] and t["papers"], t["id"]
        assert len(t["checksums"]["sha256"]) == 64 and t["checksums"]["url"].endswith(
            f'/files/{t["id"]}/{t["published_version"]}/SHA256SUMS.txt'), t["id"]
        assert len(t["files"]) == t["asset_count"] and all(len(f["sha256"]) == 64 and f["size"] is not None
                                                           for f in t["files"]), t["id"]
        text = datasets.access(t["key"])
        assert f'https://physionet.org/files/{t["id"]}/{t["published_version"]}/<path>' in text and "{" not in text


def test_a_physionet_project_is_named_by_its_page_or_a_doi_and_not_by_a_word_that_spells_its_slug():
    # tools/paper_match.py: a slug can be an ordinary word (PHYSIONET:plantar), so only a link to the project or a
    # DOI of the project or of one of its versions names it.
    assert pm.archives_named("Data: https://physionet.org/content/sleep-accel/1.0.0/, doi:10.13026/HMHS-PY35; "
                             "see also https://www.physionet.org/physiobank/database/gaitpdb/ and "
                             "https://physionet.org/files/osv/1.0.0/RECORDS and 10.13026/C2NC7F.") \
        == ["PhysioNet:sleep-accel", "PhysioNet:gaitpdb", "PhysioNet:osv", "PhysioNet:doi:10.13026/hmhs-py35",
            "PhysioNet:doi:10.13026/c2nc7f"]
    plantar = {"archive": "physionet", "id": "plantar", "key": "physionet:plantar", "folder": "physionet-plantar",
               "name": "A project", "papers": [], "version_dois": ["10.13026/c2pd4p", "10.13026/aaaa-bbbb"]}
    by_page = pm.check(plantar, paper("10.1/a", relation="given"), text("Data: physionet.org/content/plantar/1.0.0/."))
    assert by_page["checks"]["names_this"] and by_page["verdict"] == "primary"
    by_doi = pm.check(plantar, paper("10.1/a", relation="given"), text("Data: https://doi.org/10.13026/C2PD4P."))
    assert by_doi["checks"]["names_this"] and by_doi["checks"]["names_others"] == []
    by_chance = pm.check(plantar, paper("10.1/a", relation="given"), text("We measured plantar pressure."))
    assert not by_chance["checks"]["names_this"] and "verdict" not in by_chance
    other = pm.check(plantar, paper("10.1/a", relation="given"), text("Data: https://physionet.org/content/mitdb/."))
    assert not other["checks"]["names_this"] and other["checks"]["names_others"] == ["PhysioNet:mitdb"]
