"""Read-only loader for the BGU "קורס מדיה" (Kaltura) recordings list.

Exception approved by Tal on 2.12.2026 to the REST-only rule, limited to:
  * GET only, https://moodle.bgu.ac.il only, paths in ALLOWED_PATHS only, redirects NOT followed
    (a redirect = session expired -> clear error, never follows to SSO/other hosts).
  * 1.5 s between requests. No video downloads, no forms, no POST.
  * Session cookie from keyring (bgu-moodle / moodle_session), set by set_moodle_cookie.py. Never logged.
  * No participants page: owner roles come from course contacts (REST) + Tal's choice in the app.
"""
import html as htmlmod
import re
import threading
import time
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
import keyring

HOST = "moodle.bgu.ac.il"
BASE = f"https://{HOST}/moodle"
ALLOWED_PATHS = ("/moodle/blocks/video/videoslist.php",)
MIN_INTERVAL = 1.5
COOKIE_MAX_AGE = 14 * 86400  # the session cookie is stronger than the token: never keep it around for long
_lock = threading.Lock()
_last = 0.0


class MediaError(Exception):
    pass


def _cookie() -> str:
    v = keyring.get_password("bgu-moodle", "moodle_session")
    saved = keyring.get_password("bgu-moodle", "moodle_session_saved")
    if v and (not saved or not saved.isdigit() or time.time() - int(saved) > COOKIE_MAX_AGE):
        for k in ("moodle_session", "moodle_session_saved"):
            try:
                keyring.delete_password("bgu-moodle", k)
            except Exception:  # noqa: BLE001
                pass
        raise MediaError("עוגיית ההתחברות נמחקה כי נשמרה לפני יותר מ-14 יום (או בלי תאריך). "
                         "התחבר/י ל-Moodle בדפדפן והדבק/י עוגייה חדשה (״הדבקת עוגייה״ בלשונית ההקלטות).")
    if not v:
        raise MediaError("אין עוגיית התחברות. לחץ/י ״הדבקת עוגייה״ בלשונית ההקלטות.")
    return v


def _scrub(t: str) -> str:
    try:
        c = keyring.get_password("bgu-moodle", "moodle_session")
    except Exception:  # noqa: BLE001
        c = None
    return t.replace(c, "***") if c else t


def _get(url: str) -> str:
    global _last
    u = urlparse(url)
    if u.scheme != "https" or u.hostname != HOST or u.path not in ALLOWED_PATHS:
        raise MediaError("כתובת לא מורשית")
    with _lock:
        wait = MIN_INTERVAL - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
    try:
        r = httpx.get(url, cookies={"MoodleSession": _cookie()}, follow_redirects=False, timeout=45,
                      headers={"User-Agent": "BGU-Manager (personal, read-only)"})
    except httpx.HTTPError as exc:
        raise MediaError(_scrub(f"תקלת רשת: {type(exc).__name__}")) from None
    if r.status_code in (301, 302, 303, 307, 308) or "login/index.php" in r.text[:5000] and "loginform" in r.text:
        raise MediaError("פג תוקף העוגייה של Moodle. התחבר/י בדפדפן והדבק/י עוגייה חדשה (״הדבקת עוגייה״ בלשונית ההקלטות).")
    if r.status_code != 200:
        raise MediaError(f"Moodle החזיר HTTP {r.status_code}")
    return r.text


def fetch_page(courseid: int, page: int = 0) -> str:
    q = f"courseid={int(courseid)}" + (f"&page={int(page)}" if page else "")
    return _get(f"{BASE}/blocks/video/videoslist.php?{q}")


# ---------- parsing ----------

def _clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", htmlmod.unescape(s)).strip()


def norm_name(s: str) -> str:
    s = _clean(s)
    s = re.sub(r"[֑-ׇ]", "", s)          # niqqud
    s = re.sub(r"[\"'׳״`]", "", s)                    # quotes / geresh
    return re.sub(r"\s+", " ", s).strip()


def _title_type(title: str) -> str:
    if re.search(r"שעור|שיעור|הרצאה", title):
        return "lecture"
    if re.search(r"תרגיל|תרגול", title):
        return "tutorial"
    return "other"


def _group_hint(group: str, title: str) -> str:
    g = (group or "").strip()
    if re.fullmatch(r"\d{1,3}", g):
        return g
    m = re.search(r"\)\s*(\d{2})\s*$", title)
    return m.group(1) if m else ""


def _created(s: str):
    m = re.match(r"(\d{2})-(\d{2})-(\d{4})(?:\s+(\d{2}):(\d{2})(?::(\d{2}))?)?", s or "")
    if not m:
        return None
    d, mo, y = m[1], m[2], m[3]
    return f"{y}-{mo}-{d}" + (f"T{m[4]}:{m[5]}:{m[6] or '00'}" if m[4] else "")


