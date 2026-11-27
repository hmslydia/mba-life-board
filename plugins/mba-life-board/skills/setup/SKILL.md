---
name: setup
description: Set up the MBA Life Board for a new user - create the board folder, find their calendars and job tracker sheet through the connectors they already have, and schedule the check. Use when the user installs the plugin or says "set up my board".
---

# Set up the MBA Life Board

Goal: working in a few minutes with no terminal. Ask at most one question at a time, and say exactly what to tap.

1. **Connectors.** The board needs Gmail and Google Calendar; Google Drive is optional (job tracker sheet). If one isn't connected, ask the user to connect it from Customize > Connectors and wait.
2. **Board folder.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py init mba-board` in the folder this task runs in. This makes `mba-board/board.json` and `mba-board/config.json`.
3. **Calendars.** Google Calendar `list_calendars`. Fill `calendars` in `mba-board/config.json`:
   - `personal`: the primary calendar.
   - `canvas`: a calendar whose name mentions Canvas or CourseWorks (the CourseWorks calendar feed the student subscribed to).
   - `partiful`, `campusgroups`: calendars with those names.
   Leave a slot empty when nothing matches. If there's no Canvas calendar, tell the user once: "In CourseWorks, open Calendar, then Calendar Feed, copy the link, and in Google Calendar choose Other calendars, then From URL." It's optional.
4. **Job tracker (optional).** Ask: "Do you use a job tracker Google Sheet? Paste its link, or say skip." Save the id in `job_sheet_id`. Ask which roles should ping them right away (e.g. "product, strategy") and save as `job_focus.ping`.
5. **Time zone and quiet hours.** Default America/New_York, quiet 11pm to 7am, brief at 8am. Change only if the user says so.
6. **Schedule.** Ask the user to create one scheduled task that runs `/mba-life-board:check` at 8am, 1pm and 6pm on weekdays and 10am on weekends, using the Haiku model if the scheduler offers a model choice. Three or four checks a day keeps the board fresh and stays well inside a Pro plan; hourly checks don't.
7. **Board page.** Make the student's private board page, the place they look at their board on web or desktop:
   - `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py page mba-board` writes `mba-board/board-page.html`.
   - Publish that file as a new artifact titled "MBA Life Board", icon "board", declaring capabilities
     `{"db": {"rules": [{"path": "", "read": "owner", "write": "owner"}]}, "user": {}}`, so only the student can read or change its data, even if the page is shared by mistake.
   - Save the link: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py set mba-board page_url=<the artifact link>`.
   - Tell the user: "Your board page: <link>. It's private to you. Pin it so it's one tap away." If publishing isn't available here, skip this step silently: "show my board" still works.
8. **First run.** Run the check now (`/mba-life-board:check`) and show the first brief. The check fills the page.
9. **CourseWorks add-on (optional, laptop only).** Submission status ("did I turn this in?") needs the add-on. Today it uses a personal CourseWorks token: in CourseWorks open Account, then Settings, then New Access Token; then in Terminal run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/connect_courseworks.py` and paste it there (never in chat). Only offer this to the board's owner for personal use: rolling it out to classmates needs Canvas OAuth approved by the school.

Never ask for a password or token in chat. Never share the board page or its project with anyone.
