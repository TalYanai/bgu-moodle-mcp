"""Store the Moodle browser session cookie (MoodleSession) in Windows Credential Manager.

Run in YOUR terminal:  C:\\dev\\bgu-moodle-mcp\\.venv\\Scripts\\python.exe C:\\dev\\bgu-moodle-mcp\\app\\set_moodle_cookie.py
The value is typed hidden (getpass), never printed, never written to a file.
The app deletes it automatically 14 days after it was saved. Delete now: set_moodle_cookie.py --delete
Used only by app/media.py for read-only GET requests to the "קורס מדיה" pages (videoslist.php).
"""
import getpass
import sys
import time

import keyring

SERVICE, USER, SAVED = "bgu-moodle", "moodle_session", "moodle_session_saved"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

if "--delete" in sys.argv:
    try:
        keyring.delete_password(SERVICE, USER)
        print("נמחק.")
    except keyring.errors.PasswordDeleteError:
        print("לא היה שמור.")
    try:
        keyring.delete_password(SERVICE, SAVED)
    except keyring.errors.PasswordDeleteError:
        pass
    sys.exit(0)

if "--console" in sys.argv:
    print("הדבק את הערך של העוגייה MoodleSession (לא יוצג על המסך) ולחץ Enter:")
    val = getpass.getpass("MoodleSession: ").strip()
else:  # small masked input window (paste with Ctrl+V)
    import tkinter as tk
    from tkinter import simpledialog
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    val = (simpledialog.askstring("BGU Manager", "הדבק את הערך של העוגייה MoodleSession (Ctrl+V) ולחץ OK:",
                                  show="*", parent=root) or "").strip()
    root.destroy()
if val.lower().startswith("moodlesession="):
    val = val.split("=", 1)[1].strip()
if not val or any(c in val for c in " ;\r\n") or len(val) > 200:
    print("ערך לא תקין, לא נשמר.")
    sys.exit(1)
keyring.set_password(SERVICE, USER, val)
keyring.set_password(SERVICE, SAVED, str(int(time.time())))
print("נשמר ב-Windows Credential Manager (bgu-moodle / moodle_session). "
      "הוא יימחק אוטומטית אחרי 14 יום. למחיקה מיידית: set_moodle_cookie.py --delete")
