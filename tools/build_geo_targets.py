"""Build targets/geo.json, the registry's list of GEO datasets, from their series accessions.

    python tools/build_geo_targets.py GSE85149 GSE102827=10.1038/s41593-017-0029-5 \
        https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE60361 [--out targets/geo.json]

GEO holds about 250,000 series, most outside neuroscience, so the list is chosen, not crawled. Give each dataset as
its accession or its page, optionally followed by =<paper DOI>. A series names its papers by PubMed ID
(!Series_pubmed_id), which the builder turns into DOIs with PubMed's E-utilities; a DOI given by hand is used in
their place, for a series that names no paper or names the wrong one. Give the research paper that reports findings
from the data.

A series is not versioned: NCBI records the date it was last updated, and a submitter can replace files without a
new accession. So published_version is that date, and every file is listed with its size and modification time from
NCBI's file server (a HEAD request), and with its SHA-256 when it is at most --hash-mb megabytes, which the builder
downloads to compute (GEO publishes no checksums). NCBI rebuilds a series matrix from time to time, so a series
matrix is marked regenerated: a change to it is not a change to the series. The files are the series' supplementary files (suppl/) and series
matrix (matrix/), and each sample's supplementary files (samples/<GSM...nnn>/<GSM>/suppl/). The series' <GSE>_RAW.tar
bundles the samples' files, so it is left out when every file its filelist.txt names is at a sample's own address,
and kept, with a warning, when not. Raw reads in SRA and controlled-access data in dbGaP are not listed
(docs/archives/geo.md).

A dataset is named by its accession, which ignores case (GEO:GSE85149, folder geo-gse85149).
"""

from __future__ import annotations

import argparse
import datetime
import email.utils
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi"
FTP = "https://ftp.ncbi.nlm.nih.gov/geo"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def fetch(url: str, method: str = "GET", tries: int = 4):
    """A response, retrying NCBI's throttling (429) and server errors with backoff."""
    for attempt in range(tries):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": "build_geo_targets"})
        try:
            return urllib.request.urlopen(req, timeout=300)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
        except urllib.error.URLError:
            if attempt == tries - 1:
                raise
        time.sleep(2 ** attempt)
    raise AssertionError("unreachable")


def text_of(url: str) -> str:
    with fetch(url) as r:
        return r.read().decode("utf-8", "replace")


