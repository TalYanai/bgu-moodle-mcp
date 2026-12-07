import json
import time

import pytest

import bgu_manager as bm
import submit as sub

A = {"id": 11, "cmid": 5, "name": "HW4", "drafts": True, "requires_statement": False,
     "file_limits": {"enabled": True, "maxfiles": 2, "maxbytes": 10**6, "types": ".pdf"}}


@pytest.fixture
def pdf(tmp_path):
    f = tmp_path / "hw.pdf"
    f.write_bytes(b"x" * 2000)
    return f


def test_live_without_yes_never_uploads(pdf, monkeypatch):
    seen = {}
    monkeypatch.setattr(sub, "_native_confirm", lambda t, m: seen.setdefault("msg", m) and False)
    monkeypatch.setattr(sub, "_upload", lambda p: pytest.fail("uploaded without confirmation"))
    with pytest.raises(sub.SubmitCancelled):
        sub.submit(A, [str(pdf)], False, "live", details="קורס: X")
    assert "hw.pdf" in seen["msg"] and "קורס: X" in seen["msg"]


def test_dryrun_sends_nothing_and_shows_no_dialog(pdf, monkeypatch):
    monkeypatch.setattr(sub, "_native_confirm", lambda t, m: pytest.fail("dialog in dryrun"))
    assert sub.submit(A, [str(pdf)], False, "dryrun")["dryrun"]


def test_off_mode_refuses(pdf):
    with pytest.raises(sub.SubmitError):
        sub.submit(A, [str(pdf)], False, "off")


def test_wrong_extension_blocked(tmp_path):
    f = tmp_path / "hw.exe"
    f.write_bytes(b"x")
    with pytest.raises(sub.SubmitError):
        sub.validate_files(A, [str(f)])


def test_submit_and_refresh_exclude_each_other(api, pdf):
    with api._refresh_lock:
        assert api.submit_assignment("11", [str(pdf)], False).get("busy")
    with api._submit_lock:
        assert api.refresh().get("busy")


def test_row_reread_after_submit_survives_refresh(api):
    bm._save(bm.CACHE_FILE, {"assignments": {"1": {"assignments": [
        {"id": 11, "status": "submitted", "submitted_files": ["hw.pdf"], "can_edit": True}]}}})
    started = time.time() - 5
    api._touched["11"] = time.time()
    data = {"assignments": {"1": {"assignments": [{"id": 11, "status": "not_submitted", "status_reused": True}]}}}
    api._keep_newer_rows(data, started)
    row = data["assignments"]["1"]["assignments"][0]
    assert row["status"] == "submitted" and "status_reused" not in row


def test_live_rechecks(api):
    now = time.time()
    api._assign_index = {"11": {**A, "due": now - 3600}, "12": {"id": 12, "name": "HW4"}}
    bm._save(bm.CACHE_FILE, {"assignments": {"1": {"assignments": [{"id": 11}, {"id": 12}]}}})
    with pytest.raises(sub.SubmitError):
        api._live_details("11", {**A, "cutoff": now - 10}, {"can_edit": True})
    with pytest.raises(sub.SubmitError):
        api._live_details("11", A, {"can_edit": False, "status": "submitted"})
    d = api._live_details("11", api._assign_index["11"],
                          {"can_edit": True, "status": "submitted", "submitted_files": ["old.pdf"]})
    assert "באיחור" in d and "שם זהה" in d and "old.pdf" in d


def test_code_files_never_launched(api, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(bm.subprocess, "Popen", lambda a, **k: calls.append(("notepad", a[1])))
    monkeypatch.setattr(bm.os, "startfile", lambda p: calls.append(("start", p)), raising=False)
    course = tmp_path / "course"
    course.mkdir()
    (course / "evil.py").write_text("print(1)")
    (course / "a.zip").write_bytes(b"z")
    monkeypatch.setattr(api, "_course_dir", lambda cid: course)
    api.open_local("1", "evil.py")
    api.open_local("1", "a.zip")
    assert calls[0][0] == "notepad"
    assert calls[1] == ("start", str(course.resolve()))


def test_live_mode_reset_on_start(api):
    bm.DATA_FILE.write_text(json.dumps({"settings": {"submit_mode": "live"}}), encoding="utf-8")
    api._reset_live()
    assert json.loads(bm.DATA_FILE.read_text(encoding="utf-8"))["settings"]["submit_mode"] == "off"
