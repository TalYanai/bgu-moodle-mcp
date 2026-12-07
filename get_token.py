"""Obtain a Moodle mobile-app token for BGU and store it in Windows Credential Manager.

The token is never written to a file, a log or stdout. Only the keyring holds it.
"""
import base64
import getpass
import hashlib
import json
import os
import random
import sys
from urllib.parse import unquote

import httpx
import keyring

MOODLE_URL = os.environ.get("MOODLE_URL", "https://moodle.bgu.ac.il/moodle").rstrip("/")
SERVICE, USERNAME = "bgu-moodle", "token"


def extract_token(pasted: str, passport: str) -> str:
    pasted = pasted.strip()
    if "token=" not in pasted:
        raise ValueError("The pasted text does not contain 'token='.")
    b64 = unquote(pasted.split("token=", 1)[1]).strip().strip("/")
    b64 += "=" * (-len(b64) % 4)
    decoded = base64.b64decode(b64).decode("utf-8", errors="replace")
    parts = decoded.split(":::")
    if len(parts) < 2:
        raise ValueError("Unexpected token payload format.")
    signature, token = parts[0], parts[1]  # parts[2] (privatetoken) is deliberately dropped
    expected = hashlib.md5((MOODLE_URL + passport).encode()).hexdigest()
    if signature != expected:
        print("WARNING: passport signature did not match (the token may still work).")
    else:
        print("Passport signature verified.")
    return token


def verify(token: str) -> None:
    r = httpx.post(
        f"{MOODLE_URL}/webservice/rest/server.php",
        data={"wstoken": token, "wsfunction": "core_webservice_get_site_info", "moodlewsrestformat": "json"},
        timeout=30,
    )
    info = r.json()
    if "exception" in info or "errorcode" in info:
        raise RuntimeError(f"{info.get('errorcode')}: {info.get('message')}")
    print(f"fullname: {info.get('fullname')}")
    print(f"userid:   {info.get('userid')}")
    print(f"release:  {info.get('release')}")
    names = sorted(f["name"] for f in info.get("functions", []))
    print(f"functions ({len(names)}):")
    for n in names:
        print("  " + n)


def main() -> int:
    passport = str(random.randint(1000, 999999))
    url = (
        f"{MOODLE_URL}/admin/tool/mobile/launch.php"
        f"?service=moodle_mobile_app&passport={passport}&urlscheme=moodlemobile"
    )
    print("1. Open this URL in the browser where you are already logged in to Moodle:\n")
    print(url + "\n")
    print("2. After login the redirect will fail. The address bar will keep")
    print("   moodlemobile://token=...   - copy the ENTIRE address.\n")
    pasted = getpass.getpass("3. Paste it here (input is hidden), then Enter: ")
    try:
        token = extract_token(pasted, passport)
        keyring.set_password(SERVICE, USERNAME, token)
        print("Token saved to Windows Credential Manager (bgu-moodle / token).\n")
        verify(token)
    except Exception as exc:  # message never contains the token
        print(f"FAILED: {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
