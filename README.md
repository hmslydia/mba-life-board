# MBA Life Board

One board for classes, recruiting and club life, built from the Gmail and Google Calendar you already use. It pings you only when something needs you, sends one next step per project each morning, and keeps a private board page you can open anytime.

**You need:** a Claude Pro plan or higher, and the Claude desktop app. Setup takes about 10 minutes.

## 1. Install the plugin

1. In a web browser, go to [claude.ai/plugins](https://claude.ai/plugins) and sign in.
2. Choose **Add**, then **Add from repository**, and paste:
   ```
   hmslydia/mba-life-board
   ```
3. Install **MBA Life Board** from the list.

It also shows up in the Claude desktop app, because plugins belong to your account.

## 2. Connect Gmail and Google Calendar

On claude.ai, open **Customize > Connectors** and connect **Gmail** and **Google Calendar** with your school Google account. Connect **Google Drive** too if you track jobs in a Google Sheet.

The board only reads your mail and creates drafts. It never sends, labels, archives or deletes email.

## 3. Have your CourseWorks calendar link ready

In CourseWorks, open **Calendar**, then **Calendar Feed**, and copy the link. Setup will ask you to paste it. This is how the board learns your due dates, and it picks up a professor's changes on the next check.

The link is read-only, but anyone who has it can see your CourseWorks calendar, so only paste it into your own board chat.

If you use Partiful or CampusGroups, add those calendar links to Google Calendar on the web: next to **Other calendars** press **+**, choose **From URL**, and paste.

## 4. Start the board

1. Open the Claude desktop app and go to **Cowork**.
2. Go to **Plugins** and click the **+** icon on **MBA Life Board** to add it to your plugins.
3. In the sidebar, open **Projects**, make a new project called **MBA Board**, and choose **Start from scratch**. You don't need to make a folder.
4. Start a task in that project, paste this exactly (with the slash), and press Enter:
   ```
   /mba-life-board:setup
   ```
   As you type the slash, Claude shows a menu; you can also pick **mba-life-board:setup** from it.

Claude finds your calendars, asks for your job tracker sheet if you have one, asks which roles should ping you right away (for example product or strategy), and offers a calendar reminder after each check. It also schedules the checks for you: 8am, 1pm and 6pm on weekdays and 10am on weekends, unless you pick other times. The checks run even when your laptop is closed, and you can pause or change them under **Scheduled** in the sidebar.

You get your first brief and a link to your own board page. Pin that page so it's one tap away.

Always use the **MBA Board** project. A task started somewhere else can't see your board.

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
| No due dates from classes | Do step 3, then say **check now** |
| No morning brief | Check that Gmail and Calendar are still connected, and open **Scheduled** to see whether the 8am run happened |
| Board page looks out of date | Check the "Updated" time at the top, then say **check now** |
| Too many pings | Say which ones you don't want, for example **only ping me for product roles** |

## For developers

The plugin lives in [plugins/mba-life-board](plugins/mba-life-board) (how it works, cost, tests). In Claude Code: `/plugin marketplace add hmslydia/mba-life-board`, then `/plugin install mba-life-board@mba-life-board`. Originally built by Darwie Fang.
