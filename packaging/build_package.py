"""Build the BGU Manager install ZIP for another user: code only (no data, tokens, cache, backups).

Run: .venv\\Scripts\\python.exe packaging\\build_package.py   ->  dist\\BGUManager-setup-<date>.zip
"""
import re
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist"
# submit.py is deliberately NOT shipped: without it the app has no write path to Moodle at all (read-only edition).
APP_FILES = ["bgu_manager.py", "ui.html", "media.py", "notifier.py", "set_api_key.py", "set_moodle_cookie.py",
             "academic_calendar.json", "logo.ico", "logo.png", "logo.svg"]
ROOT_FILES = ["server.py", "get_token_password.py"]
PKG_FILES = ["install.cmd", "install.ps1", "requirements.txt", "README-התקנה.txt", "LLM-README.txt"]
# never ship anything that looks like a secret
SECRET = re.compile(r"(sk-ant-[A-Za-z0-9_-]{20,}|wstoken=[0-9a-f]{32}|MoodleSession=[A-Za-z0-9]{20,})")


def main() -> int:
    stage = OUT / "BGUManager"
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "app").mkdir(parents=True)
    for f in APP_FILES:
        p = ROOT / "app" / f
        if p.exists():
            shutil.copy2(p, stage / "app" / f)
        elif not f.startswith("logo"):
            print("missing:", p)
            return 1
    for f in ROOT_FILES:
        shutil.copy2(ROOT / f, stage / f)
    for f in PKG_FILES:
        if f == "LLM-README.txt" and not (ROOT / "packaging" / f).exists():
            continue  # optional: kept out of the public repository
        shutil.copy2(ROOT / "packaging" / f, stage / f)
    # install.ps1 must be UTF-8 with BOM for Windows PowerShell 5.1
    ps1 = stage / "install.ps1"
    ps1.write_text(ps1.read_text(encoding="utf-8"), encoding="utf-8-sig")
    bad = []
    for p in stage.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".py", ".html", ".json", ".txt", ".ps1", ".cmd", ".md"}:
            if SECRET.search(p.read_text(encoding="utf-8", errors="ignore")):
                bad.append(p)
    if bad:
        print("REFUSING: possible secret in", bad)
        return 2
    zpath = OUT / f"BGUManager-setup-{datetime.now():%Y%m%d}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                z.write(p, Path("BGUManager") / p.relative_to(stage))
    print(zpath, f"{zpath.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
