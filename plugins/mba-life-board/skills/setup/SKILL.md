---
name: setup
description: Set up the MBA Life Board for a new user - create the board folder, find their calendars and job tracker sheet through the connectors they already have, and schedule the check. Use when the user says "set up my board", "get started", "set this up", or opens a task in an MBA Board project with a greeting or "what do I do" and there is no mba-board/board.json yet - including the new-project starter buttons such as "Make a plan" or "Use my tools".
---

# Set up the MBA Life Board

If this started from a greeting or a starter button rather than "set up my board", first say in one line: "Looks like your MBA Life Board isn't set up yet. It takes about 10 minutes. Want to start?" and begin on yes. If `mba-board/board.json` already exists, don't run setup again: answer with the board skill instead.

Goal: working in a few minutes with no terminal. Ask at most one question at a time, and say exactly what to tap.

1. **Connectors.** The board needs Gmail and Google Calendar; Google Drive is optional (job tracker sheet). For each required one that isn't connected, show its connect card right in the chat: search the connector registry for it and suggest it (`SearchMcpRegistry`, then `SuggestConnectors`, when those tools are available), one card at a time, Gmail first. Say one line with the card: "Tap Connect and approve Google's screen, then come back here." Wait for it, check that the connector now answers, then show the next card. Do not send the user to hunt through menus; mention Customize > Connectors only if no card can be shown. Offer the Google Drive card only when they say yes to the job tracker in step 5.
2. **Board folder.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py init mba-board` in the folder this task runs in. This makes `mba-board/board.json` and `mba-board/config.json`.
3. **Calendars.** Google Calendar `list_calendars`. Fill `calendars` in `mba-board/config.json`:
   - `personal`: the primary calendar.
   - `canvas`: a calendar whose name mentions Canvas or CourseWorks (the CourseWorks calendar feed the student subscribed to).
   - `partiful`, `campusgroups`: calendars with those names.
   Leave a slot empty when nothing matches.
   - **Feeds that are missing.** These three are calendar links the student adds inside Google Calendar, not connectors, so no card can add them. Never skip a missing one silently: without them the board has no assignments, club events or parties. Say which are missing in one message, what each adds, and ask which they use; then give the steps for those, one at a time. All three need a computer (Google Calendar's phone app can't add a calendar by link), and Google refreshes them only every 12 to 24 hours.
     - **CourseWorks (assignment due dates):** "In CourseWorks, open Calendar, then Calendar Feed, and copy the link. In Google Calendar choose Other calendars, the plus sign, then From URL, and paste it."
     - **CampusGroups (club events):** "In CampusGroups, open Events, click Subscribe, and copy the link for your personal feed (your starred events and groups). Add it in Google Calendar the same way: Other calendars, plus, From URL."
     - **Partiful (parties you're invited to):** "On a computer, open any Partiful event, click the calendar icon under the event details, choose Google Calendar, then Copy Link. Add it in Google Calendar: Other calendars, plus, From URL. The link is personal, so don't share it."
     When they say one is added, run `list_calendars` again and fill its slot. If they'd rather do it later, go on and tell them they can say "add my calendars" any time.
   - **Calendars that match no slot.** Never drop one silently. List them by name and ask once: "I also see <names>. Should the board read any of these?" (a school or Outlook calendar often holds coffee chats and calls). Add each one the user wants under a short lowercase name of its own, e.g. `"school": "<calendar id>"`; the check reads every calendar in `calendars`.
4. **CourseWorks submission status (optional, needs the laptop).** Ask right here, before the job tracker: "Do you want the board to know whether each assignment is submitted? It takes about two minutes on your laptop." If no, go on; the Canvas calendar still gives due dates. If yes:
   - Tell them: in CourseWorks open Account, then Settings, then New Access Token, name it "MBA Life Board", leave the expiry blank, and copy the token. It is shown only once.
   - Work out the laptop's system yourself; do not ask. If a device-info tool is available (it may be listed as `get_device_info`, with a prefix), call it: `platform` `darwin` is a Mac, `win32` is Windows. If this session runs on the laptop itself, your environment's platform says the same. Ask "Is your laptop a Mac or Windows?" only when neither is available (for example, the student is on their phone and the laptop is off). Give only that laptop's one line (do not send them to find a script; the plugin's folder is not on their path).
     - **Mac:** paste into Terminal:
       ```
       mkdir -p -m 700 ~/.config/mba-life-board && read -s "tok?Paste your CourseWorks token, then press Return: " && (umask 077; printf '%s' "$tok" > ~/.config/mba-life-board/canvas-token) && unset tok && echo && echo Saved
       ```
     - **Windows:** first, if they have never installed Python, have them open the Microsoft Store, search "Python", and install the newest Python 3 (one click, no settings; the Store version is the one that provides the `python3` command the add-on starts with), then quit and reopen the Claude desktop app. Then open the Start menu, type "PowerShell", open Windows PowerShell, and paste:
       ```
       $d="$HOME\.config\mba-life-board"; New-Item -ItemType Directory -Force $d | Out-Null; $s=Read-Host "Paste your CourseWorks token, then press Enter" -AsSecureString; [IO.File]::WriteAllText("$d\canvas-token",[Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)).Trim()); Remove-Variable s; "Saved"
       ```
       In PowerShell they paste with right-click or Ctrl+V; the token shows as stars.
     Say that the token is hidden while they paste it, on purpose, and that the token must never be pasted in chat. You cannot run this for them: the token would have to pass through the chat.
   - When they say it's saved, **test it**: call the `courseworks_assignments` tool (it may be listed with a prefix) with `days_back` 14, `days_ahead` 30, and tell them the result before moving on:
     - It returns rows: "CourseWorks is connected." Mention anything it marks missing.
     - "isn't connected yet": the file was not saved; have them run the line again.
     - HTTP 401: the saved text is not a valid token, most often because the Terminal line was still on the clipboard when the prompt appeared. Have them copy the token again (or make a new one) and rerun the line (up arrow, then Return or Enter). If a fresh token still fails, say the school may restrict personal tokens and go on without the add-on.
     - The tool is not there at all: the add-on runs on the laptop, so ask them to open this chat in the Claude desktop app on that laptop. On Windows, also check Python: in PowerShell `python3 --version` should print a version. If it opens the Microsoft Store or prints nothing, install Python from the Store, reopen the Claude desktop app, and test again.
   - Only offer this to the board's owner for personal use: rolling it out to classmates needs Canvas OAuth approved by the school.
4b. **CampusGroups rooms, free food and club search (optional, needs the laptop).** The CampusGroups calendar feed in step 3 only shows events from starred clubs. A separate free tool, the GSB CampusGroups API (github.com/darwie-fang/campusgroups-api), adds room search and booking, free-food events, events across every club, and CMC appointments and recruiting events. It is not part of this plugin: it installs on the student's own laptop and signs in as them. Ask once: "Want to be able to ask me for a free study room, free food on campus, or any club's events? It takes about five minutes on your laptop." If no, go on. If yes:
   - If tools named `find_free_rooms`, `get_all_events` or `find_free_food` are already available (they may carry a prefix), it is installed: skip to the test.
   - Work out the laptop's system as in step 4; do not ask.
     - **Mac:** have them paste this into Terminal and press Return:
       ```
       curl -fsSL https://raw.githubusercontent.com/darwie-fang/campusgroups-api/main/install.sh | bash
       ```
       Tell them what will happen: it downloads the tool into `~/Projects/gsb-api`, a browser window opens, they sign in with their UNI and password and approve Duo, the window closes by itself, and it offers to restart the Claude app (say yes). If it says Python isn't installed, it prints how to get it; they install it and paste the same line again.
     - **Windows:** there is no one-line installer yet. Say so, and offer the "Manual setup" steps from the tool's README (five PowerShell lines) only if they want to try; otherwise skip this step.
   - The sign-in happens only in that browser window. Never ask for the UNI password or a Duo code in chat, and never offer to sign in for them. The saved login lives in `~/.gsb-api` on their laptop: tell them never to share that folder.
   - **Test it** after the Claude app restarts (they may need to start a new chat): call `list_my_clubs`. Clubs come back: "CampusGroups is connected." "Not logged in": have them run `bash ~/Projects/gsb-api/setup.sh` and sign in again. No such tool: they need the Claude desktop app open on that laptop; a full quit (Cmd+Q) and reopen fixes most cases.
   - The login expires every week or two. When a CampusGroups tool answers "Not logged in", give the one line it prints (`bash ~/Projects/gsb-api/setup.sh`) and carry on with the rest of what they asked.
   - This is an unofficial personal project that uses the student's own login; it is not run or approved by Columbia. Say that in one line before they install.
5. **Job tracker (optional).** Ask: "Do you use a job tracker Google Sheet? Paste its link, or say skip." Save the id in `job_sheet_id`. Ask which roles should ping them right away (e.g. "product, strategy") and save as `job_focus.ping`.
6. **Time zone and quiet hours.** Default America/New_York, quiet 11pm to 7am, brief at 8am. Change only if the user says so.
7. **Schedule.** Ask one question: "I'll check your board at 8am, 1pm and 6pm on weekdays and 10am on weekends. OK, or different times?" Then create the schedule yourself with the session's scheduling tools; never ask the user to build it. Three or four checks a day keeps the board fresh and stays well inside a Pro plan; hourly checks don't.
   - **The board folder is one a later session can open** (a project or connected folder on their computer): create recurring scheduled tasks that run `/mba-life-board:check` in their time zone, one for weekdays (`0 8,13,18 * * 1-5`) and one for weekends (`0 10 * * 0,6`), on Haiku if a model choice is offered.
   - **The board folder lives only in this chat's own workspace** (a cloud chat with no connected folder): a task in a fresh session would find no board. Schedule the next check back into this same conversation as a one-off, and let each check schedule the one after it. Tell the user that pings arrive in this chat, that a new chat won't have their board, and that "check now" restarts the checks if one is ever missed.
   - Confirm in one line what you created and that "pause the checks" stops it. If there is no scheduling tool here, say so plainly and give the times so they can create the task themselves.
8. **Board page.** Make the student's private board page, the place they look at their board on web or desktop:
   - `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py page mba-board` writes `mba-board/board-page.html`.
   - Publish that file as a new artifact titled "MBA Life Board", icon "board", declaring capabilities
     `{"db": {"rules": [{"path": "", "read": "owner", "write": "owner"}]}, "user": {}}`, so only the student can read or change its data, even if the page is shared by mistake.
   - Save the link: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py set mba-board page_url=<the artifact link>`.
   - Tell the user: "Your board page: <link>. It's private to you. Pin it so it's one tap away." If publishing isn't available here, skip this step silently: "show my board" still works.
9. **Reminders to look.** Scheduled checks run quietly in the cloud, so the student gets a nudge from their own Google Calendar instead, which pops up on their phone and laptop like any event. Ask once: "Want a reminder 30 minutes after each check to look at your board? It shows up as a 5-minute event on your calendar." If yes:
   - `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py reminders mba-board` (add `--times '{"weekdays": [...], "weekends": [...]}'` if they chose other check times in step 7) prints one event per check time.
   - For each, Google Calendar `create_event` on the primary calendar: `summary`, `description`, `startTime` = the next matching day at `start` (local time, no offset), `endTime` = same day at `end`, `recurrenceData` = its `recurrence`, `availability`, `overrideReminders`, and `notificationLevel` "NONE".
   - Confirm in one line: "Done: a reminder at 8:30am, 1:30pm and 6:30pm on weekdays and 10:30am on weekends. Say stop the reminders to remove them."
   The check ignores these events, so they never show up as board items.
10. **First run.** Run the check now (`/mba-life-board:check`) and show the first brief. The check fills the page.

Never ask for a password or token in chat. Never share the board page or its project with anyone.
