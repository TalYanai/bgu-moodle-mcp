"""Read-only MCP server for BGU Moodle (Web Services REST, student token).

Safety properties:
  * Only functions in ALLOWED_FUNCTIONS can ever be called (and only if the site grants them).
  * Token comes from Windows Credential Manager only, never returned or logged.
  * Downloads: https + moodle.bgu.ac.il + pluginfile paths only, into C:\\Uni\\<course>.
  * No participant lists / other students' details are returned.
"""
import html
import logging
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

import httpx
import keyring
from mcp.server.mcpserver import MCPServer

# httpx logs full request URLs; downloads carry the token in the query string, so keep it silent.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)
    logging.getLogger(_name).propagate = False

MOODLE_URL = os.environ.get("MOODLE_URL", "https://moodle.bgu.ac.il/moodle").rstrip("/")
ALLOWED_HOSTS = {"moodle.bgu.ac.il", "moodle2.bgu.ac.il"}
_host = urlparse(MOODLE_URL)
if _host.scheme != "https" or _host.hostname not in ALLOWED_HOSTS:
    raise SystemExit("MOODLE_URL must be https on moodle.bgu.ac.il or moodle2.bgu.ac.il")

TZ = ZoneInfo("Asia/Jerusalem")
DOWNLOAD_ROOT = Path(r"C:\Uni")
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
MIN_INTERVAL = 0.5  # seconds between requests
MAX_RETRIES = 4

# Closed allowlist: read-only functions only. Never add anything that writes/submits/sends/deletes.
ALLOWED_FUNCTIONS = frozenset({
    "core_webservice_get_site_info",
    "core_enrol_get_users_courses",
    "mod_assign_get_assignments",
    "core_calendar_get_action_events_by_timesort",
    "gradereport_user_get_grade_items",
    "core_course_get_contents",
    "mod_forum_get_forum_discussions",
    "mod_assign_get_submission_status",
    "mod_quiz_get_quizzes_by_courses",
    "mod_quiz_get_user_attempts",
    "mod_quiz_get_user_best_grade",
    "core_course_get_courses_by_field",  # course contacts (teaching staff names) only
})

mcp = MCPServer("bgu-moodle")

_lock = threading.Lock()
_last_call = 0.0
_site_info: dict | None = None
_token_cache: str | None = None


class MoodleError(Exception):
    """code: "auth" (token missing/invalid), "no_access", "network", "server" or "" (anything else)."""

    def __init__(self, message: str = "", code: str = ""):
        super().__init__(message)
        self.code = code


_AUTH_CODES = {"invalidtoken", "invalidlogin"}
_ACCESS_CODES = {"accessexception", "requireloginerror", "nopermissions", "errorcoursecontextnotvalid"}


def reset_auth() -> None:
    """Forget the cached token and site info, so a token renewed in the keyring is used on the next call
    (no restart of the app or the MCP server needed)."""
    global _token_cache, _site_info
    with _lock:
        _token_cache = None
        _site_info = None


def _token() -> str:
    global _token_cache
    if _token_cache is None:
        _token_cache = keyring.get_password("bgu-moodle", "token")
        if not _token_cache:
            raise MoodleError("No token in keyring (bgu-moodle/token). Run get_token.py or get_token_password.py.",
                              "auth")
    return _token_cache


def _scrub(text: str) -> str:
    t = _token_cache
    return text.replace(t, "***") if t else text


def _throttle() -> None:
    global _last_call
    with _lock:
        wait = MIN_INTERVAL - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def _flatten(params: dict) -> dict:
    out: dict = {}

    def rec(prefix: str, v):
        if isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                rec(f"{prefix}[{i}]", x)
        elif isinstance(v, dict):
            for k, x in v.items():
                rec(f"{prefix}[{k}]", x)
        else:
            out[prefix] = v

    for k, v in params.items():
        rec(k, v)
    return out


