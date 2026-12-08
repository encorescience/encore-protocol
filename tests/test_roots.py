"""The tools find the protocol beside themselves and the records in a registry's checkout (tools/roots.py), so that
they run from the installed package on any registry, as well as laid over one."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from encore_science import cli  # noqa: E402


def roots(protocol: Path, cwd: Path, **env) -> dict[str, str]:
    """What tools/roots.py, copied into PROTOCOL, finds when run in CWD."""
    full = {k: v for k, v in os.environ.items() if k != "ENCORE_REGISTRY"} | env
    out = subprocess.run([sys.executable, str(protocol / "tools" / "roots.py")], cwd=cwd, env=full,
                         capture_output=True, text=True, check=True).stdout
    return dict(line.split(": ", 1) for line in out.splitlines())


@pytest.fixture
def apart(tmp_path):
    """A protocol on its own, and a registry's checkout elsewhere."""
    protocol = tmp_path / "protocol"
    (protocol / "tools").mkdir(parents=True)
    shutil.copy(REPO / "tools" / "roots.py", protocol / "tools" / "roots.py")
    registry = tmp_path / "registry"
    (registry / "entries" / "x").mkdir(parents=True)
    (registry / "protocol.lock").write_text("v0.0.0\n")
    subprocess.run(["git", "init", "-q"], cwd=registry, check=True)
    return protocol, registry


def test_laid_over_a_registry_the_records_are_beside_the_tools(apart):
    protocol, registry = apart
    (registry / "tools").mkdir()
    shutil.copy(protocol / "tools" / "roots.py", registry / "tools" / "roots.py")
    found = roots(registry, apart[0])
    assert found == {"protocol": str(registry.resolve()), "registry": str(registry.resolve())}


def test_apart_the_records_are_in_the_checkout_the_command_runs_in(apart):
    protocol, registry = apart
    found = roots(protocol, registry / "entries" / "x")
    assert found == {"protocol": str(protocol.resolve()), "registry": str(registry.resolve())}


def test_encore_registry_names_the_records(apart, tmp_path):
    protocol, registry = apart
    assert roots(protocol, tmp_path, ENCORE_REGISTRY=str(registry))["registry"] == str(registry.resolve())


def test_encore_protocol_names_a_clone(monkeypatch, apart):
    protocol, _ = apart
    monkeypatch.setenv("ENCORE_PROTOCOL", str(protocol))
    assert cli.protocol_root() == protocol.resolve()
    monkeypatch.setenv("ENCORE_PROTOCOL", str(protocol / "tools"))
    with pytest.raises(cli.Stop):
        cli.protocol_root()


def test_encore_tool_runs_a_tool_on_the_checkout_here(monkeypatch, apart, capfd):
    protocol, registry = apart
    monkeypatch.setenv("ENCORE_PROTOCOL", str(protocol))
    monkeypatch.delenv("ENCORE_REGISTRY", raising=False)
    monkeypatch.chdir(registry / "entries")
    assert cli.main(["tool", "roots"]) == 0
    assert f"registry: {registry.resolve()}" in capfd.readouterr().out
    assert cli.main(["tool", "no-such-tool"]) == 1
    assert "roots.py" in capfd.readouterr().err


def test_the_wheel_carries_the_protocol():
    text = (Path(os.environ.get("PROTOCOL_ROOT") or REPO) / "pyproject.toml").read_text()
    for folder in ("docs", "schemas", "tools"):
        assert f'"{folder}" = "encore_science/protocol/{folder}"' in text
