"""GEO (www.ncbi.nlm.nih.gov/geo), NCBI's Gene Expression Omnibus of functional genomics data: docs/archives/geo.md.

A dataset is a GEO series, named by its accession, which ignores case (GEO:GSE85149, folder geo-gse85149). A series
is not versioned: NCBI records the date it was last updated, and its submitter can replace files. So the target list
pins a series by that date (published_version) and by the size and modification time of every file it lists, and the
builder records the SHA-256 of each file it read whole (null for a file too large to read). GEO publishes no
checksums of its own. NCBI rebuilds a series matrix from the series' records from time to time, long after the
series was last updated, so a series matrix is marked regenerated, and a change to it alone does not stop an agent.

Every file is on NCBI's public file server, readable over HTTPS without an account, with range requests: the series'
supplementary files and series matrix, and each sample's (GSM) supplementary files. A series' GSE<n>_RAW.tar bundles
the samples' files, which are also at each sample's own address, so the list gives them there. Raw sequencing reads
are in SRA, not GEO, and controlled-access data in dbGaP; neither is a target's files. Agents read the files
directly: no stage(), no secrets.
"""

from . import Archive, Name

ARCHIVE = Archive(
    # A series' accession, alone or in a link, and a SuperSeries it belongs to, which a paper often cites in place
    # of its parts. Only as a whole: GSE851 is not named by GSE85149, so the accession alone does not do.
    names=(Name(r"(?<![A-Za-z0-9])(GSE\d+)(?!\d)", case="upper"),),
    also_named=lambda t: [s.upper() for s in t.get("superseries") or []],
    bare_id=False,
    key="geo", label="GEO", name="GEO", url="https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={id}", case="upper",
    access=("Read the files anonymously, as docs/archives/geo.md says. The series is not versioned: the "
            "target list pins it by its last update ({published_version}) and gives every file with its URL, size, "
            "modification time and, for a file the builder read whole, its SHA-256. Its files are the series' "
            "supplementary files and series matrix, under {ftp}, and each sample's supplementary files, under "
            "https://ftp.ncbi.nlm.nih.gov/geo/samples/. Read each file from its URL in the list, into memory, with "
            "pandas or fsspec (block_size=2**20); open a .gz with gzip and a .tar in place with tarfile, and read a "
            "sample's file from its own address, not from the series' _RAW.tar. Check what you read against the "
            "list: its SHA-256 when the list gives one, and otherwise its size. If a submitter's file differs from "
            "the list, the series has changed since it was pinned: say so and stop. NCBI rebuilds a series matrix "
            "(\"regenerated\": true in the list) from time to time, so a matrix that differs is not a change to the "
            "series: read it, and say in the notebook which copy you read. Read the "
            "series' metadata (samples, their characteristics, platform) from the series matrix or from "
            "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc={id}&targ=all&form=text&view=brief (SOFT text), "
            "and a platform's annotation (GPL) the same way, or with GEOparse. Do not download raw reads from SRA, "
            "and do not download whole datasets to disk."),
    list="geo.json", builder="tools/build_geo_targets.py",
    hosts=("ftp.ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov", "eutils.ncbi.nlm.nih.gov"),
)