def _call(function: str, **params):
    if function not in ALLOWED_FUNCTIONS:
        raise MoodleError(f"Function not in allowlist: {function}")
    if function != "core_webservice_get_site_info" and function not in _granted():
        raise MoodleError(f"Function not granted to this account: {function}")
    data = {"wstoken": _token(), "wsfunction": function, "moodlewsrestformat": "json", **_flatten(params)}
    last_exc = "unknown"
    reauthed = False
    for attempt in range(MAX_RETRIES):
        _throttle()
        try:
            r = httpx.post(f"{MOODLE_URL}/webservice/rest/server.php", data=data, timeout=45)
            if r.status_code in (429, 502, 503, 504):
                last_exc = f"HTTP {r.status_code}"
            else:
                r.raise_for_status()
                res = r.json()
                if isinstance(res, dict) and ("exception" in res or "errorcode" in res):
                    ec = str(res.get("errorcode") or "")
                    if ec in _AUTH_CODES and not reauthed:
                        # the token may have been renewed in the keyring since it was cached: re-read once
                        reauthed = True
                        old = _token_cache
                        reset_auth()
                        if _token() != old:
                            data["wstoken"] = _token_cache
                            continue
                    code = "auth" if ec in _AUTH_CODES else "no_access" if ec in _ACCESS_CODES else ""
                    raise MoodleError(_scrub(f"{ec}: {res.get('message')}"), code)
                return res
        except httpx.TransportError as exc:
            last_exc = type(exc).__name__
        except httpx.HTTPStatusError as exc:
            raise MoodleError(f"HTTP {exc.response.status_code}", "server") from None
        time.sleep(2 ** attempt)
    raise MoodleError(f"Moodle unreachable after retries ({last_exc})",
                      "server" if last_exc.startswith("HTTP") else "network")


def _site() -> dict:
    global _site_info
    if _site_info is None:
        _site_info = _call("core_webservice_get_site_info")
    return _site_info


def _granted() -> set:
    return {f["name"] for f in _site().get("functions", [])}


# ---------- formatting helpers ----------

def _dt(ts) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), TZ).strftime("%Y-%m-%d %H:%M (%a)")


def _text(h: str | None, limit: int = 600) -> str:
    if not h:
        return ""
    t = re.sub(r"<(br|/p|/div|/li)\s*/?>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", "", t))
    t = re.sub(r"\n\s*\n+", "\n", t).strip()
    return t if len(t) <= limit else t[:limit] + "…"


