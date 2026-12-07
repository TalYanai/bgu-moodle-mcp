"""Submission-status rules (shared by the MCP server and the app), auth handling, honest timestamps."""
import pytest

import bgu_manager as bm
import server as s


def _team_status(personal="new", team="submitted"):
    return {"lastattempt": {
        "submission": {"status": personal, "plugins": []},
        "teamsubmission": {"status": team, "timemodified": 1700000000, "plugins": [
            {"type": "file", "fileareas": [{"files": [{"filename": "team.pdf"}]}]}]},
        "canedit": True, "cansubmit": False}}


def test_team_assignment_reads_team_submission_first():
    f = s.submission_fields(_team_status(), team=True)
    assert f["status"] == "submitted" and f["submitted_files"] == ["team.pdf"]


def test_individual_assignment_reads_personal_submission():
    assert s.submission_fields(_team_status(), team=False)["status"] == "not_submitted"


def test_mcp_tool_and_app_agree_on_team_status(monkeypatch):
    def call(fn, **k):
        if fn == "core_webservice_get_site_info":
            return {"userid": 1, "functions": []}
        if fn == "mod_assign_get_assignments":
            return {"courses": [{"assignments": [{"id": 7, "name": "DB team", "teamsubmission": 1}]}]}
        if fn == "mod_assign_get_submission_status":
            return _team_status()
        if fn == "mod_quiz_get_quizzes_by_courses":
            return {"quizzes": []}
        raise AssertionError(fn)
    monkeypatch.setattr(s, "_call", call)
    tool = s.submission_status(68525)["assignments"][0]["status"]
    app = bm._submission_fields({"id": 7, "teamsubmission": 1}, 1)["status"]
    assert tool == app == "submitted"


class _Resp:
    status_code = 200

    def __init__(self, j):
        self.j = j

    def raise_for_status(self):
        pass

    def json(self):
        return self.j


def test_renewed_token_used_without_restart(monkeypatch):
    store = {"tok": "OLD"}
    monkeypatch.setattr(s.keyring, "get_password", lambda *a: store["tok"])

    def post(url, data, timeout):
        good = data["wstoken"] == "NEW"
        return _Resp({"userid": 1, "functions": []} if good else {"errorcode": "invalidtoken", "message": "x"})
    monkeypatch.setattr(s.httpx, "post", post)
    s.reset_auth()
    with pytest.raises(s.MoodleError) as e:
        s._site()
    assert e.value.code == "auth"
    store["tok"] = "NEW"  # get_token_password.py was run while the app is open
    assert s._site()["userid"] == 1


def test_access_exception_is_not_reported_as_expired_token():
    e = s.MoodleError("accessexception: Access control exception", "no_access")
    assert bm._err_code(e) == "no_access"
    assert "טוקן" not in bm._heb_error(e)


def test_bool_is_not_an_id():
    with pytest.raises(s.MoodleError):
        s._check_id(True, "courseid")


def test_same_name_boxes_flagged(monkeypatch):
    def call(fn, **k):
        if fn == "mod_assign_get_assignments":
            return {"courses": [{"id": 1, "assignments": [
                {"id": 1, "cmid": 1, "name": "HW"}, {"id": 2, "cmid": 2, "name": "HW"}, {"id": 3, "cmid": 3, "name": "X"}]}]}
        return {"quizzes": []}
    monkeypatch.setattr(bm.s, "_call", call)
    monkeypatch.setattr(bm, "_submission_fields", lambda a, me: {"status": "not_submitted", "submitted_files": [],
                                                                 "modified": None, "can_edit": True, "can_submit": True})
    rows = bm.build_assignments(1, {}, [1])["1"]["assignments"]
    assert [r.get("same_name_count") for r in rows] == [2, 2, None]


def test_fetched_stamp_is_oldest_course_when_one_fails(api, monkeypatch):
    old = 1_700_000_000
    bm._save(bm.CACHE_FILE, {"fetched": old, "course_fetched": {"1": old, "2": old}, "assignments": {}})
    monkeypatch.setattr(api, "_courses", lambda d=None: {1: "A", 2: "B"})

    def call(fn, **k):
        if fn == "core_webservice_get_site_info":
            return {"userid": 1, "functions": []}
        if fn == "core_course_get_contents":
            if k["courseid"] == 2:
                raise s.MoodleError("Moodle unreachable after retries (ConnectError)", "network")
            return []
        if fn == "mod_assign_get_assignments":
            return {"courses": []}
        return {"quizzes": [], "courses": []}
    monkeypatch.setattr(s, "_call", call)
    r = api.refresh()
    assert r["ok"]
    d = r["data"]
    assert d["partial"] is True
    assert d["course_fetched"]["2"] == old and d["course_fetched"]["1"] > old
    assert d["fetched"] == old  # not "updated now"
