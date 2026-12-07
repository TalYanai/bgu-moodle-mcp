import bgu_manager as bm


def test_batch_makeups_and_undo(api):
    api._urls = {"https://moodle.bgu.ac.il/moodle/mod/assign/view.php?id=1"}
    items = [{"course_id": "68525", "course": "בסיסי נתונים", "kind": "השלמת שיעור", "title": "שיעור 6",
              "missed_date": "2026-11-20", "plan_date": "2026-12-06", "link": "https://moodle.bgu.ac.il/moodle/mod/assign/view.php?id=1"},
             {"course_id": "68408", "title": "תרגול 4", "plan_date": "not-a-date", "link": "https://evil.example/x"},
             {"course_id": "68408", "title": ""}]
    r = api.add_makeups(items)
    assert len(r["_created"]) == 2
    mk = api.get_local()["makeups"]
    assert mk[0]["link"].startswith("https://moodle") and mk[1]["link"] == "" and mk[1]["plan_date"] == ""
    api.delete_makeups(r["_created"])
    assert api.get_local()["makeups"] == []


def test_undo_restore_accepts_new_ids(api):
    api.add_makeup({"course": "x", "title": "t"})
    m = api.get_local()["makeups"][0]
    api.complete_makeup(m["id"])
    api.restore_makeup(m)
    assert api.get_local()["makeups"][0]["id"] == m["id"]


def test_reserve_periods(api):
    assert api.add_reserve({"from": "2026-12-10", "to": "2026-12-01"}).get("_error")
    api.add_reserve({"from": "2026-11-01", "to": "2026-11-21"})
    p = api.get_local()["reserve_periods"]
    assert len(p) == 1
    api.delete_reserve(p[0]["id"])
    assert api.get_local()["reserve_periods"] == []
