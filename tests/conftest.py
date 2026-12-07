"""Test isolation: no network, no keyring, no real %APPDATA% data. Every test gets its own temp data folder."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "app")]

import server as s  # noqa: E402
import bgu_manager as bm  # noqa: E402
import submit as sub  # noqa: E402


def _no_network(*a, **k):
    raise AssertionError("tests must not touch the network")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(bm, "DATA_DIR", tmp_path)
    monkeypatch.setattr(bm, "DATA_FILE", tmp_path / "data.json")
    monkeypatch.setattr(bm, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(bm, "MEDIA_FILE", tmp_path / "media.json")
    monkeypatch.setattr(bm, "AGENT_FILE", tmp_path / "agent.md")
    monkeypatch.setattr(s.httpx, "post", _no_network)
    monkeypatch.setattr(s.httpx, "get", _no_network)
    monkeypatch.setattr(s.httpx, "stream", _no_network)
    monkeypatch.setattr(s.keyring, "get_password", lambda *a: "TEST-TOKEN")
    monkeypatch.setattr(s, "_throttle", lambda: None)
    monkeypatch.setattr(sub, "_native_confirm", lambda t, m: False)  # nobody clicks "Yes" in tests
    s.reset_auth()
    yield tmp_path
    s.reset_auth()


@pytest.fixture
def api():
    return bm.Api()
