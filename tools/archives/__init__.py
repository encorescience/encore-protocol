"""The registry's archive adapters: one module per archive, each defining ARCHIVE.

An adapter says everything the registry needs to know about an archive: how its datasets are named and
shown, where a dataset's page is, which target list holds its datasets, what an agent is told about reading
them, which hosts an agent's commands may reach, and, for an archive whose files need credentials, how the
files are put in place before an agent starts (stage), and the secrets that takes, and how a paper's text names
one of its datasets (names, also_named, bare_id). The details an agent reads are in docs/archives/<key>.md.

To add an archive, add a module here, a page docs/archives/<key>.md and tests tests/archives/test_<key>.py
(docs/archives.md, "Adding an archive"); nothing else lists them.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from roots import PROTOCOL  # noqa: E402

# Where stage() puts an archive's files: /tmp/<archive>/<id>/<version>/, readable by an agent's sandbox.
STAGED = Path("/tmp")


@dataclass(frozen=True)
class Name:
    """One way a paper's text names a dataset: a pattern whose first group is the identifier, and how the
    identifier is written after the archive's name ("{}" for its id, "doi:{}" for a DOI of one of its versions)."""
    pattern: str        # matched ignoring case
    form: str = "{}"
    case: str = "lower"   # "lower" or "upper": the identifier as found is put in this case; "" leaves it

    def found(self, text: str) -> list[str]:
        out = []
        for m in re.findall(self.pattern, text, re.I):
            m = m.lower() if self.case == "lower" else m.upper() if self.case == "upper" else m
            out.append(self.form.format(m))
        return out


@dataclass(frozen=True)
class Archive:
    key: str            # dandi: the first part of a dataset's key, and of its folder name (but for DANDI)
    label: str          # DANDI: how the site and the record name it
    name: str           # the DANDI Archive: in sentences
    url: str            # a dataset's page, with {id}; a target's own url, when it has one, wins
    access: str         # what an agent is told about reading a dataset, with the target's fields as {name}
    list: str           # the target list in targets/
    case: str = ""      # "upper" or "lower" when identifiers ignore case: keyed in lower case, shown in this one
    hosts: tuple[str, ...] = ()      # the hosts an agent's commands may reach to read it (encore check's sandbox)
    builder: str = ""   # the script that builds the target list (tools/build_<key>_targets.py), if any
    secrets: tuple[str, ...] = ()    # the environment variables stage() needs; the workflows pass them
    stage: Callable[[dict, Path], Path] | None = field(default=None, compare=False)
    # stage(target, root) puts the files of the target's pinned version under root/<archive>/<id>/<version>/,
    # checks them, and returns that directory. Only for an archive that agents cannot read directly.
    # How a paper's text names a dataset (tools/paper_match.py), each found as <name>:<form>, where name is "DANDI"
    # for DANDI and the archive's name otherwise: OpenNeuro:ds003374, PhysioNet:doi:10.13026/c2nc7f.
    names: tuple[Name, ...] = ()
    # The other forms that name a target, from its fields: the DOIs of its other versions, a record it belongs to.
    also_named: Callable[[dict], list[str]] | None = field(default=None, compare=False)
    # Whether the identifier anywhere in the text names the dataset. Not when an ordinary word can spell it (an OSF
    # GUID, a PhysioNet slug) or a longer identifier can hold it; then only names finds it. A short number (under six
    # digits) never names a dataset on its own, whatever this says.
    bare_id: bool = True

    @property
    def doc(self) -> Path:
        """The archive's page for agents and people."""
        return PROTOCOL / "docs" / "archives" / f"{self.key}.md"

    @property
    def cited_as(self) -> str:
        """How paper_match writes a dataset it names: DANDI, OpenNeuro, PhysioNet."""
        return "DANDI" if self.key == "dandi" else self.name

    def as_dict(self) -> dict:
        """The fields tools/datasets.py has always given as ARCHIVES[<archive>]."""
        out = {"label": self.label, "name": self.name, "url": self.url, "access": self.access, "list": self.list}
        return {**out, "case": self.case} if self.case else out


def _load() -> dict[str, Archive]:
    found = {}
    for info in pkgutil.iter_modules(__path__):
        archive = getattr(importlib.import_module(f"{__name__}.{info.name}"), "ARCHIVE", None)
        if isinstance(archive, Archive):
            found[archive.key] = archive
    # DANDI first, as the registry began with it; local and remote, which only encore check uses, last.
    order = ["dandi"] + sorted(set(found) - {"dandi", "local", "remote"}) + ["local", "remote"]
    return {k: found[k] for k in order if k in found}


ALL: dict[str, Archive] = _load()
