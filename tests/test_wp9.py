import time
from datetime import datetime

import bgu_manager as bm


def test_watching_closes_linked_makeup(api):
    api._urls = {"https://r/1"}
    api.add_makeups([{"course_id": "68525", "title": "שיעור 6", "rec_id": "r1", "link": "https://r/1"},
                     {"course_id": "68525", "title": "אחר"}])
    r = api.set_rec_watched("r1", True)
    assert [m["title"] for m in r["_closed"]] == ["שיעור 6"]
    assert [m["title"] for m in api.get_local()["makeups"]] == ["אחר"]


def test_missed_class_links_that_days_recording(api, monkeypatch):
    ts = int(datetime(2026, 11, 24, 10, 0, tzinfo=bm.s.TZ).timestamp())
    bm._save(bm.CACHE_FILE, {"recordings": {"68525": {"items": [
        {"id": "68525r1", "name": "הרצאה 6 – נרמול", "url": "https://rec/6", "lesson_ts": ts, "auto_kind": "הרצאה"}]}}})
    api._urls = {"https://rec/6"}
    api._mutate(lambda d: d["timetable"].append({"id": "c1", "day": "2", "start": "10:00", "end": "12:00",
                                                   "course_id": "68525", "course": "בסיסי נתונים", "kind": "שיעור"}))
    r = api.missed_class("c1", "2026-11-24")
    m = r["makeups"][0]
    assert m["rec_id"] == "68525r1" and m["link"] == "https://rec/6" and m["missed_date"] == "2026-11-24"
    r2 = api.missed_class("c1", "2026-12-01")  # no recording that day
    assert r2["makeups"][1]["rec_id"] == ""


def test_check_files_flags_each_file(api, tmp_path):
    ok, big, exe = tmp_path / "a.pdf", tmp_path / "b.pdf", tmp_path / "c.exe"
    ok.write_bytes(b"x"); big.write_bytes(b"x" * 3000); exe.write_bytes(b"x")
    api._assign_index = {"1": {"id": 1, "file_limits": {"enabled": True, "maxfiles": 2, "maxbytes": 2000, "types": ".pdf"}}}
    api._picked = {api._norm(p): str(p) for p in (ok, big, exe)}
    r = api.check_files("1", [str(ok), str(big), str(exe)])
    assert [bool(f["error"]) for f in r["files"]] == [False, True, True] and r["too_many"]


def test_quick_refresh_reuses_recent_submitted_only():
    now = time.time()
    recent = {"status": "submitted", "checked": now - 3600}
    old = {"status": "submitted", "checked": now - 5 * 86400}
    open_ = {"status": "not_submitted", "checked": now - 60}
    assert bm._can_reuse(recent, now + 86400, None, now, fast=True)
    assert not bm._can_reuse(recent, now + 86400, None, now, fast=False)
    assert not bm._can_reuse(old, now + 86400, None, now, fast=True)
    assert not bm._can_reuse(open_, now + 86400, None, now, fast=True)


def test_seed_courses_once(api, monkeypatch):
    monkeypatch.setattr(bm, "_detect_current_courses", lambda: [{"id": "5", "name": "קורס"}])
    api._seed_courses()
    assert api.get_local()["settings"]["courses"] == [{"id": "5", "name": "קורס"}]
    api.set_courses([{"id": "1", "name": "חדש"}])
    api._seed_courses()
    assert api.get_local()["settings"]["courses"] == [{"id": "1", "name": "חדש"}]


def test_academic_calendar_picks_current_or_flags_outside(api, monkeypatch, tmp_path):
    import json
    cal = {"source": "s", "semesters": [
        {"name": "א", "semester_start": "2026-10-18", "semester_end": "2027-01-15", "next_semester_start": "2027-02-28"}]}
    (tmp_path / "academic_calendar.json").write_text(json.dumps(cal), encoding="utf-8")
    monkeypatch.setattr(bm, "APP_DIR", tmp_path)

    class _D(bm.datetime):
        @classmethod
        def now(cls, tz=None):
            return bm.datetime(2026, 12, 2, tzinfo=tz)
    monkeypatch.setattr(bm, "datetime", _D)
    a = api.get_academic()
    assert a["name"] == "א" and not a.get("_outside") and a["source"] == "s"

    class _L(bm.datetime):
        @classmethod
        def now(cls, tz=None):
            return bm.datetime(2027, 3, 5, tzinfo=tz)
    monkeypatch.setattr(bm, "datetime", _L)
    assert api.get_academic()["_outside"] is True
