"""Tests for the GEO adapter (tools/archives/geo.py, docs/archives/geo.md): how its datasets are
named, read and pinned, what its targets hold, and how a paper names one.

The builder, tools/build_geo_targets.py: how series are named and found, which files a target lists, and its papers."""

from __future__ import annotations

import json
import re
import sys
import urllib.error
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import datasets  # noqa: E402
import paper_match as pm  # noqa: E402
from matching import paper, text  # noqa: E402
import build_geo_targets as tool  # noqa: E402


def test_a_geo_series_is_named_by_its_accession_in_any_case_and_read_directly():
    from archives import ALL
    key = datasets.parse("GEO:GSE85149")
    assert key == "geo:gse85149" and datasets.folder(key) == "geo-gse85149"
    assert datasets.parse("geo:gse85149") == key and datasets.parse("geo-gse85149") == key
    assert datasets.key_of_folder("geo-gse85149") == key
    assert datasets.label(key) == "GEO:GSE85149" and datasets.archive_name(key) == "GEO"
    geo = ALL["geo"]
    assert geo.stage is None and not geo.secrets and geo.builder == "tools/build_geo_targets.py"
    assert geo.url.format(id="GSE85149") == "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE85149"
    assert "ftp.ncbi.nlm.nih.gov" in geo.hosts
    ftp = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE85nnn/GSE85149/"
    access = geo.access.format(id="GSE85149", published_version="2016-08-05", ftp=ftp)
    assert "{" not in access and ftp in access and "(2016-08-05)" in access and "SHA-256" in access
    assert "_RAW.tar" in access and "SRA" in access and '"regenerated": true' in access


def test_geo_targets_are_series_pinned_by_last_update_with_every_file_sized():
    # targets/geo.json, when the registry has one (tools/build_geo_targets.py writes it).
    found = [t for t in datasets.targets() if t["archive"] == "geo"]
    for t in found:
        assert re.fullmatch(r"GSE[0-9]+", t["id"]) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", t["published_version"]), t["id"]
        assert t["ftp"].startswith("https://ftp.ncbi.nlm.nih.gov/geo/series/") and t["ftp"].endswith(f'/{t["id"]}/')
        assert t["papers"] and len(t["files"]) == t["asset_count"], t["id"]
        for f in t["files"]:
            assert f["url"].startswith("https://ftp.ncbi.nlm.nih.gov/geo/") and f["size"] is not None, t["id"]
            assert f["modified"] and (f["sha256"] is None or len(f["sha256"]) == 64), t["id"]
            assert not f["url"].endswith("_RAW.tar"), t["id"]
            assert f["regenerated"] == ("/matrix/" in f["url"]), t["id"]
        text = datasets.access(t["key"])
        assert t["ftp"] in text and "{" not in text


def test_a_geo_series_is_named_by_its_accession_as_a_whole_or_by_its_superseries():
    # tools/paper_match.py: GSE851 is not named by GSE85149, and a paper that cites a SuperSeries names its parts.
    assert pm.archives_named("Data: GEO accession gse85149 (https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?"
                             "acc=GSE85149) and GSE1000.") == ["GEO:GSE85149", "GEO:GSE1000"]
    series = {"archive": "geo", "id": "GSE851", "key": "geo:gse851", "folder": "geo-gse851", "name": "A series",
              "papers": [], "superseries": ["GSE900"]}
    whole = pm.check(series, paper("10.1/a", relation="given"), text("Data are in GEO under accession GSE851."))
    assert whole["checks"]["names_this"] and whole["verdict"] == "primary"
    part = pm.check(series, paper("10.1/a", relation="given"), text("Data are in GEO under accession GSE85149."))
    assert not part["checks"]["names_this"] and part["checks"]["names_others"] == ["GEO:GSE85149"]
    superseries = pm.check(series, paper("10.1/a", relation="given"), text("All data: SuperSeries GSE900."))
    assert superseries["checks"]["names_this"] and superseries["checks"]["names_others"] == []


@pytest.mark.parametrize("text, expected", [
    ("GSE85149", ("GSE85149", "")),
    ("geo:gse85149", ("GSE85149", "")),
    ("GEO:GSE60361=https://doi.org/10.1126/Science.aaa1934", ("GSE60361", "10.1126/science.aaa1934")),
    ("https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE85149", ("GSE85149", "")),
    ("https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?targ=self&acc=gse85149=10.1/x", ("GSE85149", "10.1/x")),
])
def test_the_geo_builder_takes_an_accession_or_a_page(text, expected):
    assert tool.parse(text) == expected


@pytest.mark.parametrize("text", ["GSM2258542", "GPL16933", "https://zenodo.org/records/3924718", "two words"])
def test_anything_but_a_series_is_refused(text):
    with pytest.raises(SystemExit):
        tool.parse(text)


def test_a_series_or_sample_folder_replaces_the_last_three_digits():
    assert tool.folder("GSE85149", "series") == "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE85nnn/GSE85149/"
    assert tool.folder("GSE123", "series") == "https://ftp.ncbi.nlm.nih.gov/geo/series/GSEnnn/GSE123/"
    assert tool.folder("GSM2258542", "samples") == "https://ftp.ncbi.nlm.nih.gov/geo/samples/GSM2258nnn/GSM2258542/"


