# BGU Manager: a study app on a read-only Moodle MCP server

Two tools I built for my own studies at Ben-Gurion University:

1. **A read-only MCP server** that lets an AI assistant (Claude Code) read my Moodle data: courses, deadlines, assignments, grades, course files and forum posts. It cannot change anything.
2. **BGU Manager**, a Hebrew desktop app for Windows built on the same read layer. It shows what is due, what changed since I last looked, recordings, course files, exams, my weekly timetable and make-up work, and it includes a study agent that works only from the course material.

## Demo

[![BGU Manager walkthrough (sped-up preview)](docs/demo-preview.gif)](https://talyanai.github.io/media/bgu-manager-demo.mp4)

[Watch the full video](https://talyanai.github.io/media/bgu-manager-demo.mp4) (57 seconds, no sound. Made-up demo data, recorded from the app interface in a browser.) The file is also in [`docs/demo.mp4`](docs/demo.mp4). The preview above is sped up.

The screenshots use made-up demo data, not my real courses or grades.

![Home screen: late items, what is due in the next three days, today's classes](docs/screenshots/home.png)

| | |
|---|---|
| ![Assignments by course with real submission status](docs/screenshots/assignments.png) | ![Semester Gantt: assignments, quizzes and exams against the academic calendar](docs/screenshots/semester-gantt.png) |
| **Assignments.** Status comes from Moodle (submitted, draft, late but still open, closed). Team assignments read the team submission. | **Semester Gantt.** Every assignment, quiz and exam per course, on the official academic calendar. |
| ![Recordings per course, with "next to watch"](docs/screenshots/recordings.png) | ![Study agent: summary, practice questions, explanation, exam review plan](docs/screenshots/study-agent.png) |
| **Recordings.** Lectures and tutorials per course, with "next to watch" and a watched mark. | **Study agent.** Summaries, practice questions with answers, explanations and an exam review plan, from the course files only. |

## The problem

Deadlines, quizzes, recordings and lecturer announcements are spread across many course pages. Moodle does not show which of my submissions are really complete, the exam timetable and class schedule live in other systems, and after reserve duty it is hard to see what I missed.

## What it does

**MCP server (`server.py`)**
- Eight read-only tools: `list_courses`, `upcoming_deadlines`, `assignments`, `grades`, `course_contents`, `forum_discussions`, `submission_status`, `download_file`.
- A closed allowlist of 12 Moodle web-service functions. Anything else is refused in code, including every function that writes, submits, deletes or sends.
- The Moodle token lives in Windows Credential Manager (via `keyring`). It is never written to a file, returned to the assistant or logged.
- Throttled requests with retry, validated IDs, and downloads restricted to the Moodle host's `pluginfile.php` with no redirects and no overwriting.

**BGU Manager (`app/`)**
- **Home:** late items that can still be submitted, what is due soon, today's classes, and what changed since the last visit (new or moved assignments, files, recordings, announcements, grades).
- **Assignments, Gantt and exams:** real submission status, a semester timeline, and an exam table.
- **Recordings and course files:** per-course lists with "next to watch", and downloads into a local folder per course.
- **Make-ups and reserve duty:** pick a period of absence and get a list of what was missed, spread-out make-up tasks, and draft extension requests. The app never sends them.
- **Study agent:** runs through Claude Code or the Anthropic API and reads only the course files the student picks.
- **Reminders:** Windows notifications 48 and 6 hours before anything still open closes. On my own computer, scheduled Claude tasks put reminders in Google Calendar instead.

## Safety

- The app has no network port. The UI talks to Python through pywebview, and the token never reaches the UI.
- All reads go through the server's allowlist.
- My own copy has one write path: `app/submit.py`, which submits an assignment. It is off by default. In live mode every submission shows a native Windows Yes/No dialog with "No" as the default, and Moodle's status is re-read before submitting. Live mode switches off whenever the app starts or closes.
- The package for other students leaves `submit.py` out completely, so that edition cannot write to Moodle at all.
- Recordings use one exception to the REST-only rule: GET requests to the recordings pages with a session cookie the user pastes in. The cookie is deleted automatically after 14 days.

## Packaging for another student

`packaging/build_package.py` builds a zip that contains only code and refuses to build if it finds anything that looks like a secret. `install.cmd` installs per user, with no admin rights:
- a Python virtual environment;
- Moodle sign-in, where the password is sent once to Moodle and not stored;
- an optional API key for the study agent;
- the reminder task;
- a desktop shortcut.

A new user signs in inside the app, and their current courses are detected from Moodle.

## Tests

```
python -m pytest -q tests
```

49 tests, with no network access and no real data. They cover:
- the submission safety guards;
- the shared Moodle status rules;
- local data handling and migration;
- recordings parsing;
- reserve-duty make-ups;
- change detection;
- reminder timing.

## Setup (MCP server only)

1. `pip install -r packaging/requirements.txt`
2. Store your own Moodle mobile token: `python get_token_password.py`. The password is typed without echo and is not stored.
3. Register the server in Claude Code: `claude mcp add bgu-moodle -s user -- python path/to/server.py`

To run the app: `pythonw app/bgu_manager.py`. More detail is in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Limits

- Personal tools: Windows only, written for BGU's Moodle, and dependent on the university allowing the mobile web service.
- The timetable and exam dates are entered by hand, because Moodle does not hold them.
- The recordings list depends on parsing a Moodle page, which can break when that page changes.
- No CI. The tests run locally.
- I specified the behaviour and the safety rules and built it with AI coding assistants (Claude Code). I reviewed the allowlist, the write path and the tests.
