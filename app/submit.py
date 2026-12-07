"""Assignment submission for BGU Manager (the ONLY module that writes to Moodle).

Kept separate from server.py on purpose: the MCP server (used by Claude and the
scheduled tasks) stays read-only. This module is only called from the desktop UI
after an explicit human click + confirmation dialog.

Safety:
  * Closed allowlist of exactly two write wsfunctions.
  * upload.php: https + configured Moodle host only, filearea=draft only.
  * Modes: "off" (default, refuses), "dryrun" (returns the planned requests, sends nothing),
    "live" (sends). Mode is chosen by the user in the app settings.
  * Token is never returned or logged; errors are scrubbed.
  * Live mode always shows a native Windows confirmation (MessageBoxW, default button "No") from
    inside submit() itself, whoever the caller is. A script that imports this module cannot send
    without a human clicking "Yes". (It is a guard against accidents and casual misuse, not against
    a process that deliberately patches this code.)
  * bgu_manager.Api only passes files returned by its own native file dialog.
"""
import mimetypes
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server as s  # noqa: E402  (read helpers, token, throttle)

WRITE_FUNCTIONS = frozenset({"mod_assign_save_submission", "mod_assign_submit_for_grading"})


class SubmitError(Exception):
    pass


class SubmitCancelled(SubmitError):
    pass


def _native_confirm(title: str, message: str) -> bool:
    """Blocking Windows Yes/No box (RTL, topmost, "No" is the default). Anything but an explicit Yes -> False."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        flags = (0x4        # MB_YESNO
                 | 0x30     # MB_ICONWARNING
                 | 0x100    # MB_DEFBUTTON2 -> Enter = No
                 | 0x10000  # MB_SETFOREGROUND
                 | 0x40000  # MB_TOPMOST
                 | 0x80000  # MB_RIGHT
                 | 0x100000)  # MB_RTLREADING
        return ctypes.windll.user32.MessageBoxW(None, message, title, flags) == 6  # IDYES
    except Exception:  # noqa: BLE001
        return False


def _size(p: Path) -> str:
    n = p.stat().st_size
    return f"{n / 1048576:.1f}MB" if n >= 1048576 else f"{max(1, n // 1024)}KB"


def _check_host() -> str:
    u = urlparse(s.MOODLE_URL)
    if u.scheme != "https" or u.hostname not in s.ALLOWED_HOSTS:
        raise SubmitError("כתובת Moodle אינה מאושרת (https למארח BGU בלבד)")
    return f"{s.MOODLE_URL}/webservice/upload.php"


def _write_call(function: str, **params):
    if function not in WRITE_FUNCTIONS:
        raise SubmitError(f"פעולת כתיבה לא מורשית: {function}")
    if function not in s._granted():
        raise SubmitError(f"Moodle לא מאפשר לחשבון הזה את הפעולה {function}")
    data = {"wstoken": s._token(), "wsfunction": function, "moodlewsrestformat": "json", **s._flatten(params)}
    s._throttle()
    try:
        r = httpx.post(f"{s.MOODLE_URL}/webservice/rest/server.php", data=data, timeout=60)
        r.raise_for_status()
        res = r.json()
    except httpx.HTTPError as exc:
        raise SubmitError(s._scrub(f"תקשורת עם Moodle נכשלה ({type(exc).__name__})")) from None
    if isinstance(res, dict) and ("exception" in res or "errorcode" in res):
        raise SubmitError(s._scrub(f"Moodle דחה את הפעולה: {res.get('errorcode')}: {res.get('message')}"))
    return res


def _upload(paths: list[Path]) -> int:
    url = _check_host()
    if not s._site().get("uploadfiles"):
        raise SubmitError("Moodle לא מאפשר לחשבון הזה להעלות קבצים דרך שירותי הרשת")
    itemid = 0
    for p in paths:
        s._throttle()
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        with p.open("rb") as fh:
            try:
                r = httpx.post(url, data={"token": s._token(), "filearea": "draft", "itemid": str(itemid)},
                               files={"file_1": (p.name, fh, mime)}, timeout=300, follow_redirects=False)
                r.raise_for_status()
                res = r.json()
            except httpx.HTTPError as exc:
                raise SubmitError(s._scrub(f"העלאת הקובץ נכשלה ({type(exc).__name__})")) from None
        if isinstance(res, dict) and ("error" in res or "exception" in res or "errorcode" in res):
            raise SubmitError(s._scrub(f"העלאה נדחתה: {res.get('errorcode') or ''} {res.get('error') or res.get('message')}"))
        if not isinstance(res, list) or not res or "itemid" not in res[0]:
            raise SubmitError("העלאה: תשובה לא צפויה מ-Moodle")
        itemid = int(res[0]["itemid"])
    return itemid


# Moodle file-type groups (core_filetypes) -> extensions. Unknown groups are not enforced (warning only).
_GROUPS = {
    "document": ".doc .docx .epub .gdoc .odt .ott .oth .pdf .rtf .txt",
    "image": ".gif .jpe .jpeg .jpg .png .svg .svgz .bmp .tif .tiff .webp .heic",
    "web_image": ".gif .jpe .jpeg .jpg .png .svg .svgz .webp",
    "archive": ".zip .rar .7z .tar .gz .tgz .bz2",
    "spreadsheet": ".csv .gsheet .ods .ots .xls .xlsx .xlsm",
    "presentation": ".gslides .odp .otp .pps .ppt .pptx .pptm",
    "text": ".txt .md .csv .rtf",
    "html_text": ".htm .html .xhtml .txt",
    "audio": ".aac .flac .m4a .mp3 .ogg .wav .wma",
    "video": ".avi .m4v .mkv .mov .mp4 .mpeg .mpg .ogv .webm .wmv",
}


def allowed_extensions(types: str):
    """Returns (set of extensions or None for "anything", list of unknown group names)."""
    tokens = [t.strip().lower() for t in re.split(r"[,;\s]+", types or "") if t.strip()]
    if not tokens or "*" in tokens:
        return None, []
    exts, unknown = set(), []
    for t in tokens:
        if t.startswith("."):
            exts.add(t)
        elif t in _GROUPS:
            exts |= set(_GROUPS[t].split())
        elif "/" in t:  # a mimetype such as application/pdf
            ext = mimetypes.guess_extension(t)
            if ext:
                exts.add(ext)
            else:
                unknown.append(t)
        else:
            unknown.append(t)
    if unknown:
        return None, unknown  # cannot validate reliably -> do not block, warn
    return exts, []


def validate_files(assign: dict, paths: list[str]) -> tuple[list[Path], list[str]]:
    """Client-side checks against the assignment's own Moodle configuration. Returns (paths, warnings)."""
    if not paths:
        raise SubmitError("לא נבחרו קבצים")
    fp = [Path(x) for x in paths]
    for p in fp:
        if not p.is_file():
            raise SubmitError(f"הקובץ לא נמצא: {p.name}")
    lim = assign.get("file_limits") or {}
    if not lim.get("enabled"):
        raise SubmitError("המטלה לא מקבלת קבצים. יש להגיש אותה ב-Moodle.")
    if lim.get("maxfiles") and len(fp) > lim["maxfiles"]:
        raise SubmitError(f"יותר מדי קבצים: מותר עד {lim['maxfiles']}")
    if lim.get("maxbytes"):
        for p in fp:
            if p.stat().st_size > lim["maxbytes"]:
                raise SubmitError(f"{p.name} גדול מהמותר ({lim['maxbytes'] // 1024 // 1024}MB)")
    warnings = []
    exts, unknown = allowed_extensions(lim.get("types") or "")
    if unknown:
        warnings.append("סוגי קבצים שלא ניתן לבדוק מראש: " + ", ".join(unknown) + ". Moodle יבדוק בעצמו.")
    if exts:
        for p in fp:
            if p.suffix.lower() not in exts:
                raise SubmitError(f"{p.name}: סוגי הקבצים המותרים הם {', '.join(sorted(exts))}")
    return fp, warnings


