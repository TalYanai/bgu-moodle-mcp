import bgu_manager as bm

NOW = 1_800_000_000


def base():
    return {"fetched": NOW - 86400,
            "assignments": {"1": {"assignments": [{"id": 1, "name": "HW1", "due": NOW + 86400, "url": "u1"}]}},
            "materials": {"1": {"files": [{"name": "שקפים 1", "fileurl": "f1", "url": "m1"}]}},
            "recordings": {"1": {"items": [{"name": "הרצאה 1", "url": "r1"}]}},
            "announcements": {"1": [{"id": "9:1", "subject": "ישן", "url": "a1"}]},
            "graded": {"1": {}}}


def test_detects_new_and_moved_items():
    prev = base()
    new = base()
    new["assignments"]["1"]["assignments"][0]["due"] = NOW + 3 * 86400
    new["assignments"]["1"]["assignments"].append({"id": 2, "name": "HW2", "due": NOW + 9 * 86400, "url": "u2"})
    new["materials"]["1"]["files"].append({"name": "שקפים 2", "fileurl": "f2", "url": "m2"})
    new["recordings"]["1"]["items"].append({"name": "הרצאה 2", "url": "r2"})
    new["announcements"]["1"].insert(0, {"id": "9:2", "subject": "החדר הוחלף", "url": "a2"})
    new["graded"]["1"] = {"55": {"item": "תרגיל 1", "graded": NOW - 100}}
    kinds = sorted(c["kind"] for c in bm.diff_changes(prev, new, NOW))
    assert kinds == ["asg_due", "asg_new", "file", "grade", "news", "rec"]


def test_unseen_changes_are_kept_and_not_duplicated():
    prev = base()
    prev["changes"] = [{"kind": "news", "cid": "1", "text": "x", "key": "news:9:0", "ts": NOW - 3600}]
    out = bm.diff_changes(prev, base(), NOW)
    assert [c["key"] for c in out] == ["news:9:0"]


def test_first_refresh_reports_nothing():
    assert bm.diff_changes({}, base(), NOW) == []


def test_no_grade_values_are_stored(monkeypatch):
    def call(fn, **k):
        return {"usergrades": [{"userid": 7, "gradeitems": [
            {"id": 3, "itemname": "תרגיל 1", "itemtype": "mod", "gradedategraded": NOW, "gradeformatted": "95"},
            {"id": 4, "itemname": "סה\"כ", "itemtype": "course", "gradedategraded": NOW}]}]}
    monkeypatch.setattr(bm.s, "_call", call)
    g = bm.build_graded([1], 7, [])
    assert g == {"1": {"3": {"item": "תרגיל 1", "graded": NOW}}}


def test_clear_changes(api):
    bm._save(bm.CACHE_FILE, {"changes": [{"key": "a"}, {"key": "b"}]})
    assert api.clear_changes(["a"]) == [{"key": "b"}]
    assert api.clear_changes(None) == []
