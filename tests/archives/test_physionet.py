"""Tests for the PhysioNet adapter (tools/archives/physionet.py, docs/archives/physionet.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one.

The builder, tools/build_physionet_targets.py: how projects are named, which are refused, and what a target holds."""

from __future__ import annotations

import hashlib
import io
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402
import paper_match as pm  # noqa: E402
from matching import paper, text  # noqa: E402
import build_physionet_targets as tool  # noqa: E402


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


@pytest.mark.parametrize("text, expected", [
    ("osv", ("osv", "", "")),
    ("PHYSIONET:sleep-accel", ("sleep-accel", "", "")),
    ("sleep-accel/1.0.0", ("sleep-accel", "1.0.0", "")),
    ("inipdmsa/1.0=10.1371/journal.pone.0214364", ("inipdmsa", "1.0", "10.1371/journal.pone.0214364")),
    ("https://physionet.org/content/plantar/1.0.0/=https://doi.org/10.1371/journal.pone.0195309",
     ("plantar", "1.0.0", "10.1371/journal.pone.0195309")),
    ("https://physionet.org/content/osv/", ("osv", "", "")),
    ("https://www.physionet.org/files/osv/1.0.0/RECORDS", ("osv", "1.0.0", "")),
])
def test_the_physionet_builder_takes_a_slug_a_version_or_a_page(text, expected):
    assert tool.parse(text) == expected


@pytest.mark.parametrize("text", ["https://zenodo.org/records/3924718", "10.13026/hmhs-py35", "two words"])
def test_anything_else_is_refused(text):
    with pytest.raises(SystemExit):
        tool.parse(text)


def test_only_an_open_project_with_no_agreement_to_sign_can_be_a_target():
    assert tool.refuse({"access_policy": "Open", "dua": None}) == ""
    for policy in ("Restricted", "Credentialed", "Contributor Review"):
        assert policy in tool.refuse({"access_policy": policy, "dua": None})
    assert "data use agreement" in tool.refuse({"access_policy": "Open", "dua": {"name": "An agreement"}})


def test_checksums_are_read_as_sha256sum_writes_them():
    a, b = "a" * 64, "B" * 64
    assert tool.checksums(f"{a} RECORDS\n{b}  data/a file.csv\n\n") == [("RECORDS", a), ("data/a file.csv", b.lower())]
    with pytest.raises(SystemExit):
        tool.checksums("<html>Not Found</html>")


def published(**changes) -> list[dict]:
    old = {"slug": "osv", "version": "1.0.0", "title": "Oxygen  saturation", "publish_date": "2017-06-01",
           "version_doi": "10.13026/C2OLD", "core_doi": "10.13026/core-0001", "is_latest_version": False,
           "abstract": "<p>Pulse&nbsp;oximetry of <i>36</i> people.</p>", "license": {"name": "ODC-By"}, "dua": None,
           "resource_type": "Database", "access_policy": "Open", "topics": ["spo2", "entropy"]}
    new = {**old, "version": "1.0.1", "publish_date": "2018-01-01", "version_doi": "10.13026/NEW1-0001",
           "is_latest_version": True, **changes}
    return [new, old, {**old, "slug": "other"}]


def offline(monkeypatch, files: dict[str, bytes], in_bucket: bool = True) -> list[str]:
    """Answer the builder's requests from `files`, and return the list of addresses it asked for."""
    sums = "".join(f"{hashlib.sha256(data).hexdigest()} {path}\n" for path, data in files.items()).encode()
    asked = []

    def fetch(url, method="GET"):
        asked.append(f"{method} {url}")
        path = url.split("/files/osv/", 1)[-1].split("/", 1)[-1]
        body = io.BytesIO(sums if path == "SHA256SUMS.txt" else files[path])
        body.headers = {"Content-Length": str(len(body.getvalue()))}
        return body

    monkeypatch.setattr(tool, "fetch", fetch)
    monkeypatch.setattr(tool, "bucket_sizes", lambda slug, version: {p: len(d) for p, d in files.items()} if in_bucket else {})
    monkeypatch.setattr(tool, "title_of", lambda doi: ("A paper", False))
    return asked


def test_a_target_pins_the_latest_version_with_every_file_its_size_and_sha256(monkeypatch):
    files = {"RECORDS": b"a\n", "data/a.csv": b"1,2\n"}
    offline(monkeypatch, files)
    t = tool.target("osv=10.3389/fphys.2017.00555", published())
    assert (t["id"], t["published_version"], t["doi"]) == ("osv", "1.0.1", "10.13026/new1-0001")
    assert t["url"] == "https://physionet.org/content/osv/1.0.1/" and t["versions"] == ["1.0.0", "1.0.1"]
    assert t["version_dois"] == ["10.13026/core-0001", "10.13026/c2old", "10.13026/new1-0001"]
    assert t["name"] == "Oxygen saturation" and t["description"] == "Pulse oximetry of 36 people."
    assert t["files"] == [{"path": p, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for p, d in files.items()]
    assert t["asset_count"] == 2 and t["data_standards"] == ["CSV", "no extension"]
    assert t["checksums"]["url"] == "https://physionet.org/files/osv/1.0.1/SHA256SUMS.txt" and len(t["checksums"]["sha256"]) == 64
    assert t["papers"] == [{"doi": "10.3389/fphys.2017.00555", "title": "A paper", "relation": "given",
                            "resource_type": "JournalArticle", "preprint": False}]
    assert tool.target("osv/1.0.0", published())["doi"] == "10.13026/c2old"


def test_a_project_the_bucket_does_not_hold_gets_its_sizes_from_head_requests(monkeypatch):
    asked = offline(monkeypatch, {"a.csv": b"1,2\n"}, in_bucket=False)
    t = tool.target("osv", published())
    assert t["files"][0]["size"] == 4 and "HEAD https://physionet.org/files/osv/1.0.1/a.csv" in asked


@pytest.mark.parametrize("changes", [{"access_policy": "Credentialed"}, {"access_policy": "Restricted"},
                                     {"access_policy": "Contributor Review"}, {"dua": {"name": "An agreement"}}])
def test_a_project_that_is_not_open_is_refused_before_any_file_is_read(monkeypatch, changes):
    asked = offline(monkeypatch, {"a.csv": b"1"})
    with pytest.raises(SystemExit, match="not open access"):
        tool.target("osv", published(**changes))
    assert asked == []


def test_an_unknown_project_or_version_is_refused(monkeypatch):
    offline(monkeypatch, {"a.csv": b"1"})
    with pytest.raises(SystemExit, match="not a published project"):
        tool.target("nothing-here", published())
    with pytest.raises(SystemExit, match="no version 9.9"):
        tool.target("osv/9.9", published())


def test_verify_fails_on_a_file_that_does_not_match_its_listed_sha256(monkeypatch):
    files = {"a.csv": b"1,2\n"}
    offline(monkeypatch, files)
    assert tool.target("osv", published(), verify_mb=1)["files"][0]["size"] == 4
    files["a.csv"] = b"1,3\n"                      # the file changed after its checksum was listed
    real = tool.fetch
    listed = hashlib.sha256(b"1,2\n").hexdigest()
    monkeypatch.setattr(tool, "fetch", lambda url, method="GET": io.BytesIO(f"{listed} a.csv\n".encode())
                        if url.endswith("SHA256SUMS.txt") else real(url, method))
    with pytest.raises(SystemExit, match="not the listed"):
        tool.target("osv", published(), verify_mb=1)
