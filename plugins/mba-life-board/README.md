# MBA Life Board (plugin)

One board for MBA life from Gmail, Google Calendar, CourseWorks and the job tracker sheet, with pings only when something needs you and one next step per project each morning. Read and draft only: it never sends email.

## Install
- **claude.ai (also shows up in Cowork):** at claude.ai/plugins choose Add marketplace and enter `hmslydia/mba-life-board`, or Upload plugin with a zip of this folder.
- **Claude Code:** `/plugin marketplace add hmslydia/mba-life-board`, then `/plugin install mba-life-board@mba-life-board`.

Then type `/mba-life-board:setup` in a task in your MBA Board project. It shows connect cards for Gmail and Google Calendar if they are not connected yet (Google Drive is optional), helps add the calendar feeds, and schedules the check for you.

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

Tests: `python3 -m unittest discover -s tests`

## Changes in 0.2.0
- Calendar events with times west of UTC (for example `-05:00`) are no longer dropped.
- All-day CourseWorks due dates count as due at 11:59pm local time and no longer crash triage.
- An assignment reported by both the CourseWorks calendar feed and the add-on is kept once, with its submission status. Pre-class reading is left off.
- Setup asks about calendars that match no slot (they can be added under their own name, such as `school`) and offers the CourseWorks add-on right after calendars, with a Terminal line that works from any folder and a connection test.

## Changes in 0.3.0
- Setup shows connect cards for Gmail and Google Calendar in the chat instead of sending the student to a settings menu.
- Setup names any missing calendar feed (CourseWorks, CampusGroups, Partiful), says what it adds, and gives the steps.
- Setup creates the schedule itself. In a cloud chat with no folder on the student's computer, checks are scheduled back into the same conversation, one at a time.

## Changes in 0.3.5
- Calendar events from imported calendars with long ids no longer overwrite each other.

## Changes in 0.3.6
- Setup is browser-driven. The student connects Gmail and Google Calendar, then signs in to CourseWorks, CampusGroups, Partiful and Outlook; setup reads their calendar links, their club list and whether school email forwards to Gmail. Nothing is copied or pasted, and nothing is subscribed in Google Calendar. Every step has a paste-or-pick fallback.
- CourseWorks, Partiful and a published Outlook calendar are read straight from their links on every check, so a change shows up on the next check instead of after Google's 12 to 24 hour refresh.
- CourseWorks titles are cleaned (course and section suffixes removed), date-only due dates count as 11:59pm, and each item links to its assignment page. Assignments are recognised by the feed's own type, so ones with plain names (a case called "HCA") are no longer missed.
- A CourseWorks "Assignment Graded" or "Submission Posted" email marks that assignment submitted. The board never reads the grade.
- The tech job list and the all-clubs event list are shared sheets built into the board and read through their public links. Google Drive is no longer needed, and setup asks nothing about recruiting.
- Removed: the CourseWorks access-token add-on and the optional CampusGroups laptop tool step. The board can't see submissions directly: it reminds before each deadline and the student replies "submitted". Room booking is not part of the plugin.

### What the board reads
Gmail (read and draft only), Google Calendar, the student's own CourseWorks, Partiful and Outlook calendar links, their CampusGroups group list (read once at setup), and two shared sheets: a tech internship job list and a list of CampusGroups student events.

## Changes in 0.3.7
- Graded work due in the next 24 hours that isn't marked submitted is the first line of every check and brief, ahead of recruiting and social items, and repeats until the student replies "submitted".
- Each check sends one phone notification when there is something to say, most urgent first, and a second one for anything due before the next check. Nothing is sent when nothing is new, or in quiet hours unless a deadline is under two hours away.
- Setup always opens Outlook. Mail already reaching Gmail no longer makes it skip the Outlook step, which also collects the school calendar link.
- The job list is read through a one-hop public address, with retries, and job questions in chat are answered from the board first. A Google Sheets or Drive connection is never required.
