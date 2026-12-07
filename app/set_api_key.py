"""Store an Anthropic API key for BGU Manager's study agent in Windows Credential Manager.

Opens a small masked input window (paste with Ctrl+V). The key is never printed or written to a file.
  set_api_key.py            -> ask and save
  set_api_key.py --delete   -> remove
"""
import sys

import keyring

SERVICE, USER = "bgu-moodle", "anthropic_api_key"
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
    sys.exit(0)

import tkinter as tk  # noqa: E402
from tkinter import simpledialog  # noqa: E402

root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
val = (simpledialog.askstring("BGU Manager – מפתח API",
                              "הדבק את מפתח ה-API של Anthropic (Ctrl+V) ולחץ OK:", show="*", parent=root) or "").strip()
root.destroy()
if not val:
    print("בוטל, לא נשמר.")
    sys.exit(1)
if not val.startswith("sk-ant-") or any(c in val for c in " \r\n\t") or len(val) > 300:
    print("זה לא נראה כמו מפתח API של Anthropic (מתחיל ב-sk-ant-). לא נשמר.")
    sys.exit(1)
keyring.set_password(SERVICE, USER, val)
print("נשמר ב-Windows Credential Manager (bgu-moodle / anthropic_api_key).")