def submit(assign: dict, paths: list[str], accept_statement: bool, mode: str, details: str = "") -> dict:
    """assign: the assignment dict built by bgu_manager (id, drafts, requires_statement, file_limits...).
    details: extra lines for the live confirmation box (course, due date, late, team...)."""
    if mode not in ("dryrun", "live"):
        raise SubmitError("ההגשה מתוך האפליקציה כבויה. אפשר להפעיל אותה בהגדרות.")
    aid = int(assign["id"])
    fp, warnings = validate_files(assign, paths)
    if assign.get("requires_statement") and not accept_statement:
        raise SubmitError("יש לאשר את הצהרת ההגשה")
    plan = [
        f"upload.php: {len(fp)} file(s) to your draft area -> " + ", ".join(p.name for p in fp),
        f"mod_assign_save_submission(assignmentid={aid}, plugindata[files_filemanager]=<draft itemid>)",
    ]
    if assign.get("drafts"):
        plan.append(f"mod_assign_submit_for_grading(assignmentid={aid}, acceptsubmissionstatement="
                    f"{1 if accept_statement else 0})")
    else:
        plan.append("(assignment has no drafts: saving the submission already submits it)")
    if mode == "dryrun":
        return {"ok": True, "dryrun": True, "plan": plan, "warnings": warnings}

    msg = (f"להגיש עכשיו ל-Moodle?\n\nמטלה: {assign.get('name')} (מזהה {aid})\n"
           + (details.strip() + "\n" if details.strip() else "")
           + f"\nקבצים ({len(fp)}):\n" + "\n".join(f"  • {p.name} ({_size(p)})" for p in fp)
           + ("\n\nאזהרות:\n" + "\n".join(warnings) if warnings else "")
           + "\n\nברירת המחדל היא \"לא\". שום דבר לא נשלח בלי \"כן\".")
    if not _native_confirm("אישור הגשה ל-Moodle", msg):
        raise SubmitCancelled("ההגשה בוטלה בחלון האישור. שום דבר לא נשלח.")

    itemid = _upload(fp)
    warn = _write_call("mod_assign_save_submission", assignmentid=aid, plugindata={"files_filemanager": itemid})
    if warn:
        raise SubmitError("שמירת ההגשה: " + "; ".join(s._scrub(str(w.get("item", "")) + " " + str(w.get("message", ""))) for w in warn))
    if assign.get("drafts"):
        warn = _write_call("mod_assign_submit_for_grading", assignmentid=aid,
                           acceptsubmissionstatement=1 if accept_statement else 0)
        if warn:
            raise SubmitError("שליחה לבדיקה: " + "; ".join(s._scrub(str(w.get("message", ""))) for w in warn))
    return {"ok": True, "dryrun": False, "plan": plan, "warnings": warnings}
