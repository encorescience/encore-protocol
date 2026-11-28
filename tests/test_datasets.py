"""Tests for tools/datasets.py: how datasets are named, keyed and filed."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import datasets  # noqa: E402


@pytest.mark.parametrize("text", ["000003", "dandi:000003", "DANDI:000003", "Dandi:000003"])
def test_every_way_of_writing_a_dandi_dataset_gives_one_key(text):
    assert datasets.parse(text) == "dandi:000003"


def test_another_archive_is_filed_under_archive_and_id():
    key = datasets.parse("example:abc-123")
    assert key == "example:abc-123" and datasets.folder(key) == "example-abc-123"
    assert datasets.parse("example-abc-123") == key and datasets.label(key) == "EXAMPLE:abc-123"


def test_dandi_keeps_its_bare_folders_and_links():
    assert datasets.folder("dandi:000003") == "000003" and datasets.key_of_folder("000003") == "dandi:000003"
    assert datasets.url("dandi:000003") == "https://dandiarchive.org/dandiset/000003"


@pytest.mark.parametrize("text", ["3", "dandi:", "../000003", "dandi:00 3", "x"])
def test_anything_else_is_refused(text):
    with pytest.raises(ValueError):
        datasets.parse(text)


def test_targets_carry_their_key_and_folder():
    found = datasets.targets()
    assert found and all(t["key"] == f"{t['archive']}:{t['id']}" and t["folder"] == datasets.folder(t["key"])
                         for t in found)


def test_a_crcns_dataset_is_a_target_with_its_own_page():
    ret = next(t for t in datasets.targets() if t["key"] == "crcns:ret-1")
    assert ret["folder"] == "crcns-ret-1" and datasets.label(ret["key"]) == "CRCNS:ret-1"
    assert datasets.url(ret["key"]) == "https://crcns.org/data-sets/retina/ret-1"
    assert "crcnsarchive" in datasets.access(ret["key"])


def test_an_ebrains_dataset_is_named_by_its_doi_and_read_by_its_kg_id():
    key = datasets.parse("EBRAINS:Q0FG-1X8")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "ebrains:q0fg-1x8" and found["folder"] == "ebrains-q0fg-1x8"
    assert datasets.label(key) == "EBRAINS:Q0FG-1X8" and datasets.parse("ebrains-q0fg-1x8") == key
    assert f'/public/datasets/{found["kg_id"]}/' in datasets.access(key)


def test_a_key_ignores_the_case_of_an_identifier_that_ignores_case():
    assert datasets.key_of("ebrains", "Q0FG-1X8") == datasets.key_of("ebrains", "q0fg-1x8") == "ebrains:q0fg-1x8"
    assert datasets.key_of("crcns", "ret-1") == "crcns:ret-1"


def test_a_dryad_dataset_is_named_by_its_doi_and_pinned_by_its_version_id():
    key = datasets.parse("DRYAD:BVQ83BKK9")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "dryad:bvq83bkk9" and found["folder"] == "dryad-bvq83bkk9"
    assert datasets.label(key) == "DRYAD:bvq83bkk9" and datasets.parse("dryad-bvq83bkk9") == key
    assert found["doi"] == "10.5061/dryad.bvq83bkk9"
    assert f'/versions/{found["published_version"]}/files' in datasets.access(key)


def test_every_archive_is_an_adapter_with_a_section_in_the_docs():
    from archives import ALL
    docs = (REPO / "docs" / "archives.md").read_text()
    assert set(ALL) == set(datasets.ARCHIVES) and list(ALL)[0] == "dandi"
    for key, archive in ALL.items():
        assert archive.key == key and archive.list.endswith(".json")
        if key in ("local", "remote"):
            continue
        assert f"## {archive.name.removeprefix('the ')}" in docs or f"## {archive.label}" in docs, key
        assert archive.hosts, f"{key}: no hosts for an agent to reach"
        assert bool(archive.stage) == bool(archive.secrets), f"{key}: stage() and secrets go together"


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


def test_staging_skips_archives_agents_read_directly_and_needs_its_secrets(monkeypatch, capsys):
    import stage_files
    monkeypatch.delenv("DRYAD_CLIENT_ID", raising=False)
    monkeypatch.delenv("DRYAD_CLIENT_SECRET", raising=False)
    monkeypatch.setattr(sys, "argv", ["stage_files.py", "000003", "crcns-ret-1", "dryad-bvq83bkk9"])
    assert stage_files.main() == 0
    out = capsys.readouterr().out
    assert "DRYAD:bvq83bkk9: no DRYAD_CLIENT_ID" in out and "000003" not in out and "ret-1" not in out


def test_a_figshare_dataset_is_named_by_its_article_id_and_pinned_by_its_version():
    key = datasets.parse("FIGSHARE:24949470")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "figshare:24949470" and found["folder"] == "figshare-24949470"
    assert datasets.label(key) == "FIGSHARE:24949470" and datasets.parse("figshare-24949470") == key
    assert found["doi"] == f'10.6084/m9.figshare.24949470.v{found["published_version"]}'
    assert f'/articles/24949470/versions/{found["published_version"]}' in datasets.access(key)


def test_figshare_targets_are_small_datasets_with_a_paper_and_checksums():
    from archives import ALL
    found = [t for t in datasets.targets() if t["archive"] == "figshare"]
    assert len(found) >= 3 and ALL["figshare"].stage is None and not ALL["figshare"].secrets
    for t in found:
        # A deposit of data with the script that analyses it is sometimes typed as software
        # (FIGSHARE:19640805, Andreassen et al. 2022, holds eleven CSV files and one R script).
        assert t["item_type"] in ("dataset", "software") and t["papers"] and t["size_gb"] < 0.2, t["id"]
        assert all(len(f["md5"] or "") == 32 and isinstance(f["file_id"], int) for f in t["files"]), t["id"]


@pytest.mark.parametrize("text, expected", [
    ("24949470", ("24949470", None, "")),
    ("10.6084/m9.figshare.23974902.v2=10.1038/s41597-024-03206-2", ("23974902", 2, "10.1038/s41597-024-03206-2")),
    ("https://springernature.figshare.com/articles/dataset/Unveiling_Insights/26877211", ("26877211", None, "")),
    ("https://figshare.com/articles/dataset/BAAM/26311921/1/", ("26311921", 1, "")),
])
def test_the_figshare_builder_takes_an_id_a_doi_or_a_page(text, expected):
    import build_figshare_targets
    assert build_figshare_targets.parse(text) == expected


def test_an_openneuro_dataset_is_named_by_its_accession_and_pinned_by_its_snapshot():
    key = datasets.parse("OPENNEURO:ds002778")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "openneuro:ds002778" and found["folder"] == "openneuro-ds002778"
    assert datasets.label(key) == "OPENNEURO:ds002778" and datasets.parse("openneuro-ds002778") == key
    assert found["doi"] == f'10.18112/openneuro.ds002778.v{found["published_version"]}'
    assert f'snapshot(datasetId: "ds002778", tag: "{found["published_version"]}")' in datasets.access(key)
    assert "{" in datasets.access(key) and "files(recursive: true)" in datasets.access(key)


def test_openneuro_targets_are_bids_datasets_with_a_paper_in_pmc_and_checksums():
    from archives import ALL
    found = [t for t in datasets.targets() if t["archive"] == "openneuro"]
    assert len(found) == 3 and ALL["openneuro"].stage is None and not ALL["openneuro"].secrets
    assert {m for t in found for m in t["modalities"]} >= {"eeg", "ieeg", "mri"}
    for t in found:
        assert t["data_standards"][0] == "BIDS" and len(t["git_commit"]) == 40, t["id"]
        assert any(p["pmcid"] for p in t["papers"]) and not any(p["preprint"] for p in t["papers"]), t["id"]
        assert any(f["path"] == "participants.tsv" for f in t["files"]), t["id"]
        assert all(len(f.get("md5") or f.get("sha256") or f.get("git_sha1") or "") in (32, 40, 64)
                   for f in t["files"]), t["id"]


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
    assert len(found) == 11 and ALL["sparc"].stage is None and not ALL["sparc"].secrets
    assert ALL["sparc"].builder == "tools/build_sparc_targets.py" and (REPO / ALL["sparc"].builder).is_file()
    for t in found:
        assert t["data_standards"][0] == "SDS" and "dataset_description" in t["sds"]["sheets"], t["id"]
        assert t["bucket"] and t["manifest_version"] and t["files_listed"] == "all", t["id"]
        assert any(p["pmcid"] for p in t["papers"]) and not any(p["preprint"] for p in t["papers"]), t["id"]
        assert not any(p["doi"].startswith(("10.26275/", "10.17504/")) for p in t["papers"]), t["id"]
        assert len(t["files"]) == t["asset_count"] and all(len(f["sha256"]) == 64 and f["s3_version"]
                                                           for f in t["files"]), t["id"]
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