def test_dates_and_kinds():
    assert tool.iso_date("Aug 05 2016") == "2016-08-05"
    assert tool.kind_of("GSM1_a.CEL.gz") == "Affymetrix CEL"
    assert tool.kind_of("GSE1-GPL2_series_matrix.txt.gz") == "series matrix"
    assert tool.kind_of("counts.mtx.gz") == "Matrix Market"


SERIES = """^SERIES = GSE85149
!Series_title = Transcriptome   profiling of zebrafish brain
!Series_status = Public on Aug 05 2016
!Series_submission_date = Aug 03 2016
!Series_last_update_date = Aug 05 2016
!Series_pubmed_id = 111
!Series_summary = Hypoxia.
!Series_type = Expression profiling by array
!Series_sample_id = GSM2258542
!Series_sample_id = GSM2258543
!Series_platform_id = GPL16933
!Series_sample_organism = Danio rerio
!Series_relation = SubSeries of: GSE900
"""


def listing(*names: str) -> str:
    links = "".join(f'<a href="{n}">{n}</a>   2016-08-05 08:08   31M\n' for n in names)
    return f'<a href="/geo/series/GSE85nnn/">Parent Directory</a>\n{links}<a href="https://www.hhs.gov/x">x</a>'


def fake_ncbi(monkeypatch, filelist: str, sample_two: tuple[str, ...] = ("GSM2258543_b.CEL.gz",)):
    series = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE85nnn/GSE85149/"
    samples = "https://ftp.ncbi.nlm.nih.gov/geo/samples/GSM2258nnn/"
    pages = {
        f"{tool.SITE}?acc=GSE85149&targ=self&form=text&view=brief": SERIES,
        series + "suppl/": listing("GSE85149_RAW.tar", "filelist.txt"),
        series + "suppl/filelist.txt": filelist,
        series + "matrix/": listing("GSE85149_series_matrix.txt.gz"),
        samples + "GSM2258542/suppl/": listing("GSM2258542_a.CEL.gz"),
        samples + "GSM2258543/suppl/": listing(*sample_two),
        f"{tool.EUTILS}/esummary.fcgi?db=pubmed&retmode=json&id=111": json.dumps({"result": {"111": {
            "title": "A paper.", "pubtype": ["Journal Article"], "articleids": [{"idtype": "doi", "value": "10.1/P"}]}}}),
        "https://api.crossref.org/works/10.2/given": json.dumps({"message": {"title": ["Given"], "type": "journal-article"}}),
    }

    def text_of(url):
        if url not in pages:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return pages[url]
    monkeypatch.setattr(tool, "text_of", text_of)
    monkeypatch.setattr(tool, "head", lambda url: (10 if "matrix" not in url else 10 ** 9, "2016-08-03T17:25:34Z"))
    monkeypatch.setattr(tool, "sha256_of", lambda url: "f" * 64)


def test_a_target_lists_each_samples_files_at_its_own_address_and_not_the_tar(monkeypatch):
    fake_ncbi(monkeypatch, "#Archive/File\tName\nArchive\tGSE85149_RAW.tar\nFile\tGSM2258542_a.CEL.gz\n"
                           "File\tGSM2258543_b.CEL.gz\n")
    t = tool.target("GSE85149", hash_mb=1)
    assert t["id"] == "GSE85149" and t["published_version"] == "2016-08-05" and t["published"] == "2016-08-03"
    assert t["name"] == "Transcriptome profiling of zebrafish brain" and t["superseries"] == ["GSE900"]
    assert t["ftp"] == "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE85nnn/GSE85149/"
    paths = [f["path"] for f in t["files"]]
    assert paths == ["series/GSE85nnn/GSE85149/suppl/filelist.txt",
                     "series/GSE85nnn/GSE85149/matrix/GSE85149_series_matrix.txt.gz",
                     "samples/GSM2258nnn/GSM2258542/suppl/GSM2258542_a.CEL.gz",
                     "samples/GSM2258nnn/GSM2258543/suppl/GSM2258543_b.CEL.gz"]
    assert t["asset_count"] == 4 and t["species"] == ["Danio rerio"]
    matrix = t["files"][1]
    assert matrix["regenerated"] and matrix["sha256"] is None                # over --hash-mb
    assert all(not f["regenerated"] and f["sha256"] == "f" * 64 for f in t["files"] if f is not matrix)
    assert t["papers"] == [{"doi": "10.1/p", "title": "A paper", "pmid": "111", "relation": "pubmed_id",
                            "resource_type": "JournalArticle", "preprint": False}]


def test_the_tar_is_kept_when_a_file_it_bundles_is_not_at_its_sample(monkeypatch, capsys):
    fake_ncbi(monkeypatch, "File\tGSM2258542_a.CEL.gz\nFile\tGSM2258543_b.CEL.gz\n", sample_two=())
    t = tool.target("GSE85149", hash_mb=1)
    assert any(f["path"].endswith("GSE85149_RAW.tar") for f in t["files"])
    assert "is kept" in capsys.readouterr().err


def test_a_doi_given_by_hand_takes_the_place_of_the_series_papers(monkeypatch):
    fake_ncbi(monkeypatch, "File\tGSM2258542_a.CEL.gz\nFile\tGSM2258543_b.CEL.gz\n")
    t = tool.target("GSE85149=10.2/given", hash_mb=1)
    assert t["papers"] == [{"doi": "10.2/given", "title": "Given", "relation": "given",
                            "resource_type": "JournalArticle", "preprint": False}]
