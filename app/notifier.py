"""Deadline reminders as Windows notifications (for installs without Claude's scheduled tasks).

Run every 30 minutes by Windows Task Scheduler (registered by install.ps1). Read-only:
one Moodle call (core_calendar_get_action_events_by_timesort = items that still need action,
i.e. not submitted / not done), then a notification 48 hours and 6 hours before each closing.
Each (item, window) is notified once; state in <data dir>/notified.json.

  pythonw notifier.py          normal run
  python  notifier.py --test   show one sample notification now
"""
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
sys.path[:0] = [str(APP_DIR.parent), str(APP_DIR)]

WINDOWS = ((48 * 3600, "48 שעות"), (6 * 3600, "6 שעות"))
LOOKAHEAD = 49 * 3600


def _data_dir() -> Path:
    import bgu_manager as bm  # same data folder as the app
    return bm.DATA_DIR


def toast(title: str, body: str) -> None:
    """Windows 10/11 toast through PowerShell's WinRT API (no extra packages)."""
    def x(t: str) -> str:
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;")
    xml = f"<toast><visual><binding template='ToastGeneric'><text>{x(title)}</text><text>{x(body)}</text></binding></visual></toast>"
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
        "$d = New-Object Windows.Data.Xml.Dom.XmlDocument; $d.LoadXml($env:BGU_TOAST_XML);"
        "$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe';"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show("
        "[Windows.UI.Notifications.ToastNotification]::new($d))"
    )
    env = {**__import__("os").environ, "BGU_TOAST_XML": xml}  # XML via env: no quoting problems with Hebrew
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
                   env=env, capture_output=True, timeout=30, creationflags=0x08000000)  # CREATE_NO_WINDOW


def due_items(now: float) -> list:
    import server as s
    res = s._call("core_calendar_get_action_events_by_timesort",
                  timesortfrom=int(now), timesortto=int(now + LOOKAHEAD), limitnum=50)
    out = []
    for e in res.get("events", []):
        act = e.get("action") or {}
        if not act or act.get("actionable") is False:
            continue
        out.append({"id": str(e.get("id")), "name": e.get("name") or "",
                    "course": (e.get("course") or {}).get("fullname") or "", "due": int(e.get("timesort") or 0)})
    return out


def plan(items: list, sent: dict, now: float) -> list:
    """Which notifications to show now: inside a window, not sent before, closing still ahead."""
    todo = []
    for it in items:
        left = it["due"] - now
        if left <= 0:
            continue
        for secs, label in sorted(WINDOWS):  # most urgent window first
            key = f"{it['id']}:{it['due']}:{secs}"
            if left <= secs:  # the most urgent window it is in decides; a larger one is never shown after it
                if key not in sent:
                    todo.append((key, it, label))
                break
    return todo


def main() -> int:
    if "--test" in sys.argv:
        toast("BGU Manager – בדיקה", "כך ייראו התזכורות: נשארו 48 שעות להגשת \"תרגיל לדוגמה\".")
        return 0
    ddir = _data_dir()
    state_f = ddir / "notified.json"
    try:
        sent = json.loads(state_f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        sent = {}
    now = time.time()
    try:
        items = due_items(now)
    except Exception as exc:  # noqa: BLE001
        code = getattr(exc, "code", "")
        day = datetime.now().strftime("%Y%m%d")
        if code == "auth" and sent.get("_auth_warned") != day:
            toast("BGU Manager", "ההתחברות ל-Moodle פגה. פתח/י את האפליקציה והתחבר/י מחדש כדי לקבל תזכורות.")
            sent["_auth_warned"] = day
        else:
            _log(ddir, f"{type(exc).__name__}: {exc}")
            return 1
        items = []
    for key, it, label in plan(items, sent, now):
        when = datetime.fromtimestamp(it["due"]).strftime("%d.%m %H:%M")
        toast(f"נשארו {label}: {it['name']}", f"{it['course']} · נסגר ב-{when}")
        sent[key] = int(now)
        for secs, _ in WINDOWS:  # never show the 48h one after the 6h one
            sent.setdefault(f"{it['id']}:{it['due']}:{secs}", int(now))
    sent = {k: v for k, v in sent.items() if k.startswith("_") or now - v < 30 * 86400}
    ddir.mkdir(parents=True, exist_ok=True)
    state_f.write_text(json.dumps(sent), encoding="utf-8")
    return 0


def _log(ddir: Path, msg: str) -> None:
    try:
        with open(ddir / "notifier.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M} {msg}\n")
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
