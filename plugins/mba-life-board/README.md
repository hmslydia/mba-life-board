# MBA Life Board (plugin)

One board for MBA life from Gmail, Google Calendar, CourseWorks and the job tracker sheet, with pings only when something needs you and one next step per project each morning. Read and draft only: it never sends email.

## Install
- **claude.ai (also shows up in Cowork):** at claude.ai/plugins choose Add marketplace and enter `hmslydia/mba-life-board`, or Upload plugin with a zip of this folder.
- **Claude Code:** `/plugin marketplace add hmslydia/mba-life-board`, then `/plugin install mba-life-board@mba-life-board`.

Then say "set up my board" (runs `/mba-life-board:setup`). It uses the Gmail, Google Calendar and Google Drive connectors you already have and asks you to schedule the check.

## How it stays cheap
| Step | Who does it | How often |
|---|---|---|
| Compare sources with the board, decide what's new, what to ping | `scripts/board.py` (no model) | every check |
| Read new mail, pull signals out of it | Haiku (`skills/check`) | 3-4 checks a day |
| One next step per project, the morning brief | stronger model (`agents/planner.md`) | once a day |

`python3 scripts/cost_model.py` prints the before/after estimate and its assumptions.

## Parts
| Path | What it is |
|---|---|
| `skills/setup` | First-run setup: board folder, calendars, job sheet, schedule |
| `skills/check` | The scheduled check (runs on Haiku) |
| `agents/planner.md` | Daily brief and next steps (stronger model) |
| `skills/board` | Chat: questions, "applied", "snooze", "draft a reply" |
| `scripts/board.py` | The board store and all deterministic work |
| `page/board-page.html` | The student's private board page. Setup publishes it as an artifact whose database only the owner can read or write; each check writes one `board/current` document to it, and Done/Snooze presses come back through `edits/*`. If that write isn't possible, the page is republished with the board built in, and `board.html` is the last fallback |
| `servers/courseworks_mcp.py` | Optional CourseWorks add-on (read-only, no grades). Personal token for the owner only; classmates need Canvas OAuth approved by the school |

Tests: `python3 -m unittest discover -s tests`
