"""Where the protocol is, and where the records are.

PROTOCOL is the folder that holds this protocol's docs/, schemas/ and tools/: a clone of encore-protocol, the copy
installed with the encore-science package, or a checkout of a registry the protocol is laid over.

REGISTRY is the checkout of a registry whose records the tools read and write (claims/, attempts/, entries/, papers/,
targets/ and the rest). It is, in order:

1. the folder ENCORE_REGISTRY names;
2. PROTOCOL itself, when the protocol is laid over a registry's checkout, as the agent runs do;
3. the top of the git checkout the command runs in;
4. the folder the command runs in.

So `encore tool entry.py check` in a clone of any registry checks that registry's records, with the protocol of the
installed package.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

PROTOCOL = Path(__file__).resolve().parents[1]


def is_registry(path: Path) -> bool:
    """A registry's checkout names the protocol version it runs in protocol.lock; one from before the protocol had
    a repository of its own (2026-11-23) holds the protocol itself, beside its attempts."""
    return (path / "protocol.lock").is_file() or (path / "attempts").is_dir()


def find_registry(cwd: Path | None = None) -> Path:
    named = os.environ.get("ENCORE_REGISTRY")
    if named:
        return Path(named).expanduser().resolve()
    if is_registry(PROTOCOL):
        return PROTOCOL
    here = Path(cwd or Path.cwd()).resolve()
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=here, capture_output=True, text=True,
                             check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        top = ""
    return Path(top) if top else here


REGISTRY = find_registry()


if __name__ == "__main__":
    print(f"protocol: {PROTOCOL}\nregistry: {REGISTRY}")
