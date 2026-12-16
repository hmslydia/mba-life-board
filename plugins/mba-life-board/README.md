# MBA Life Board (plugin)

One board for MBA life from Gmail, Google Calendar, CourseWorks and the job tracker sheet, with pings only when something needs you and one next step per project each morning. Read and draft only: it never sends email.

## Install
- **claude.ai (also shows up in Cowork):** at claude.ai/plugins choose Add, then Add marketplace, then Add from a repository, and enter `hmslydia/mba-life-board`, or Upload plugin with a zip of this folder.
- **Claude Code:** `/plugin marketplace add hmslydia/mba-life-board`, then `/plugin install mba-life-board@mba-life-board`.

Then type `/mba-life-board:setup` in a task in your MBA Board project. It shows connect cards for Gmail and Google Calendar if they are not connected yet, helps add the calendar feeds, and schedules the check for you.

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
| `scripts/text_move.py` | Moving a board to the text number: packs the setup into one code and draws its QR code |
| `page/text-page.html` | The private page that gets the setup text onto the student's phone |
| `page/board-page.html` | The student's private board page. Setup publishes it as an artifact whose database only the owner can read or write; each check writes one `board/current` document to it, and Done/Snooze presses come back through `edits/*`. If that write isn't possible, the page is republished with the board built in, and `board.html` is the last fallback |

Tests: `python3 -m unittest discover -s tests`

## Changes in 0.5.0
- **Setup with a code.** A student who texts Hulk "new setup" gets a link that types one line into Claude with their setup code. The setup skill hands the code to Hulk's connector (`setup_from_code`), fills in the texting task from what comes back, and the student pastes the task's token into their texts with Hulk, without having to say "copied" first: Claude watches for the new task in a background tab and reports it to Hulk itself. No pasted instructions, no server address, no setup page and no QR code. Needs the server side (darwie-fang/hulk, switch `setup_by_plugin`).
- The task made this way is named "Hulk" with the date, holds no key, and takes its rules from Hulk's server with every message, inside fixed yes-first limits.
- Setup says how long it takes and that it needs a paid Claude plan before it starts. The hand-over says to click three times on the token and press Cmd+C (Ctrl+C on Windows): a double-click stops at the dashes in the token and gets only part of it, and the Copy button in the token box doesn't always work (0.5.0-test.5).
- When the browser panel shows Claude's sign-in (most students haven't signed in there before), setup says one line and then watches for the sign-in to finish, checking about every 2 seconds, and carries on by itself. It no longer waits to be told. After 5 minutes it falls back to asking for "done".
- The older way (setup page and pairing code) is unchanged for students without a code.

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
- Setup in Claude connects Gmail and Google Calendar and makes the board. CourseWorks, CampusGroups, Partiful and Outlook are connected by text afterwards: the board texts one link per site, the student signs in on their laptop, and the board reads their calendar links, their club list and whether school email forwards to Gmail. Nothing is copied or pasted, and nothing is subscribed in Google Calendar. A pasted link works as a fallback.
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

## Changes in 0.4.0
- **Setup is shorter.** Setup in Claude no longer opens CourseWorks, CampusGroups, Partiful and Outlook in a browser. Once you move to text, the board texts you one link for each: open it on your laptop, sign in, and it reads your calendar link, your clubs, and whether school email forwards to Gmail by itself. A site your Google Calendar already has is skipped.
- **Outlook.** The board's text tells you up front what it will switch on (publishing your calendar as a private link, forwarding school email to Gmail). Opening the link is your go-ahead; tell it no and it moves on.
- **Reply in your own words.** "That link expired", "skip Partiful", "I'm at my laptop now" all work while you're connecting sites.
- The setup code now says which calendars are already in your Google Calendar.

## Changes in 0.3.14
- **Check-ins by text.** The board texts you a short brief at 8am, 1pm and 6pm on weekdays (10am weekends): what's due, what's next, and emails that need you. Quiet check-ins send nothing.
- **Follow-ups.** Text "remind me about this at 4" or "check back tomorrow" and the board texts you then.
- **Faster replies.** Your calendars are listed in the instructions, notes are read only when a question needs them, and the reply goes out in one step.
- Calendar links you saved at setup (CourseWorks, Partiful, Outlook) and WhatsApp groups now reach the text assistant from the server, with no change on your side.
- Already on text? Say "update my text setup" to get this.

## Changes in 0.3.13
- **Texting feels like iMessage.** Your texts show "Read" as soon as they arrive. The assistant reacts with a tapback where a friend would (a thumbs up for "remember this", a heart for thanks), and sends only the tapback when that says it all.
- **Reply works both ways.** Use Reply on one of the board's texts and the assistant knows which one you mean. Its answer is shown as a reply to your message when you've sent more since, so it's clear which one it answers.
- Your own tapbacks on the board's texts get no reply.
- Already on text? Say "update my text setup" to get this.

## Changes in 0.3.12
- Setup no longer offers calendar reminders after each check. Say "remind me to check my board" to add them.

## Changes in 0.3.11
- **The text assistant remembers.** Tell it "remember that I..." and it keeps a short dated note. Notes live on a private page in your own Claude account, "MBA Board notes", under Artifacts. Nothing extra to connect: no Google Drive.
- **Text it photos and documents.** Send a photo, or a document such as your resume, with "keep this". The assistant opens it, answers from it, and keeps it beside your notes. The file passes through the board's server on its way to your Claude and is not stored there (the texting service that delivers your messages holds its own copy). A photo sent only to ask a question is not kept, and it won't keep ID documents or card details.
- **A photo and its caption count as one message**, even though phones send them as two.
- **Already on text? Say "update my text setup".** It changes your existing task in place: no new token, no QR code.
- New command `board.py notes-page`; `board.py claude-task` takes `--from-old` for updates and prints the cloud environment's setup script (it installs the iPhone photo converter once).
- The board's server stores your phone number and your text history. Notes, photos and documents are stored only in your Claude account.

## Changes in 0.3.10
- **One scan moves you to text.** The setup page now has a box for your Claude task token. Pasting it redraws the QR code in the page, so the token travels inside the one setup text. Nothing is sent from the page, and there is no separate token page or token text any more.
- **Text is answered by your own Claude only.** New people no longer sign in to Google on the board's server. Setup asks nothing about it: Gmail and Calendar are the ones already connected in Claude.
- The setup page drops the "what the text carries" list.

## Changes in 0.3.9
- **Your own Claude can answer your texts.** When moving a board to the text number, setup now offers a choice: the board's built-in assistant, or a scheduled task in your own Claude account that uses the Gmail and Calendar connectors you already have. Setup fills in the task for you in the browser; you click Create, copy the token it shows once, and paste it into a page on the board's server. The token never passes through the chat.
- New commands: `board.py claude-task` (writes the task's instructions and prints what to fill in) and `board.py claude-task-id` (records the task once it exists).
- Each text answered this way uses some of your Claude plan's usage, and needs a paid Claude plan.

## Changes in 0.3.8
- **Move to text.** A board can move to the text number, where the student texts questions and gets check-ins without a laptop or the Claude app. Setup offers it as its last step, "move my board to text" does it any time, and a board set up on an older version is told about it once, under a brief.
- **One text does the move.** `board.py text` writes a private page with a QR code, an Open in Messages link and a Copy button. The text holds one packed code with the student's calendar links, clubs, applications in progress, open deadlines and to-dos, and work handed in but not yet due. The code is never printed or shown in chat.
- **Nothing is deleted.** Moving pauses the checks here; "move my board back" resumes them.
- `text_number` in `config.json` is the number to text. Empty turns the offer off.
