# Development notes

Detailed notes for working on the code. The overview is in the [README](../README.md).


Read-only MCP server for BGU Moodle (https://moodle.bgu.ac.il/moodle) using the Moodle Web Services REST API
with a personal `moodle_mobile_app` token. No browser automation, no cookies/sessions.

## Files
- `server.py` - the MCP server (stdio, MCPServer from `mcp` 2.x).
- `get_token.py` - token via Moodle launch page (BGU currently returns "plugin not configured", so it does not work).
- `get_token_password.py` - token via `login/token.php` with username + password (password typed with `getpass`, never stored).

The token lives only in Windows Credential Manager (service `bgu-moodle`, username `token`).

## Re-issue the token
```
.venv\Scripts\python.exe get_token_password.py
```

## Revoke the token
Moodle > Preferences > Security keys > "Moodle mobile web service" > Reset.
Optionally also delete the entry `bgu-moodle` in Windows Credential Manager. Changing your BGU password does not by itself invalidate it.

## Connect to Claude Code
```
claude mcp add bgu-moodle -s user -- C:\dev\bgu-moodle-mcp\.venv\Scripts\python.exe C:\dev\bgu-moodle-mcp\server.py
```

## Tools
`list_courses`, `upcoming_deadlines(days=14)`, `assignments(courseid)`, `grades(courseid)`,
`course_contents(courseid)`, `forum_discussions(forumid)`, `submission_status(courseid)`, `download_file(url, course)`.

## Closed allowlist (the only Moodle functions the server can call)
- core_webservice_get_site_info
- core_enrol_get_users_courses
- mod_assign_get_assignments
- core_calendar_get_action_events_by_timesort
- gradereport_user_get_grade_items
- core_course_get_contents
- mod_forum_get_forum_discussions
- mod_assign_get_submission_status
- mod_quiz_get_quizzes_by_courses
- core_course_get_courses_by_field
- mod_quiz_get_user_attempts
- mod_quiz_get_user_best_grade

Anything else is refused in code, and a function is also refused if the site does not grant it to the account.
No function that writes, submits, deletes, posts or sends is allowed. Participant lists and forum author details are never returned.

## Downloads
https only, host must be moodle.bgu.ac.il, `pluginfile.php` paths only, no redirects, max 200MB, saved to `C:\Uni\<course>\`.
Existing files are never overwritten.

## Notes
- Requests are throttled (0.5s apart) with retry/backoff. Dates are shown in Asia/Jerusalem.
- `MOODLE_URL` env var overrides the site (only moodle.bgu.ac.il / moodle2.bgu.ac.il accepted).

## BGU Manager (desktop app) — `app/`

Personal pywebview app (Hebrew, RTL). Launch: desktop shortcut "BGU Manager" or `.venv\Scripts\pythonw.exe app\bgu_manager.py`.

Navigation: a right-hand sidebar (icons only below 1100px), grouped לימודים (home, recordings, course materials,
learning log, study agent) / זמנים (assignments, weekly timetable, exams, Gantt) / מעקב (make-ups, reserve duty),
Settings at the bottom. Badges: late/urgent assignments, open make-ups, unseen changes. Alt+1..9 jump to tabs, Alt+0 = Settings.

Highlights:
- Home: "what changed since you checked" (new/moved assignments, files, recordings, lecturer announcements, new grades),
  late-but-open items apart from urgent ones, lecturer announcements.
- Reserve duty (מילואים): pick a period, see what you missed, create spread-out make-ups in one click (undo), and get
  extension-request drafts (never sent by the app). Saved periods appear in the Gantt.
- Recordings: "next to watch" per course; watching a recording closes the make-up linked to it. "פספסתי" on a timetable
  class creates a make-up linked to that day's recording.
- App start does a quick refresh (recently checked "submitted" statuses are reused); the Refresh button checks everything.
- Reminders reach the phone through Google Calendar, created by the two scheduled Claude tasks (their prompts are kept
  private): 7 days, 48 hours and 6 hours before closing, plus a Thursday
  reminder when something closes on Fri/Sat/holiday.

New semester: choose the courses in Settings (the app, both scheduled tasks and the bgu-study agent read
`settings.courses`), and add the semester to `app/academic_calendar.json` (`semesters` list) from the official BGU calendar.

### Safety
- No network port: UI <-> Python via pywebview js_api. The token stays in keyring/Python, never in the UI.
- Reads use `server.py` (read-only allowlist).
- The ONLY write path is `app/submit.py`: mod_assign_save_submission, mod_assign_submit_for_grading and upload.php
  (draft area). Modes in Settings: off (default) / dryrun / live.
  - Live always shows a native Windows Yes/No box from inside `submit()` itself (default "No"), with course, due date,
    late/team warnings, files and sizes, files that will be replaced and same-name boxes. This guards against accidents;
    it does not stop a process that deliberately bypasses the module (the bgu-study agent keeps shell access by choice).
  - Before a live submission the status is re-read from Moodle; closed boxes and boxes Moodle won't let you edit are refused.
  - Submitting and refreshing never run at the same time; a refresh never flips a just-submitted row back.
  - Live mode is turned off whenever the app starts or closes. A red header badge shows while it is on.
- "Open" never runs code files from Moodle (.py/.sql/.ipynb open in Notepad; .zip opens the folder).

### Data
- The data folder is deliberately NOT under AppData: Windows gives the Claude desktop app (and anything it starts) a
  private copy of AppData, so the app, the study agent and the scheduled tasks would each see a different file.
  On first start the app copies the fullest old copy (AppData or the Claude package's copy) into the new folder.
- Local data: `%USERPROFILE%\.bgumanager\data.json` (exams, make-ups, manual marks, hidden boxes, timetable, log, settings).
  Rolling backups in `%USERPROFILE%\.bgumanager\backups\` (7 newest, at most one per 2 minutes). A temporarily locked file
  (antivirus) is not treated as corrupt; a corrupt one is copied aside and saving is blocked until restored.
- Moodle cache: `moodle_cache.json`. The "updated" stamp is per course; the header shows the OLDEST course shown and
  "partial" when some courses failed.
- Recordings ("קורס מדיה", Kaltura): `app/media.py` reads blocks/video/videoslist.php (GET only, 1.5s apart, no redirects,
  no downloads) with the MoodleSession cookie stored by `app/set_moodle_cookie.py`. Exception to the REST-only rule,
  approved by Tal for these pages only. The cookie is deleted automatically 14 days after it was saved.
  A page that no longer parses raises an error and never replaces the stored list. Stored in `media.json`.
- Course files go to `C:\Uni\<course>`; files with the same name in several weeks get the item name added.

### Token renewal
Run `get_token_password.py`, then press Refresh in the app. No restart of the app is needed; the MCP server also
re-reads the keyring when Moodle reports an invalid token.

### Rules shared with the MCP server
- Submission status: `server.submission_fields()` (team assignments read the team submission first), used by both the
  `submission_status` tool and the app.
- A non-submitted box with the same name as a submitted one is shown as a duplicate; two open boxes with the same name
  are both flagged "יש תיבה בשם זהה". Quiz pass mark is parsed from the quiz description ("X תשובות נכונות מתוך Y").

### Tests
`.venv\Scripts\python.exe -m pytest -q tests` (no network, no real data). `app/selftest.py` works on a temp copy of
data.json (`--refresh` does a real read-only refresh).

Removed on purpose (2.12): the course-documents feature and the old reserve-duty rules tab.
- Packaging for another user (3.12.2026): `packaging/build_package.py` -> `dist/BGUManager-setup-<date>.zip`
  (code only, secret scan). install.cmd/install.ps1 install per-user to %LOCALAPPDATA%\BGUManager, run the Moodle
  login (get_token_password.py) and the API-key window (app/set_api_key.py), and create a desktop shortcut.
  New installs have no built-in courses: the current courses are detected from Moodle on first run.
  Study agent engines: "cli" (Claude Code logged in) or "api" (Anthropic API key in keyring bgu-moodle/anthropic_api_key,
  model claude-opus-5-5, streaming, server-side refusal fallback).
