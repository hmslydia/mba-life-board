# MBA Life Board

One board for classes, recruiting and club life, built from the Gmail and Google Calendar you already use. It pings you only when something needs you, sends one next step per project each morning, and keeps a private board page you can open anytime.

## Before you start

You need:
- A paid Claude plan: Pro, Max, Team or Enterprise. The free plan doesn't include Cowork. On a Team or Enterprise plan, your admin has to turn Cowork on.
- The Claude desktop app, on a Mac or Windows computer. Setup can't be done on a phone.
- Your phone nearby, for Duo and for Partiful's sign-in code.
- About 15 minutes.

| Step | Required? | What happens if you skip it |
|---|---|---|
| 1. Install the plugin | Required | The board can't run |
| 2. Connect Gmail and Google Calendar | Required | The board can't run |
| 3. Turn on CourseWorks emails | Required | Work you hand in keeps showing as not submitted until you reply "submitted" |
| 4. Start the board | Required | The board can't run |

During Step 4 you sign in to four sites:

| Site | Required? | What happens if you skip it |
|---|---|---|
| CourseWorks | Required | No class deadlines on your board |
| Outlook | Required | CourseWorks and CampusGroups emails may not reach the board, and your school meetings are missing |
| CampusGroups | Recommended | The board doesn't know which clubs are yours. It still knows every club's events |
| Partiful | Optional | Partiful parties don't show on your board. Skip it if you don't have a Partiful account |

## Step 1. Install the plugin (required)

1. On your computer, go to [claude.ai/plugins](https://claude.ai/plugins) and sign in to Claude.
2. Choose **Add**, then **Add from repository**.
3. Paste this and confirm:
   ```
   hmslydia/mba-life-board
   ```
4. Find **MBA Life Board** in the list and choose **Install**.

## Step 2. Connect Gmail and Google Calendar (required)

The board reads both: Gmail for recruiting emails, interview invites and CourseWorks emails, and Google Calendar for your events. Use the same Google account for both, the one you check every day.

1. On claude.ai, open **Customize**, then **Connectors**.
2. Find **Gmail**, choose **Connect**, sign in to your Google account and approve Google's screen.
3. Find **Google Calendar** and connect it the same way, with the same Google account.

The board only reads your mail and creates drafts. It never sends, labels, archives or deletes email. You don't need Google Drive.

## Step 3. Turn on CourseWorks emails (required)

Grading emails tell the board that you handed an assignment in, so it stops reminding you about it. The board never reads or shows your grade. Announcement emails bring news your professors post.

1. Go to [courseworks2.columbia.edu/profile/communication](https://courseworks2.columbia.edu/profile/communication) (**Account**, then **Notifications**) and sign in with your UNI and Duo.
2. On the **Grading** row, select the icon under your email address and choose **Notify immediately**.
3. On the **Announcement** row, select the icon under your email address and choose **Notify immediately**.

Your choices save as you make them. These emails go to your school address. In Step 4, Claude checks that your school email forwards to your Gmail.

## Step 4. Start the board (required)

1. Open the Claude desktop app and go to **Cowork**.
2. Go to **Plugins** and click the **+** icon on **MBA Life Board** to add it to your plugins.
3. In the sidebar, open **Projects**, make a new project called **MBA Board**, and choose **Start from scratch**. You don't need to make a folder.
4. Start a task in that project, paste this exactly (with the slash), and press Enter:
   ```
   /mba-life-board:setup
   ```
   As you type the slash, Claude shows a menu; you can also pick **mba-life-board:setup** from it.

Claude guides you through the rest, one thing at a time:

5. **Connections.** If Gmail or Google Calendar isn't connected, Claude shows a **Connect** card for it. Choose **Connect** and approve Google's screen.
6. **The four sites.** Claude opens CourseWorks, CampusGroups, Partiful and Outlook in tabs of a browser inside the desktop app. If you don't see the browser, press **Cmd+Shift+B** on a Mac or **Ctrl+Shift+B** on Windows, or click the globe icon.
7. **CourseWorks:** sign in with your UNI and Duo. Claude saves your CourseWorks calendar link and tells you how many things are due in the next three weeks.
8. **CampusGroups:** this is usually already signed in after CourseWorks. If it isn't, sign in with your UNI. Claude reads your list of clubs and tells you how many it found.
9. **Partiful:** sign in with the code Partiful texts you. If you don't have a Partiful account, tell Claude you don't use it.
10. **Outlook:** sign in with your school Microsoft account. Claude checks two things and asks before changing either:
    - whether your school email forwards to your Gmail. If it doesn't, Claude offers to turn on forwarding and keep a copy in Outlook.
    - whether your Outlook calendar has a private link. If it doesn't, Claude offers to make one. Anyone who had that link could see your events, so Claude keeps it only in your board.
11. **Check times.** Claude asks: "I'll check your board at 8am, 1pm and 6pm on weekdays and 10am on weekends. OK, or different times?" The checks run even when your laptop is closed. You can pause or change them under **Scheduled** in the sidebar.
12. **Board page and reminders.** Claude makes your private board page and asks whether you want a calendar reminder 30 minutes after each check.
13. **First check.** Claude runs the first check and shows your first brief.

You type every password and code yourself; Claude never sees them. Claude only reads these sites, apart from the two Outlook changes in item 10, and it asks you before each one. It never joins, stars, registers or signs out of anything.

Pin your board page so it's one tap away. Always use the **MBA Board** project: a task started somewhere else can't see your board.

## Using it

Your board page shows your projects, each one's next step and everything open, and updates after every check. Press **Done**, **Not interested** or **Snooze 3 days** on an item and the next check takes it off your board.

Or say these in the MBA Board project:

| Say | What happens |
|---|---|
| what's on this week? | Everything dated across classes, recruiting and social, with clashes flagged |
| applied / done / not interested | Updates that item |
| snooze till Friday | Hides the item until then |
| draft a reply | Puts a draft in Gmail for you to review and send |
| block Saturday 2 to 5 | Adds a Google Calendar event |
| show my board | Gives you the link to your board page |
| check now | Runs a check right away |

Pings are quiet from 11pm to 7am, except interview invites and offers.

## Where your data lives

Your board is a file in your MBA Board project, and your board page is private to your Claude account: only you can open its data, even if the link is shared by mistake. Claude reads your mail and calendars through your own connectors. Nothing is shared with classmates or with the people who made the plugin.

## If something's off

| You see | Do this |
|---|---|
| "No board" when a check runs | Make sure the scheduled check belongs to the MBA Board project, or type **/mba-life-board:setup** there |
| No due dates from classes | Say **connect CourseWorks** in the MBA Board project |
| A check says to run setup for a site again | Say **connect CourseWorks**, **connect Partiful** or **connect Outlook** |
| Work you handed in still shows as not submitted | Do Step 3, then say **connect Outlook** to check forwarding, or reply **submitted** |
| Your clubs are wrong or missing | Say **update my clubs** |
| No morning brief | Check that Gmail and Google Calendar are still connected, and open **Scheduled** to see whether the 8am run happened |
| Board page looks out of date | Check the "Updated" time at the top, then say **check now** |
| Too many pings | Say which ones you don't want, for example **only ping me for product roles** |

## For developers

The plugin lives in [plugins/mba-life-board](plugins/mba-life-board) (how it works, cost, tests). In Claude Code: `/plugin marketplace add hmslydia/mba-life-board`, then `/plugin install mba-life-board@mba-life-board`. Originally built by Darwie Fang.