def parse_page(h: str, courseid: int) -> dict:
    total = None
    m = re.search(r"(\d+)\s*סרטונים", h)
    if m:
        total = int(m.group(1))
    owners = []
    sm = re.search(r'<select[^>]*name="owners\[\]"[^>]*>(.*?)</select>', h, re.S)
    if sm:
        owners = [norm_name(n) for _v, n in re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)<', sm.group(1)) if n.strip()]
    rows = []
    for body in re.findall(r'<tr[^>]*id="videoslist_table_r\d+"[^>]*>(.*?)</tr>', h, re.S):
        # "cell c0", "cell c5 lastcol", "c3 cell"...: any class list that contains cell + cN
        cells = re.findall(r'<td[^>]*class="(?=[^"]*\bcell\b)[^"]*\bc(\d+)\b[^"]*"[^>]*>(.*?)</td>', body, re.S)
        c = {int(i): v for i, v in cells}
        href = re.search(r'href="([^"]*viewvideo\.php[^"]*)"', c.get(0, ""))
        if not href:
            continue
        link = htmlmod.unescape(href.group(1))
        lu = urlparse(urljoin(BASE + "/", link))
        if lu.hostname != HOST:
            continue
        vid = (parse_qs(lu.query).get("id") or [""])[0]
        title = _clean(c.get(1, ""))
        rows.append({
            "course_id": int(courseid), "video_id": vid, "title": title,
            "group": _clean(c.get(2, "")), "duration": _clean(c.get(3, "")),
            "owner": norm_name(c.get(4, "")), "created_at": _created(_clean(c.get(5, ""))),
            "entry_link": f"https://{HOST}/moodle/blocks/video/viewvideo.php?id={vid}&courseid={int(courseid)}&type=2",
            "title_type": _title_type(title), "course_group_hint": _group_hint(_clean(c.get(2, "")), title),
        })
    return {"total": total, "owners": owners, "rows": rows}


def _page_url(courseid: int, page: int) -> str:
    # the SAME query on every page (stable order: sortcourse, newest first)
    return f"{BASE}/blocks/video/videoslist.php?courseid={int(courseid)}&sortcourse" + (f"&page={page}" if page else "")


def fetch_course(courseid: int, progress=None) -> dict:
    """All pages of one course. Raises MediaError when the page no longer looks like the list we know
    (so the caller keeps the previous data instead of replacing it with nothing)."""
    first = parse_page(_get(_page_url(courseid, 0)), courseid)
    total = first["total"]
    if total is None and not first["rows"]:
        raise MediaError("מבנה דף ההקלטות השתנה (לא נמצאו מספר הסרטונים ולא שורות). הנתונים הקודמים נשמרו.")
    if total and not first["rows"]:
        raise MediaError(f"הדף מדווח על {total} סרטונים אבל לא זוהתה אף שורה (מבנה הטבלה השתנה). הנתונים הקודמים נשמרו.")
    rows, seen = [], set()

    def add(rs) -> int:
        n = 0
        for r in rs:
            if r["video_id"] and r["video_id"] not in seen:
                seen.add(r["video_id"]); rows.append(r); n += 1
        return n
    add(first["rows"])
    page = 1
    while (total is None or len(rows) < total) and page < 60:
        if progress:
            progress(f"הקלטות קורס {courseid}: {len(rows)}/{total if total is not None else '?'}")
        p = parse_page(_get(_page_url(courseid, page)), courseid)
        if not add(p["rows"]):  # empty page or only repeats: stop
            break
        page += 1
    return {"total": total if total is not None else len(rows), "owners": first["owners"], "rows": rows,
            "complete": total is not None and len(rows) >= total}


# ---------- classification ----------

def classify(row: dict, lecturers: set, roles: dict) -> dict:
    """roles: {normalized owner name: 'מרצה'|'מתרגל'} set by Tal; lecturers: course contacts (REST)."""
    o = row["owner"]
    role = roles.get(o)
    src = "user" if role else None
    if not role and o in lecturers:
        role, src = "מרצה", "moodle_contact"
    r = {"מרצה": "lecturer", "מתרגל": "ta"}.get(role or "", "unclassified")
    conflict = (r == "lecturer" and row["title_type"] == "tutorial") or (r == "ta" and row["title_type"] == "lecture") \
        or row["title_type"] == "other"
    return {**row, "role": r, "role_source": src or "none", "conflict": bool(conflict)}


def suggest_roles(rows: list, lecturers: set, roles: dict) -> dict:
    """For unclassified owners: suggest a role from their titles (shown as a suggestion only)."""
    out = {}
    by = {}
    for r in rows:
        if r["owner"] in roles or r["owner"] in lecturers or not r["owner"]:
            continue
        by.setdefault(r["owner"], []).append(r["title_type"])
    for o, ts in by.items():
        lec, tut = ts.count("lecture"), ts.count("tutorial")
        out[o] = {"suggest": "מתרגל" if tut > lec else "מרצה" if lec > tut else "", "lecture": lec, "tutorial": tut, "n": len(ts)}
    return out
