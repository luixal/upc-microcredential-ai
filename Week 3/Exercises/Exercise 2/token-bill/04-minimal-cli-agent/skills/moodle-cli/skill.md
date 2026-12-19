---
name: moodle-cli
description: Use when the user asks about their Moodle courses, enrolments, deadlines, grades, assignments and submissions, forums, quizzes or calendar, and the `moodle-readonly` / `moodle` commands (Lamb-Project/moodle-cli, a Python CLI over the Moodle Web Services REST API) are available.
---

# Using moodle-cli (Lamb-Project)

A Python CLI that talks to a Moodle site through its Web Services REST API. Installing it gives two commands that share the same profiles and tokens:

- `moodle-readonly`: reads only. **Use this one by default.** Write commands do not exist in it, and its HTTP layer refuses non-allowlisted web-service functions.
- `moodle`: reads and writes (grading, posting, messaging, creating/deleting, enrolment...). Writes happen **as the user**. Never use it without explicit approval for that specific action.

## Before you start

```bash
command -v moodle-readonly moodle     # both should resolve
moodle-readonly --version
moodle-readonly auth status           # is there a valid profile/token?
moodle-readonly auth profiles         # which profiles exist
```

- If the commands are not found, tell the user. Do not install anything without asking.
- **Warning:** the PyPI package named `moodle-cli` is a *different* project (bunizao/moodle-cli). Never `pip install moodle-cli` / `uv tool install moodle-cli` from PyPI to fix a missing command. This tool is installed from its Git repository: `uv tool install git+https://github.com/Lamb-Project/moodle-cli.git`.
- Use `moodle-readonly <group> --help` as the authoritative reference for flags and subcommands.

## Authentication (the user does this, not you)

Credentials are stored as a token in the system keyring under a named profile. You never need to see the token.

- Normal login: `moodle auth login --url https://moodle.example.com --username <user>`. This does **not** work on SSO/CAS/SAML sites.
- SSO sites: the user copies a token from `https://<site>/user/managetoken.php` and runs `moodle auth login --url ... --username ... --token <TOKEN>`.
- Sites that show a QR code: `moodle auth qr-login` with the decoded `moodlemobile://...` URI, or `--image qr.png` (needs the optional `qr` extra). The QR passport is single use and lasts about 3 minutes, so the user must refresh the QR page right before running it. A stale key gives `invalidkey`.
- Use `--profile NAME` / `-p NAME` to pick a non-default profile.

If auth is missing or fails, stop and tell the user which of the above to run. Never ask them to paste a token or password into the chat, and never run `auth login` / `auth qr-login` yourself.

## Global options

```text
--profile, -p NAME    profile to use (default: "default")
--json                JSON output (always full text)
--trim-messages N     trim long text fields in table output to N chars
--verbose, -v         verbose output
--version             show version
```

These belong to the top-level command, so put them before the subcommand: `moodle-readonly --json course list`. If that is rejected, check `moodle-readonly --help`.

Table output never trims text unless `--trim-messages` is given. A trimmed value ends with `[… trimmed N chars]`. Treat that marker as "partial", never as the whole message.

## Read commands (`moodle-readonly`)

```bash
moodle-readonly site info                          # site and account info
moodle-readonly site functions                     # web-service functions available to this token
moodle-readonly enrol my-courses                   # courses the user is enrolled in
moodle-readonly enrol list-users <course_id>       # participants (with last access)
moodle-readonly course list
moodle-readonly course search "<text>"
moodle-readonly course get <course_id>
moodle-readonly course contents <course_id>
moodle-readonly course timeline
moodle-readonly calendar upcoming
moodle-readonly calendar events
moodle-readonly grade overview
moodle-readonly grade report <course_id>
moodle-readonly grade table <course_id>
moodle-readonly assign list
moodle-readonly assign status <assignment_id>
moodle-readonly assign submissions <assignment_id>
moodle-readonly forum list
moodle-readonly forum discussions <forum_id>       # includes reply counts and last poster
moodle-readonly forum posts <discussion_id>        # reads a whole thread
moodle-readonly quiz list
moodle-readonly quiz attempts <quiz_id>
moodle-readonly completion status <course_id>
moodle-readonly message unread
```

Other read groups exist (`user`, `group`, `feedback`, `choice`, `content`, `note`, `workshop`, `glossary`, `database`, `wiki`, `lesson`, `badge`, `cohort list`). Argument shapes vary, so check `--help` before running one. Argument names above are indicative; trust `--help` if it disagrees.

Never guess IDs. Find them first with `enrol my-courses` or `course list`, then drill down.

## Common tasks

| User asks | Do this |
|---|---|
| "Which courses am I in?" | `moodle-readonly enrol my-courses` |
| "What is due soon?" | `moodle-readonly calendar upcoming`, then `assign list` / `assign status <id>` for details |
| "My grades in course X" | find the ID, then `moodle-readonly grade report <id>` (or `grade overview` for totals) |
| "Did I hand in assignment Y?" | `moodle-readonly assign status <id>` |
| "Unanswered forum threads" | `forum list`, then `forum discussions <id>`; look at reply counts and last poster |
| "Read this discussion" | `moodle-readonly forum posts <discussion_id>` |
| "Who has gone quiet in course X?" (teacher) | `enrol list-users <course_id>` and compare last access |

For anything that needs filtering or summarizing, use `--json` and process the result.

## Writes (`moodle`) — only with explicit approval

Write commands include: `assign grade`, `forum post`, `message send`, `calendar create`, `completion update`, `file upload`, `course/user/cohort create|update|delete`, `cohort add-members|remove-members`, `role assign|unassign`, and the generic `call` escape hatch.

Rules:
1. Describe exactly what you are about to do (command, target, content) and wait for the user's explicit "yes" for that action.
2. Run one write at a time. Do not batch or loop writes without approval for the whole batch.
3. Do not retry a failed write blindly. Read the current state first, because it may have partly succeeded.
4. Never use `call` to reach a function that `moodle-readonly` refuses.

## Safety and privacy

- Output can contain student names, submissions and grades. Show only what the question needs. Do not copy it into other files, tools or messages unless the user asks.
- Read-only means nothing is written back to Moodle. It does not make the data harmless.
- Do not read or print the keyring entry or token, and do not put them in commands, logs or files.

## Troubleshooting

- `invalidkey` after `qr-login`: the QR passport expired. The user must refresh the QR page and rerun immediately.
- Access/permission error on a command: the token's web-service may not expose that function. Check `moodle-readonly site functions`, and tell the user it is not available to their account. Do not work around it.
- "No such command": the command is a write, or does not exist in `moodle-readonly`. Tell the user and ask whether they want to use `moodle`.
- Commands work in the user's terminal but not for you: the agent's shell may not have `~/.local/bin` on `PATH`, or cannot reach the keyring. Report that instead of trying to bypass it.

## Reporting back

- Summarize in the user's language with course names and dates, ordered by urgency.
- Say which command you ran when it helps the user verify the result.
- If something could not be read, say exactly what and why. Do not guess.
