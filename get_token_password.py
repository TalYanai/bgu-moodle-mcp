"""Fallback: obtain a Moodle mobile token via login/token.php with username + password.

Credentials are typed by you (password hidden via getpass), sent only to MOODLE_URL,
never stored. The token goes to Windows Credential Manager only (service=bgu-moodle, username=token).
"""
import getpass
import os
import sys

import httpx
import keyring

MOODLE_URL = os.environ.get("MOODLE_URL", "https://moodle.bgu.ac.il/moodle").rstrip("/")
SERVICE, USERNAME = "bgu-moodle", "token"


def verify(token: str) -> None:
    info = httpx.post(
        f"{MOODLE_URL}/webservice/rest/server.php",
        data={"wstoken": token, "wsfunction": "core_webservice_get_site_info", "moodlewsrestformat": "json"},
        timeout=30,
    ).json()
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
    user = input("Moodle username: ").strip()
    password = getpass.getpass("Moodle password (hidden): ")
    try:
        r = httpx.post(
            f"{MOODLE_URL}/login/token.php",
            data={"username": user, "password": password, "service": "moodle_mobile_app"},
            timeout=30,
        ).json()
        password = ""
        if "token" not in r:
            print(f"FAILED: {r.get('errorcode')}: {r.get('error')}")
            return 1
        keyring.set_password(SERVICE, USERNAME, r["token"])
        print("Token saved to Windows Credential Manager (bgu-moodle / token).\n")
        verify(r["token"])
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
