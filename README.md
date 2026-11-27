# Moodle MCP server (read-only)

A local [Model Context Protocol](https://modelcontextprotocol.io) server that lets an AI assistant read a student's Moodle data (courses, deadlines, grades) and cannot change anything. Built for my own university's Moodle, with Claude Code in mind.

## Tools (8, all read-only)
`list_courses`, `upcoming_deadlines(days=14)`, `assignments(courseid)`, `grades(courseid)`, `course_contents(courseid)`, `forum_discussions(forumid)`, `submission_status(courseid)`, `download_file(url, course)`.

## How it works
- A stdio MCP server in Python over the Moodle Web Services REST API, using the student's own `moodle_mobile_app` token. No browser automation and no cookies.
- The token is kept in the operating system's credential store (service `bgu-moodle`, user `token`) through the `keyring` library. It is never written to a file, returned to the assistant or logged.
- **Closed allowlist.** The server can call only these Moodle functions; anything else is refused in code, and a function is also refused if the site does not grant it to the account: `core_webservice_get_site_info`, `core_enrol_get_users_courses`, `mod_assign_get_assignments`, `core_calendar_get_action_events_by_timesort`, `gradereport_user_get_grade_items`, `core_course_get_contents`, `mod_forum_get_forum_discussions`, `mod_assign_get_submission_status`, `mod_quiz_get_quizzes_by_courses`, `mod_quiz_get_user_attempts`, `mod_quiz_get_user_best_grade`.
- No function that writes, submits, deletes, posts or sends is allowed. Participant lists and forum author details are never returned.
- Requests are throttled (0.5 s apart) with retry and back-off, identifiers are validated, and HTTP request logging is silenced because download links carry the token.
- Downloads: https only, the host must be the Moodle host, `pluginfile.php` paths only, no redirects, a size limit, and existing files are never overwritten. Files are saved under a fixed local folder, `C:\Uni\<course>` by default (`DOWNLOAD_ROOT` in `server.py`).

## Setup
1. `pip install -r requirements.txt`
2. Get your own Moodle mobile-service token from your institution's Moodle (for example under Preferences, Security keys, if your site allows it), and store it without echoing it:
   `python -c "import keyring, getpass; keyring.set_password('bgu-moodle', 'token', getpass.getpass())"`
3. Connect it to Claude Code:
   `claude mcp add bgu-moodle -s user -- python path/to/server.py`
4. Set `MOODLE_URL` to your own Moodle if it is not the default; only university Moodle hosts configured in the code are accepted.

To revoke access, reset the token in Moodle and delete the entry from the credential store.

## Limits
- Personal, single-user tool that runs locally. It is not packaged and has no automated tests.
- It depends on your institution allowing the mobile web service and on a token that the institution can reset.
- Written for one university's Moodle; other sites may need changes.
- Built with AI coding assistants from my own specification; I reviewed the allowlist and the safeguards.
