"""Tests for tools/archives/dryad.py: staging a pinned version's files and checking them."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import datasets  # noqa: E402
from archives import dryad  # noqa: E402

NEW, OLD = b"a file Dryad lists with a SHA-256", b"a 2019 file Dryad lists with an MD5 only"


def _dryad(monkeypatch, md5=hashlib.md5(OLD).hexdigest()):
    """Dryad's API, offline: the version's public file list, and the downloads."""
    listing = {"_embedded": {"stash:files": [
        {"path": "new.csv", "digestType": "sha-256", "digest": hashlib.sha256(NEW).hexdigest(),
         "_links": {"self": {"href": "/api/v2/files/1"}}},
        {"path": "old.zip", "digestType": "md5", "digest": md5, "_links": {"self": {"href": "/api/v2/files/2"}}}]},
        "_links": {}}
    listed = []
    def urlopen(url, timeout=None):
        listed.append(url)
        return io.BytesIO(json.dumps(listing).encode())
    class Opener:
        def open(self, req, timeout=None):
            return io.BytesIO({"1": NEW, "2": OLD}[req.full_url.split("/")[-2]])
    monkeypatch.setattr(dryad.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(dryad.urllib.request, "build_opener", lambda *a: Opener())
    monkeypatch.setattr(dryad, "_token", lambda: "token")
    return listed


def _target(old_sha256=None):
    return {"id": "m31b1h7", "published_version": "94811", "files": [
        {"path": "new.csv", "file_id": 1, "sha256": hashlib.sha256(NEW).hexdigest()},
        {"path": "old.zip", "file_id": 2, "sha256": old_sha256}]}


def test_a_file_dryad_lists_with_an_md5_only_is_checked_against_it(monkeypatch, tmp_path):
    # 2026-11-25: DRYAD:m31b1h7's one file, from 2019, has an MD5 in Dryad's file list and no SHA-256, so the
    # registry's list named its SHA-256 as None and staging refused the file ("not the listed None").
    listed = _dryad(monkeypatch)
    dest = dryad.stage(_target(), tmp_path)
    assert (dest / "old.zip").read_bytes() == OLD and (dest / "new.csv").read_bytes() == NEW
    assert listed == [f"{dryad.API}/versions/94811/files"]
    assert dryad.stage(_target(), tmp_path) == dest                 # staged files are checked, not downloaded again


def test_a_file_that_does_not_match_its_md5_is_refused(monkeypatch, tmp_path):
    _dryad(monkeypatch, md5=hashlib.md5(b"something else").hexdigest())
    with pytest.raises(RuntimeError, match="old.zip: MD5 .* not the listed"):
        dryad.stage(_target(), tmp_path)
    assert not (tmp_path / "dryad" / "m31b1h7" / "94811" / "old.zip").exists()


def test_the_file_list_is_not_read_when_every_file_has_a_sha256(monkeypatch, tmp_path):
    listed = _dryad(monkeypatch)
    dryad.stage(_target(old_sha256=hashlib.sha256(OLD).hexdigest()), tmp_path)
    assert listed == []


class _Clock:
    """The adapter's clock: a sleep moves it on, and is noted."""
    def __init__(self, monkeypatch, now=1_000_000.0):
        self.now, self.slept = now, []
        monkeypatch.setattr(dryad.time, "time", lambda: self.now)
        monkeypatch.setattr(dryad.time, "sleep", self.sleep)

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def _refusing(clock, clears, limit="100", reset=True, code=429):
    """An opener whose downloads are refused until `clears`, then give the file."""
    asked = []
    class Opener:
        def open(self, req, timeout=None):
            asked.append(req.full_url)
            if clock.now < clears:
                headers = {"RateLimit-Reset": str(int(clears)), "RateLimit-Limit": limit} if reset else {}
                raise urllib.error.HTTPError(req.full_url, code, "refused", headers, None)
            return io.BytesIO({"1": NEW, "2": OLD}[req.full_url.split("/")[-2]])
    return Opener(), asked


def test_a_refused_download_waits_until_the_limit_clears(monkeypatch, tmp_path, capsys):
    # 2026-12-25: the hour's 100 downloads were used up twice, and four papers stopped on the 429 they got.
    _dryad(monkeypatch)
    clock = _Clock(monkeypatch)
    opener, asked = _refusing(clock, clock.now + 900)
    monkeypatch.setattr(dryad.urllib.request, "build_opener", lambda *a: opener)
    dest = dryad.stage(_target(), tmp_path)
    assert (dest / "new.csv").read_bytes() == NEW and (dest / "old.zip").read_bytes() == OLD
    assert len(clock.slept) == 1 and 905 <= clock.slept[0] <= 960
    assert len(asked) == 3                                          # the refused one, again, and the other file
    assert "limit of 100 requests is used up: waiting until 1970-01-12" in capsys.readouterr().out


def test_a_limit_that_clears_too_late_stops_at_once_and_says_when(monkeypatch, tmp_path):
    _dryad(monkeypatch)
    clock = _Clock(monkeypatch)
    opener, _ = _refusing(clock, clock.now + 10 * 3600, limit="500")
    monkeypatch.setattr(dryad.urllib.request, "build_opener", lambda *a: opener)
    with pytest.raises(RuntimeError, match="limit of 500 requests is used up .*until 1970-01-12 23:4.* UTC"):
        dryad.stage(_target(), tmp_path)
    assert clock.slept == []


def test_the_waits_of_one_staging_are_limited_in_all(monkeypatch, tmp_path):
    _dryad(monkeypatch)
    clock = _Clock(monkeypatch)
    opener, _ = _refusing(clock, clock.now + 10 * 3600, reset=False)
    monkeypatch.setattr(dryad.urllib.request, "build_opener", lambda *a: opener)
    with pytest.raises(RuntimeError, match="too long"):
        dryad.stage(_target(), tmp_path)
    assert clock.slept == [60, 120, 240, 480, 960, 1920] and sum(clock.slept) <= dryad.MAX_WAIT


def test_another_error_is_not_waited_for(monkeypatch, tmp_path):
    _dryad(monkeypatch)
    clock = _Clock(monkeypatch)
    opener, asked = _refusing(clock, clock.now + 900, code=403)
    monkeypatch.setattr(dryad.urllib.request, "build_opener", lambda *a: opener)
    with pytest.raises(urllib.error.HTTPError):
        dryad.stage(_target(), tmp_path)
    assert clock.slept == [] and len(asked) == 1


def test_a_dryad_dataset_is_named_by_its_doi_and_pinned_by_its_version_id():
    key = datasets.parse("DRYAD:BVQ83BKK9")
    found = next(t for t in datasets.targets() if t["key"] == key)
    assert key == "dryad:bvq83bkk9" and found["folder"] == "dryad-bvq83bkk9"
    assert datasets.label(key) == "DRYAD:bvq83bkk9" and datasets.parse("dryad-bvq83bkk9") == key
    assert found["doi"] == "10.5061/dryad.bvq83bkk9"
    assert f'/versions/{found["published_version"]}/files' in datasets.access(key)
