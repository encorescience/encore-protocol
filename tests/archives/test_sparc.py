"""Tests for the SPARC adapter (tools/archives/sparc.py, docs/archives/sparc.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402
import paper_match as pm  # noqa: E402
from matching import paper, text  # noqa: E402


def test_a_sparc_dataset_is_named_by_its_id_and_pinned_by_its_version():
    key = datasets.parse("SPARC:206")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "sparc:206" and found["folder"] == "sparc-206" and datasets.parse("sparc-206") == key
    assert datasets.label(key) == "SPARC:206" and datasets.url(key) == "https://sparc.science/datasets/206?type=dataset"
    assert found["doi"].startswith("10.26275/") and found["doi"] in found["version_dois"]
    text = datasets.access(key)
    assert f'206/manifest.json?versionId={found["manifest_version"]}' in text and "{" not in text
    assert f'(version {found["published_version"]}' not in text and f'({found["published_version"]}, DOI {found["doi"]})' in text


def test_sparc_targets_are_experiments_with_a_paper_in_pmc_and_checksums():
    from archives import ALL
    found = [t for t in datasets.targets() if t["archive"] == "sparc"]
    assert len(found) >= 11 and ALL["sparc"].stage is None and not ALL["sparc"].secrets
    assert ALL["sparc"].builder == "tools/build_sparc_targets.py" and (REPO / ALL["sparc"].builder).is_file()
    for t in found:
        assert t["data_standards"][0] == "SDS" and "dataset_description" in t["sds"]["sheets"], t["id"]
        assert t["bucket"] and t["manifest_version"], t["id"]
        assert any(p["pmcid"] for p in t["papers"]) and not any(p["preprint"] for p in t["papers"]), t["id"]
        assert not any(p["doi"].startswith(("10.26275/", "10.17504/")) for p in t["papers"]), t["id"]
        # A dataset of more than 2000 files lists only its top-level files and SDS sheets (the builder's FILES_LISTED).
        assert (len(t["files"]) == t["asset_count"]) == (t["files_listed"] == "all"), t["id"]
        # Every file is pinned by its object version. The manifest gives most a SHA-256, but not all: the portal's
        # banner.jpg, readme.md and changelog.md, and some files of older datasets, have none (SPARC:208).
        assert all(f["s3_version"] for f in t["files"]), t["id"]
        assert all(len(f["sha256"]) == 64 for f in t["files"] if f["sha256"] is not None), t["id"]
        assert any(f["sha256"] for f in t["files"]), t["id"]
    # SPARC:108 and SPARC:75 are the two datasets of one paper.
    pnas = [t["id"] for t in found if any(p["doi"] == "10.1073/pnas.2023807118" for p in t["papers"])]
    assert sorted(pnas) == ["108", "75"]
    # One paper can have many: seven SPARC datasets name Pelot et al. 2020 as the paper that describes them, and
    # the paper is listed on all seven (papers/datasets/pelot-2020.yaml), not on one with the others as outside data.
    import paper_records
    pelot = sorted(t["id"] for t in found if any(p["doi"] == "10.3389/fnins.2020.601479" for p in t["papers"]))
    assert pelot == ["16", "60", "61", "64", "65", "82", "89"]
    listed = paper_records.datasets_of("pelot-2020")
    assert sorted(d["key"] for d in listed) == sorted(f"sparc:{i}" for i in pelot)
    assert all(d.get("relation") == "primary" for d in listed)


@pytest.mark.parametrize("text, expected", [
    ("206", ("206", None, "")),
    ("SPARC:60:5", ("60", 5, "")),
    ("212=https://doi.org/10.1113/JP278016", ("212", None, "10.1113/jp278016")),
    ("https://doi.org/10.26275/LG3C-1KJF", ("10.26275/lg3c-1kjf", None, "")),
    ("https://sparc.science/datasets/206?type=dataset", ("206", None, "")),
    ("https://sparc.science/datasets/60/version/4", ("60", 4, "")),
])
def test_the_sparc_builder_takes_an_id_a_doi_or_a_page(text, expected):
    import build_sparc_targets
    assert build_sparc_targets.parse(text) == expected


def test_the_sparc_builder_adds_the_other_datasets_that_name_a_paper_of_the_list():
    import build_sparc_targets as b
    pub = lambda doi, rel="IsDescribedBy": {"doi": doi, "relationshipType": rel}
    listing = [
        {"id": 60, "organizationName": "SPARC", "externalPublications": [pub("10.3389/FNINS.2020.601479")]},
        {"id": 64, "organizationName": "SPARC", "externalPublications": [pub("10.3389/fnins.2020.601479")]},
        {"id": 16, "organizationName": "SPARC Consortium", "externalPublications": [pub("10.3389/fnins.2020.601479")]},
        {"id": 70, "organizationName": "SPARC", "externalPublications": [pub("10.3389/fnins.2020.601479", "References")]},
        {"id": 71, "organizationName": "SPARC", "externalPublications": [pub("10.1/another")]},
        {"id": 72, "organizationName": "Penn CNT", "externalPublications": [pub("10.3389/fnins.2020.601479")]},
    ]
    assert b.also_named(listing, {"10.3389/fnins.2020.601479"}, {"60"}) == ["16", "64"]


def test_the_sparc_builder_gives_checksums_in_hex_and_knows_the_sds_parts():
    import build_sparc_targets as b
    # SPARC:226 version 2's readme.md: the manifest's base64, and `shasum -a 256` of the file.
    assert b.hex_sha256("XtYwQV4v2eBTh54/gf1rbpsBJwyQuTucfraFefbD2Bs=") \
        == "5ed630415e2fd9e053879e3f81fd6b6e9b01270c90b93b9c7eb68579f6c3d81b" and b.hex_sha256(None) is None
    assert b.sds(["files/dataset_description.xlsx", "files/subjects.xlsx", "files/primary/manifest.xlsx",
                  "files/primary/sub-1/a.mat", "files/code/run.m", "readme.md"]) \
        == {"folders": ["code", "primary"], "sheets": ["dataset_description", "subjects"], "folder_manifests": 1}
    assert b.kind_of("files/primary/a.CZI") == "Zeiss CZI" and b.kind_of("files/x/Z-stack 0.000714 um") == "no extension"


def test_a_sparc_dataset_is_named_by_its_page_or_any_version_doi_and_not_by_a_bare_number():
    # tools/paper_match.py: SPARC ids are short numbers, which any paper holds by chance; a paper names the dataset
    # by its page on sparc.science or the DOI of any of its versions.
    assert pm.archives_named("Data: https://sparc.science/datasets/206 and doi:10.26275/LG3C-1KJF.") \
        == ["SPARC:206", "SPARC:doi:10.26275/lg3c-1kjf"]
    sparc = {"archive": "sparc", "id": "60", "key": "sparc:60", "folder": "sparc-60", "name": "A dataset",
             "papers": [], "version_dois": ["10.26275/lg3c-1kjf", "10.26275/naiu-etls"]}
    old_doi = pm.check(sparc, paper("10.1/a", relation="Describes"), text("Data: 10.26275/naiu-etls (version 1)."))
    assert old_doi["checks"]["names_this"] and old_doi["verdict"] == "primary"
    by_chance = pm.check(sparc, paper("10.1/a", relation="Describes"), text("We recorded from 60 rats."))
    assert not by_chance["checks"]["names_this"] and "verdict" not in by_chance
    other = pm.check(sparc, paper("10.1/a", relation="Describes"), text("Data: https://sparc.science/datasets/61."))
    assert other["checks"]["names_others"] == ["SPARC:61"] and "verdict" not in other