def _check_id(value: int, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise MoodleError(f"{name} must be a positive integer")
    return value


# ---------- tools ----------

@mcp.tool()
def list_courses(only_current: bool = True) -> list[dict]:
    """List my enrolled courses (id, name, start/end, progress). only_current hides ended courses."""
    userid = _site()["userid"]
    now = time.time()
    out = []
    for c in _call("core_enrol_get_users_courses", userid=userid):
        end = c.get("enddate") or 0
        if only_current and end and end < now:
            continue
        out.append({
            "id": c["id"], "shortname": c.get("shortname"), "fullname": c.get("fullname"),
            "start": _dt(c.get("startdate")), "end": _dt(end), "progress": c.get("progress"),
            "hidden": c.get("hidden"),
        })
    return out


@mcp.tool()
def upcoming_deadlines(days: int = 14) -> list[dict]:
    """Calendar action events (assignment/quiz deadlines etc.) due within the next `days` days."""
    days = max(1, min(int(days), 120))
    now = int(time.time())
    res = _call("core_calendar_get_action_events_by_timesort",
                timesortfrom=now, timesortto=now + days * 86400, limitnum=50)
    out = []
    for e in res.get("events", []):
        out.append({
            "due": _dt(e.get("timesort")), "name": e.get("name"),
            "course": (e.get("course") or {}).get("fullname"),
            "type": e.get("modulename") or e.get("eventtype"),
            "action": (e.get("action") or {}).get("name"),
            "url": e.get("url"),
        })
    return sorted(out, key=lambda x: x["due"] or "")


@mcp.tool()
def assignments(courseid: int) -> list[dict]:
    """Assignments of a course: name, due/cut-off dates, description, attached file names."""
    _check_id(courseid, "courseid")
    res = _call("mod_assign_get_assignments", courseids=[courseid])
    out = []
    for c in res.get("courses", []):
        for a in c.get("assignments", []):
            out.append({
                "id": a.get("id"), "cmid": a.get("cmid"), "name": a.get("name"),
                "opens": _dt(a.get("allowsubmissionsfromdate")),
                "due": _dt(a.get("duedate")), "cutoff": _dt(a.get("cutoffdate")),
                "team_submission": bool(a.get("teamsubmission")),
                "description": _text(a.get("intro")),
                "files": [{"name": f.get("filename"), "url": f.get("fileurl")}
                          for f in a.get("introattachments", [])],
            })
    return sorted(out, key=lambda x: x["due"] or "9999")


@mcp.tool()
def grades(courseid: int) -> list[dict]:
    """My grade items in a course (only my own grades)."""
    _check_id(courseid, "courseid")
    res = _call("gradereport_user_get_grade_items", courseid=courseid, userid=_site()["userid"])
    out = []
    for ug in res.get("usergrades", []):
        if ug.get("userid") != _site()["userid"]:
            continue
        for g in ug.get("gradeitems", []):
            out.append({
                "item": g.get("itemname") or g.get("itemtype"),
                "grade": g.get("gradeformatted"), "range": _text(g.get("rangeformatted"), 60),
                "percentage": g.get("percentageformatted"), "weight": g.get("weightformatted"),
                "feedback": _text(g.get("feedback"), 400),
                "graded": _dt(g.get("gradedategraded")),
            })
    return out


@mcp.tool()
def course_contents(courseid: int) -> list[dict]:
    """Sections and modules of a course, with file names/urls (use download_file for files).
    Forum modules include `forumid` (= instance) for forum_discussions."""
    _check_id(courseid, "courseid")
    out = []
    for s in _call("core_course_get_contents", courseid=courseid):
        mods = []
        for m in s.get("modules", []):
            item = {"name": m.get("name"), "type": m.get("modname"), "url": m.get("url")}
            if m.get("modname") == "forum":
                item["forumid"] = m.get("instance")
            if m.get("description"):
                item["description"] = _text(m["description"], 300)
            if m.get("availabilityinfo"):
                item["availability"] = _text(m["availabilityinfo"], 200)
            if m.get("dates"):
                item["dates"] = [{"label": d.get("label"), "time": _dt(d.get("timestamp"))} for d in m["dates"]]
            files = [{"name": f.get("filename"), "size": f.get("filesize"),
                      "modified": _dt(f.get("timemodified")), "url": f.get("fileurl")}
                     for f in m.get("contents", []) if f.get("type") == "file"]
            if files:
                item["files"] = files
            mods.append(item)
        out.append({"section": s.get("name"), "summary": _text(s.get("summary"), 300), "modules": mods})
    return out


@mcp.tool()
def forum_discussions(forumid: int) -> list[dict]:
    """Discussions in a forum (e.g. announcements): subject, date, text. Author details are omitted."""
    _check_id(forumid, "forumid")
    res = _call("mod_forum_get_forum_discussions", forumid=forumid, perpage=25)
    out = []
    for d in res.get("discussions", []):
        out.append({
            "subject": d.get("name") or d.get("subject"),
            "created": _dt(d.get("created")), "modified": _dt(d.get("timemodified")),
            "pinned": d.get("pinned"), "replies": d.get("numreplies"),
            "message": _text(d.get("message"), 1500),
        })
    return out


_SUBMISSION_LABELS = {"new": "not_submitted", "draft": "draft_not_submitted", "submitted": "submitted",
                      "reopened": "reopened"}


def submission_fields(status: dict, team: bool) -> dict:
    """THE rule for "is it submitted", shared by this MCP server and the BGU Manager app.
    Team assignments read the team submission first (the personal one stays "new" when a teammate submits)."""
    la = status.get("lastattempt") or {}
    sb = ((la.get("teamsubmission") or la.get("submission")) if team
          else (la.get("submission") or la.get("teamsubmission"))) or {}
    raw = sb.get("status")
    files = [f.get("filename") for p in sb.get("plugins", []) if p.get("type") == "file"
             for fa in p.get("fileareas", []) for f in fa.get("files", [])]
    return {"status": _SUBMISSION_LABELS.get(raw, raw or "not_submitted"),
            "submitted_files": files,
            "modified": int(sb["timemodified"]) if sb.get("timemodified") else None,
            "can_edit": bool(la.get("canedit")), "can_submit": bool(la.get("cansubmit"))}


@mcp.tool()
def submission_status(courseid: int) -> dict:
    """My own submission state for every assignment and quiz of a course: submitted / draft / not
    submitted, grade, quiz attempts and best grade. Read-only; never returns other students' data."""
    _check_id(courseid, "courseid")
    me = _site()["userid"]
    out: dict = {"assignments": [], "quizzes": []}
    for c in _call("mod_assign_get_assignments", courseids=[courseid]).get("courses", []):
        for a in c.get("assignments", []):
            item = {"name": a.get("name"), "due": _dt(a.get("duedate")), "team": bool(a.get("teamsubmission"))}
            try:
                st = _call("mod_assign_get_submission_status", assignid=a["id"], userid=me)
                f = submission_fields(st, bool(a.get("teamsubmission")))
                item["status"] = f["status"]
                if f["modified"] and f["status"] in ("submitted", "draft_not_submitted"):
                    item["modified"] = _dt(f["modified"])
                if f["submitted_files"]:
                    item["files"] = f["submitted_files"]
                item["can_edit"] = f["can_edit"]
                grade = ((st.get("feedback") or {}).get("grade") or {}).get("grade")
                if grade not in (None, "", "-1.00000"):
                    item["grade"] = grade
            except MoodleError as exc:
                item["status"] = f"unknown ({exc})"
            out["assignments"].append(item)
    for q in _call("mod_quiz_get_quizzes_by_courses", courseids=[courseid]).get("quizzes", []):
        item = {"name": q.get("name"), "opens": _dt(q.get("timeopen")), "closes": _dt(q.get("timeclose")),
                "max_grade": q.get("grade")}
        try:
            atts = _call("mod_quiz_get_user_attempts", quizid=q["id"], userid=me, status="all").get("attempts", [])
            item["attempts"] = len(atts)
            item["finished_attempts"] = sum(1 for x in atts if x.get("state") == "finished")
            best = _call("mod_quiz_get_user_best_grade", quizid=q["id"], userid=me)
            item["best_grade"] = best.get("grade") if best.get("hasgrade") else None
        except MoodleError as exc:
            item["attempts"] = f"unknown ({exc})"
        out["quizzes"].append(item)
    return out


def _safe_name(s: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", s).strip(" .")
    if len(s) > 120:  # shorten the stem only, keep the extension
        stem, dot, ext = s.rpartition(".")
        if dot and stem and 0 < len(ext) <= 10 and " " not in ext:
            s = stem[:120 - len(ext) - 1].rstrip(" .") + "." + ext
        else:
            s = s[:120].rstrip(" .")
    return s or "unnamed"


@mcp.tool()
def download_file(url: str, course: str = "misc") -> dict:
    """Download a Moodle course file (a pluginfile url from course_contents/assignments) to C:\\Uni\\<course>."""
    u = urlparse(url)
    if u.scheme != "https" or u.hostname != urlparse(MOODLE_URL).hostname or u.port not in (None, 443):
        raise MoodleError("Only https URLs on the configured Moodle host are allowed.")
    path = u.path
    if "/pluginfile.php/" not in path:
        raise MoodleError("Only pluginfile.php URLs are allowed.")
    if "/webservice/pluginfile.php/" not in path:
        path = path.replace("/pluginfile.php/", "/webservice/pluginfile.php/", 1)
    if ".." in unquote(path):
        raise MoodleError("Invalid path.")
    name = _safe_name(unquote(path.rsplit("/", 1)[-1]))
    dest_dir = DOWNLOAD_ROOT / _safe_name(course)
    dest = dest_dir / name
    if DOWNLOAD_ROOT.resolve() not in dest.resolve().parents:
        raise MoodleError("Destination escapes download root.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    i = 1
    while dest.exists():
        dest = dest_dir / f"{Path(name).stem} ({i}){Path(name).suffix}"
        i += 1
    target = f"https://{u.hostname}{path}"
    for attempt in range(MAX_RETRIES):
        _throttle()
        try:
            with httpx.stream("GET", target, params={"token": _token()}, follow_redirects=False,
                              timeout=httpx.Timeout(120, connect=15)) as r:
                if r.status_code in (429, 502, 503, 504):
                    time.sleep(2 ** attempt)
                    continue
                if r.status_code != 200:
                    raise MoodleError(f"HTTP {r.status_code} (redirects are not followed)")
                if "json" in r.headers.get("content-type", ""):
                    raise MoodleError("Moodle returned an error instead of a file.")
                size = 0
                part = dest.with_name(dest.name + ".part")  # a broken download never looks like a real file
                try:
                    with open(part, "wb") as fh:
                        for chunk in r.iter_bytes(65536):
                            size += len(chunk)
                            if size > MAX_DOWNLOAD_BYTES:
                                raise MoodleError("File exceeds 200MB limit.")
                            fh.write(chunk)
                    part.replace(dest)
                finally:
                    part.unlink(missing_ok=True)
            return {"saved_to": str(dest), "bytes": size}
        except httpx.TransportError as exc:
            if attempt == MAX_RETRIES - 1:
                raise MoodleError(f"Download failed ({type(exc).__name__})") from None
            time.sleep(2 ** attempt)
    raise MoodleError("Download failed after retries.")


if __name__ == "__main__":
    mcp.run()
