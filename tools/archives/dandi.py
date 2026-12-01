from . import Archive, Name

ARCHIVE = Archive(
    names=(Name(r"(?:dandiarchive\.org/dandiset/|10\.48324/dandi\.|\bdandi(?:set)?\s*(?:archive\s*)?[:#]?\s*)(\d{6})\b",
                case=""),),
    bare_id=False,   # six digits that any paper may hold: only after "DANDI", "dandiset", in its URL or its DOI
    key="dandi", label="DANDI", name="the DANDI Archive", url="https://dandiarchive.org/dandiset/{id}",
    access=("Use the DANDI API (docs/archives/dandi.md) and stream the NWB files; do not download "
            "them to disk."),
    list="dandisets.json", builder="tools/build_targets.py",
    hosts=("dandiarchive.org", "*.dandiarchive.org", "*.amazonaws.com"),
)