def title_of(doi: str) -> tuple[str, bool]:
    """The work's title, and whether Crossref calls it a preprint; ("", False) for a DOI Crossref does not hold."""
    try:
        work = json.loads(text_of(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}"))["message"]
    except Exception:
        return "", False
    title = re.sub(r"<[^>]+>", "", (work.get("title") or [""])[0])
    return " ".join(html.unescape(title).split()), work.get("type") == "posted-content"


def clean_doi(text: str | None) -> str:
    text = (text or "").strip().lower()
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", "", text)


def parse(spec: str) -> tuple[str, str]:
    """A series accession (GSE<n>, upper case) and a paper DOI or "", from one argument."""
    found_paper = re.fullmatch(r"(.+?)=((?:https?://(?:dx\.)?doi\.org/)?10\.\S+)", spec.strip(), re.I)
    item, paper = found_paper.groups() if found_paper else (spec.strip(), "")
    found = re.fullmatch(r"(?:geo:)?(GSE\d+)/?", item.strip(), re.I) or re.search(r"[?&]acc=(GSE\d+)\b", item, re.I)
    if not found:
        raise SystemExit(f"error: not a GEO series accession or page: {item!r}")
    return found.group(1).upper(), clean_doi(paper)


def folder(accession: str, kind: str) -> str:
    """The address of a series' or sample's folder: GSE85149 is series/GSE85nnn/GSE85149/, GSE123 series/GSEnnn/."""
    prefix, digits = accession[:3], accession[3:]
    return f"{FTP}/{kind}/{prefix}{digits[:-3]}nnn/{accession}/"


def soft(accession: str) -> dict[str, list[str]]:
    """The !Series_ (or !Sample_) fields of an accession's SOFT text, each a list of its values."""
    fields: dict[str, list[str]] = {}
    for line in text_of(f"{SITE}?acc={accession}&targ=self&form=text&view=brief").splitlines():
        found = re.match(r"!(?:Series|Sample)_(\w+) = ?(.*)", line)
        if found:
            fields.setdefault(found.group(1), []).append(found.group(2).strip())
    if not fields:
        raise SystemExit(f"error: GEO:{accession} has no public record")
    return fields


def iso_date(geo_date: str) -> str:
    """GEO's "Aug 05 2016" as 2016-08-05."""
    month, day, year = geo_date.split()
    return f"{int(year):04d}-{MONTHS[month]:02d}-{int(day):02d}"


def listing(url: str) -> list[str]:
    """The files (not folders) in one of NCBI's directory listings; [] for a folder that does not exist."""
    try:
        page = text_of(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    names = re.findall(r'<a href="([^"/?][^"]*)">', page)
    return [urllib.parse.unquote(n) for n in names if not n.endswith("/") and not n.startswith(("http:", "https:"))]


def head(url: str) -> tuple[int | None, str]:
    """A file's size and modification time (ISO 8601, UTC) from a HEAD request."""
    with fetch(url, method="HEAD") as r:
        length, modified = r.headers.get("Content-Length"), r.headers.get("Last-Modified")
    when = email.utils.parsedate_to_datetime(modified).astimezone(datetime.timezone.utc) if modified else None
    return (int(length) if length is not None else None), (when.isoformat().replace("+00:00", "Z") if when else "")


def sha256_of(url: str) -> str:
    digest = hashlib.sha256()
    with fetch(url) as r:
        for block in iter(lambda: r.read(2 ** 20), b""):
            digest.update(block)
    return digest.hexdigest()


def kind_of(name: str) -> str:
    base = re.sub(r"\.(gz|bz2|zip)$", "", name.lower())
    if base.endswith("_series_matrix.txt"):
        return "series matrix"
    ext = base.rsplit(".", 1)[-1] if "." in base else ""
    return {"cel": "Affymetrix CEL", "idat": "Illumina IDAT", "gpr": "GenePix", "txt": "text", "tsv": "TSV",
            "csv": "CSV", "tab": "TSV", "xlsx": "Excel", "xls": "Excel", "mtx": "Matrix Market", "h5": "HDF5",
            "h5ad": "AnnData", "loom": "Loom", "rds": "R data", "rda": "R data", "rdata": "R data", "bw": "bigWig",
            "bigwig": "bigWig", "bed": "BED", "narrowpeak": "BED", "broadpeak": "BED", "wig": "wiggle",
            "bedgraph": "bedGraph", "bam": "BAM", "vcf": "VCF", "tar": "tar", "pdf": "PDF",
            "json": "JSON"}.get(ext, ext or "no extension")


def papers_of(pubmed_ids: list[str]) -> list[dict]:
    """A paper for each PubMed ID with a DOI, from PubMed's summaries."""
    if not pubmed_ids:
        return []
    summary = json.loads(text_of(f"{EUTILS}/esummary.fcgi?db=pubmed&retmode=json&id={','.join(pubmed_ids)}"))
    out = []
    for pmid in pubmed_ids:
        record = summary.get("result", {}).get(pmid, {})
        doi = next((a["value"] for a in record.get("articleids", []) if a.get("idtype") == "doi"), "")
        if not doi:
            print(f"warning: PubMed {pmid} has no DOI; give the paper as <GSE>=<paper DOI>", file=sys.stderr)
            continue
        preprint = "Preprint" in (record.get("pubtype") or [])
        out.append({"doi": clean_doi(doi), "title": " ".join(html.unescape(record.get("title") or "").split()).rstrip("."),
                    "pmid": pmid, "relation": "pubmed_id", "resource_type": "Preprint" if preprint else "JournalArticle",
                    "preprint": preprint})
    return out


def target(spec: str, hash_mb: float, workers: int = 8) -> dict:
    accession, given = parse(spec)
    meta = soft(accession)
    if (meta.get("status") or [""])[0] and not meta["status"][0].startswith("Public"):
        raise SystemExit(f"error: GEO:{accession} is not public ({meta['status'][0]})")
    base = folder(accession, "series")
    samples = meta.get("sample_id", [])

    # The files: the series' supplementary files and matrix, and each sample's supplementary files.
    series_suppl = listing(base + "suppl/")
    with ThreadPoolExecutor(workers) as pool:
        sample_files = dict(zip(samples, pool.map(lambda s: listing(folder(s, "samples") + "suppl/"), samples)))
    urls = [base + "suppl/" + n for n in series_suppl] + [base + "matrix/" + n for n in listing(base + "matrix/")]
    for sample, names in sample_files.items():
        urls += [folder(sample, "samples") + "suppl/" + n for n in names]
    raw_tar = f"{accession}_RAW.tar"
    if raw_tar in series_suppl:
        bundled = [line.split("\t")[1] for line in text_of(base + "suppl/filelist.txt").splitlines()
                   if line.startswith("File\t")] if "filelist.txt" in series_suppl else []
        at_samples = {n for names in sample_files.values() for n in names}
        missing = [n for n in bundled if n not in at_samples]
        if bundled and not missing:
            urls.remove(base + "suppl/" + raw_tar)
        else:
            print(f"warning: GEO:{accession}: {raw_tar} holds {len(missing) or 'unlisted'} files not at their samples' "
                  "addresses, so it is kept", file=sys.stderr)

    with ThreadPoolExecutor(workers) as pool:
        heads = list(pool.map(head, urls))
    # NCBI rebuilds a series matrix from the series' records from time to time, long after the last update.
    files = [{"path": url[len(FTP) + 1:], "url": url, "size": size, "modified": modified, "sha256": None,
              "regenerated": "/matrix/" in url} for url, (size, modified) in zip(urls, heads)]
    small = [f for f in files if f["size"] is not None and f["size"] <= hash_mb * 1e6]
    with ThreadPoolExecutor(workers) as pool:
        for f, digest in zip(small, pool.map(lambda f: sha256_of(f["url"]), small)):
            f["sha256"] = digest

    papers = papers_of(meta.get("pubmed_id", []))
    if given:
        title, preprint = title_of(given)
        papers = [p for p in papers if p["doi"] == given] or [{"doi": given, "title": title, "relation": "given",
                                                              "resource_type": "Preprint" if preprint else
                                                              "JournalArticle", "preprint": preprint}]
    relations = meta.get("relation", [])
    superseries = [m.group(1) for r in relations if (m := re.match(r"SubSeries of: (GSE\d+)", r))]
    subseries = [m.group(1) for r in relations if (m := re.match(r"SuperSeries of: (GSE\d+)", r))]
    sra = [r.split(": ", 1)[1] for r in relations if r.startswith("SRA: ")]
    names = [f["path"].rsplit("/", 1)[-1].lower() for f in files]
    return {
        "id": accession,
        "name": " ".join((meta.get("title") or [""])[0].split()),
        "url": f"{SITE}?acc={accession}",
        "ftp": base,
        "published_version": iso_date(meta["last_update_date"][0]),
        "published": iso_date(meta["submission_date"][0]) if meta.get("submission_date") else None,
        "series_type": meta.get("type", []),
        "platforms": meta.get("platform_id", []),
        "samples": samples,
        "superseries": superseries,
        "subseries": subseries,
        "sra": sra,
        "description": " ".join(" ".join(meta.get("summary", [])).split()),
        "overall_design": " ".join(" ".join(meta.get("overall_design", [])).split()),
        "asset_count": len(files),
        "size_gb": round(sum(f["size"] or 0 for f in files) / 1e9, 4),
        "data_standards": sorted({kind_of(n) for n in names}),
        "files": files,
        "readme": any(n.startswith("readme") for n in names),
        "code": [],
        "species": sorted(set(meta.get("sample_organism", []) or meta.get("platform_organism", []))),
        "approaches": meta.get("type", []),
        "keywords": [],
        "papers": papers,
        "catalystneuro": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("items", nargs="+", help="GSE<n> or its page, then optionally =<paper DOI>")
    parser.add_argument("--out", type=Path, default=ROOT / "targets" / "geo.json")
    parser.add_argument("--note", default="GEO series chosen by hand, each with the research paper that reports "
                                          "findings from its data.")
    parser.add_argument("--hash-mb", type=float, default=200,
                        help="the largest file whose SHA-256 the builder computes, in MB (it downloads each)")
    args = parser.parse_args()
    targets = [target(s, args.hash_mb) for s in args.items]
    for t in targets:
        if not t["papers"]:
            print(f"warning: GEO:{t['id']} names no paper; give one as {t['id']}=<paper DOI>", file=sys.stderr)
        elif not all(p["title"] for p in t["papers"]):
            print(f"warning: GEO:{t['id']}: no title for one of its papers", file=sys.stderr)
        if t["subseries"]:
            print(f"warning: GEO:{t['id']} is a SuperSeries; its data are in {', '.join(t['subseries'])}",
                  file=sys.stderr)
        unhashed = sum(1 for f in t["files"] if f["sha256"] is None)
        if unhashed:
            print(f"note: GEO:{t['id']}: {unhashed} files over {args.hash_mb:g} MB have no SHA-256", file=sys.stderr)
    out = {"schema_version": 1, "archive": "geo",
           "generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "source": f"Each series' SOFT text ({SITE}), NCBI's file listings under {FTP}, and PubMed's E-utilities, "
                     "chosen by hand (tools/build_geo_targets.py)",
           "note": args.note,
           "counts": {"with_a_paper": sum(1 for t in targets if t["papers"])}, "targets": targets}
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {len(targets)} targets to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
