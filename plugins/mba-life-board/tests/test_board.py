import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import board  # noqa: E402

NOW = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)  # 10am New York


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        board.init(self.d)
        self.b = board.load(self.d)
        self.cfg = board.config(self.d)

    def tearDown(self):
        self.tmp.cleanup()

    def test_application_then_interview_moves_forward_and_pings(self):
        out = board.ingest_gmail(self.b, [{"kind": "applied", "company": "Stripe", "title": "Product Manager Intern",
                                           "thread_url": "https://mail/1", "subject": "Thanks for applying",
                                           "date": "2026-11-29T10:00:00Z"}], NOW)
        self.assertEqual(out[0]["change"], "new")
        iid = out[0]["id"]
        out = board.ingest_gmail(self.b, [{"kind": "interview", "company": "Stripe", "title": "Product Manager Intern",
                                           "thread_url": "https://mail/2", "subject": "First round",
                                           "date": "2026-11-30T09:00:00Z", "when": "2026-12-03T19:00:00Z"}], NOW)
        self.assertEqual(out[0]["id"], iid)
        self.assertEqual(self.b["items"][iid]["status"], "interviewing")
        self.assertEqual(len(self.b["items"][iid]["linked_threads"]), 2)
        self.assertTrue(out[0]["ping"])

    def test_status_never_moves_backward_automatically(self):
        board.upsert(self.b, {"id": "job-x-pm", "type": "job", "status": "interviewing", "title": "PM"}, NOW)
        board.upsert(self.b, {"id": "job-x-pm", "type": "job", "status": "applied"}, NOW)
        self.assertEqual(self.b["items"]["job-x-pm"]["status"], "interviewing")

    def test_unchanged_source_data_is_not_reported_again(self):
        ev = [{"id": "e1", "summary": "Friendsgiving", "start": {"dateTime": "2026-12-02T23:00:00Z"},
               "end": {"dateTime": "2026-12-03T02:00:00Z"}}]
        self.assertEqual(len(board.ingest_calendar(self.b, ev, "partiful", self.cfg, NOW)), 1)
        self.assertEqual(board.ingest_calendar(self.b, ev, "partiful", self.cfg, NOW), [])

    def test_canvas_feed_keeps_deliverables_only(self):
        ev = [{"id": "a", "summary": "Problem Set 4 [Corporate Finance]", "start": {"dateTime": "2026-12-01T04:59:00Z"}},
              {"id": "b", "summary": "Session 12 [Corporate Finance]", "start": {"dateTime": "2026-12-01T15:00:00Z"}}]
        out = board.ingest_calendar(self.b, ev, "canvas", self.cfg, NOW)
        self.assertEqual([o["title"] for o in out], ["Problem Set 4"])

    def test_calendar_times_west_of_utc_are_kept(self):
        ev = [{"id": "p1", "summary": "Sunday Roast | Partiful", "start": {"dateTime": "2026-12-06T12:30:00-05:00"}},
              {"id": "p2", "summary": "Dinner | Partiful", "start": {"dateTime": "2026-12-06T19:00:00+01:00"}}]
        out = board.ingest_calendar(self.b, ev, "partiful", self.cfg, NOW)
        self.assertEqual(len(out), 2)

    def test_extra_calendar_is_read_like_the_personal_one(self):
        ev = [{"id": "s1", "summary": "Lara // Darwie", "start": {"dateTime": "2026-11-30T17:00:00-05:00"}},
              {"id": "s2_x", "summary": "Weekly practice", "recurringEventId": "s2",
               "start": {"dateTime": "2026-11-30T11:00:00-05:00"}}]
        out = board.ingest_calendar(self.b, ev, "school", self.cfg, NOW)
        self.assertEqual([o["title"] for o in out], ["Lara // Darwie"])
        self.assertEqual(self.b["items"][out[0]["id"]]["source"], "school")

    def test_all_day_due_date_means_end_of_day_and_triage_survives(self):
        ev = [{"id": "c1", "summary": "Problem Set 9 [Financial Accounting]", "start": {"date": "2026-12-01"}}]
        out = board.ingest_calendar(self.b, ev, "canvas", self.cfg, NOW)
        self.assertEqual(out[0]["date"], "2026-12-02T04:59:00+00:00")  # 11:59pm New York
        self.assertEqual([p["title"] for p in board.triage(self.b, self.cfg, NOW)["pings"]], ["Problem Set 9"])
        board.upsert(self.b, {"id": "task-allday", "type": "task", "status": "open", "title": "Old all-day item",
                              "date": "2026-12-01T00:00:00"}, NOW)  # boards saved before this fix
        board.triage(self.b, self.cfg, NOW)

    def test_addon_row_replaces_calendar_copy_and_keeps_user_state(self):
        ev = [{"id": "c1", "summary": "Problem Set 8 (ACCTB6001_003_2026_3 - Financial Accounting) [Financial Accounting  (S) FA2026]",
               "start": {"dateTime": "2026-12-01T15:50:00Z"}}]
        cal = board.ingest_calendar(self.b, ev, "canvas", self.cfg, NOW)[0]["id"]
        self.b["items"][cal]["snooze_until"] = "2026-12-01T00:00:00Z"
        board.save_steps(self.b, {"projects": [{"id": "acct", "title": "Accounting", "item_ids": [cal]}]}, NOW, self.cfg)
        board.done_check(self.b, self.cfg, NOW, [cal])
        rows = [{"assignment_id": 77, "name": "Problem Set 8", "course": "Financial Accounting (S) FA2026",
                 "due_at": "2026-12-01T15:50:00Z", "submitted": False, "missing": False},
                {"assignment_id": 78, "name": "BA10: Required preclass reading and preparation", "course": "BA",
                 "due_at": "2026-11-24T21:10:00Z", "submitted": False, "missing": False},
                {"assignment_id": 79, "name": "Buckeye II", "course": "Corporate Finance",
                 "due_at": "2026-12-02T14:00:00Z", "submitted": False, "missing": False}]
        out = board.ingest_canvas(self.b, rows, NOW)
        self.assertEqual([(o["id"], o["change"]) for o in out], [("canvas-a77", "merged"), ("canvas-a79", "new")])
        self.assertNotIn(cal, self.b["items"])
        it = self.b["items"]["canvas-a77"]
        self.assertEqual((it["snooze_until"], it["project"]), ("2026-12-01T00:00:00Z", "acct"))
        self.assertEqual(self.b["projects"]["acct"]["item_ids"], ["canvas-a77"])
        self.assertIn("canvas-a77", self.b["meta"]["pinged"])
        # the next calendar check does not bring the copy back, and the add-on stays quiet
        self.assertEqual(board.ingest_calendar(self.b, ev, "canvas", self.cfg, NOW), [])
        self.assertEqual(board.ingest_canvas(self.b, rows, NOW), [])
        rows[0]["submitted"] = True
        self.assertEqual(board.ingest_canvas(self.b, rows, NOW)[0]["status"], "submitted")

    def test_addon_flags_missing_work(self):
        rows = [{"assignment_id": 5, "name": "BA6: Overfitting concept check quiz", "course": "BA",
                 "due_at": "2026-11-19T21:10:00Z", "submitted": False, "missing": True}]
        out = board.ingest_canvas(self.b, rows, NOW)
        self.assertTrue(out[0]["ping"])
        self.assertEqual(self.b["items"]["canvas-a5"]["next_action"], "CourseWorks marks this missing.")

    def test_jobs_sheet_new_roles_once_and_focus_pings(self):
        rows = [{"Link": "https://jobs/1", "Status": "Open", "Company": "Notion", "Job Title": "Product Manager, MBA"},
                {"Link": "https://jobs/2", "Status": "Open", "Company": "Notion", "Job Title": "Software Engineer"}]
        out = board.ingest_jobs(self.b, rows, self.cfg, NOW)
        self.assertEqual([o["ping"] for o in out], [True, False])
        self.assertEqual(board.ingest_jobs(self.b, rows, self.cfg, NOW), [])

    def test_triage_pings_once_per_change_and_respects_quiet_hours(self):
        board.upsert(self.b, {"id": "canvas-a1", "type": "assignment", "status": "upcoming", "title": "Case write-up",
                              "date": "2026-12-01T04:59:00Z", "area": "academic"}, NOW)
        t = board.triage(self.b, self.cfg, NOW)
        self.assertEqual([p["id"] for p in t["pings"]], ["canvas-a1"])
        self.assertTrue(t["brief_due"])
        board.done_check(self.b, self.cfg, NOW, ["canvas-a1"])
        self.assertEqual(board.triage(self.b, self.cfg, NOW)["pings"], [])
        night = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)  # midnight New York
        board.upsert(self.b, {"id": "task-y", "type": "task", "status": "open", "title": "Reply", "priority": "now"}, night)
        self.assertEqual(board.triage(self.b, self.cfg, night)["pings"], [])

    def test_gmail_cursor_moves_only_after_done_check(self):
        board.ingest_gmail(self.b, [{"kind": "ask", "subject": "Please reply by Friday", "thread_url": "u",
                                     "date": "2026-11-30T12:00:00Z"}], NOW)
        self.assertIsNone(self.b["meta"].get("gmail_after"))
        board.done_check(self.b, self.cfg, NOW)
        self.assertEqual(self.b["meta"]["gmail_after"], "2026-11-30T12:00:00Z")

    def test_user_snooze_survives_source_updates(self):
        board.upsert(self.b, {"id": "task-z", "type": "task", "status": "open", "title": "Form"}, NOW)
        self.b["items"]["task-z"]["snooze_until"] = "2026-12-05T00:00:00Z"
        board.upsert(self.b, {"id": "task-z", "title": "Form (updated)", "snooze_until": None}, NOW)
        self.assertEqual(self.b["items"]["task-z"]["snooze_until"], "2026-12-05T00:00:00Z")

    def test_steps_and_view(self):
        board.upsert(self.b, {"id": "job-a-pm", "type": "job", "status": "applied", "title": "PM", "org": "Acme",
                              "area": "recruiting"}, NOW)
        board.save_steps(self.b, {"headline": "Busy week", "projects": [
            {"title": "PM recruiting", "area": "recruiting", "next_step": "Prep", "item_ids": ["job-a-pm"]}]}, NOW, self.cfg)
        self.assertEqual(self.b["items"]["job-a-pm"]["project"], "pm-recruiting")
        self.assertIn("project=pm-recruiting", board.view(self.b)[0])
        self.assertIn("Busy week", board.render_html(self.b))

    def test_snapshot_keeps_open_items_and_safe_fields_only(self):
        board.upsert(self.b, {"id": "task-a", "type": "task", "status": "open", "title": "Reply to Priya",
                              "url": "javascript:alert(1)", "linked_threads": ["https://mail/9"]}, NOW)
        board.upsert(self.b, {"id": "task-b", "type": "task", "status": "done", "title": "Old"}, NOW)
        snap = board.snapshot(self.b, self.cfg, NOW)
        self.assertEqual([i["id"] for i in snap["items"]], ["task-a"])
        self.assertNotIn("url", snap["items"][0])
        self.assertNotIn("linked_threads", snap["items"][0])
        self.assertEqual(snap["timezone"], "America/New_York")

    def test_page_embeds_snapshot_without_breaking_out_of_script(self):
        board.upsert(self.b, {"id": "task-x", "type": "task", "status": "open", "title": "</script><b>hi"}, NOW)
        page = board.render_page(board.snapshot(self.b, self.cfg, NOW))
        self.assertNotIn("__SNAPSHOT__", page)
        self.assertEqual(page.count("</script>"), 2)
        start = page.index('type="application/json">') + len('type="application/json">')
        data = json.loads(page[start:page.index("</script>", start)])
        self.assertEqual(data["items"][0]["title"], "</script><b>hi")

    def test_apply_edits_from_page(self):
        board.upsert(self.b, {"id": "job-n-pm", "type": "job", "status": "applied", "title": "PM"}, NOW)
        board.upsert(self.b, {"id": "task-r", "type": "task", "status": "open", "title": "Form"}, NOW)
        rows = [{"doc_id": "e1", "version": 3, "data": {"item_id": "job-n-pm", "action": "drop"}},
                {"doc_id": "e2", "version": 1, "data": {"item_id": "task-r", "action": "snooze", "until": "2026-12-04T00:00:00Z"}},
                {"doc_id": "e3", "version": 1, "data": {"item_id": "task-r", "action": "rm -rf"}},
                {"doc_id": "e4", "version": 1, "data": {"item_id": "nope", "action": "done"}},
                {"doc_id": "e5", "version": 1, "data": {"item_id": "task-r", "action": "snooze"}}]
        out = board.apply_edits(self.b, rows, NOW)
        self.assertEqual(out["applied"], ["job-n-pm", "task-r"])
        self.assertEqual(self.b["items"]["job-n-pm"]["status"], "dropped")
        self.assertEqual(self.b["items"]["task-r"]["snooze_until"], "2026-12-04T00:00:00Z")
        self.assertEqual(self.b["items"]["task-r"]["status"], "open")
        self.assertEqual([d["doc_id"] for d in out["delete"]], ["e1", "e2", "e3", "e4", "e5"])
        self.assertEqual(board.snapshot(self.b, self.cfg, NOW)["items"][0].get("snooze_until"), "2026-12-04T00:00:00Z")

    def test_cli_set_page_url_and_synced_version_show_in_state(self):
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), *a], capture_output=True, text=True)
        self.assertEqual(run("set", self.d, "page_url=https://claude.ai/artifact/abc").returncode, 0)
        self.assertNotEqual(run("set", self.d, "page_url=https://evil.example/x").returncode, 0)
        self.assertEqual(run("synced", self.d, "4").returncode, 0)
        st = json.loads(run("state", self.d).stdout)
        self.assertEqual((st["page_url"], st["page_version"]), ("https://claude.ai/artifact/abc", 4))

    def test_reminders_follow_each_check_and_never_become_items(self):
        ev = board.reminder_events({"weekdays": ["08:00", "13:00", "18:00"], "weekends": ["10:00"]}, "https://claude.ai/artifact/x")
        self.assertEqual([(e["start"], e["recurrence"][0].split("BYDAY=")[1]) for e in ev],
                         [("08:30", "MO,TU,WE,TH,FR"), ("13:30", "MO,TU,WE,TH,FR"), ("18:30", "MO,TU,WE,TH,FR"), ("10:30", "SA,SU")])
        self.assertIn("https://claude.ai/artifact/x", ev[0]["description"])
        self.assertEqual(ev[0]["overrideReminders"], [{"method": "popup", "minutes": 0}])
        cal = [{"id": "r1", "summary": "MBA Board: take a look", "start": {"dateTime": "2026-12-01T13:30:00Z"}}]
        self.assertEqual(board.ingest_calendar(self.b, cal, "personal", self.cfg, NOW), [])


class CourseWorksServerTest(unittest.TestCase):
    def rpc(self, *msgs, env=None):
        p = subprocess.run([sys.executable, str(ROOT / "servers" / "courseworks_mcp.py")],
                           input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True,
                           env={"HOME": tempfile.gettempdir(), "CANVAS_TOKEN_FILE": "/nonexistent"}, timeout=20)
        return [json.loads(l) for l in p.stdout.splitlines()]

    def test_lists_tools_and_refuses_without_token(self):
        r = self.rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                     {"jsonrpc": "2.0", "method": "notifications/initialized"},
                     {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                     {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                      "params": {"name": "courseworks_assignments", "arguments": {}}})
        self.assertEqual(len(r), 3)
        self.assertEqual({t["name"] for t in r[1]["result"]["tools"]}, {"courseworks_assignments", "courseworks_read"})
        self.assertTrue(r[2]["result"]["isError"])
        self.assertIn("isn't connected", r[2]["result"]["content"][0]["text"])

    def test_allowlist_blocks_grades_and_other_hosts(self):
        sys.path.insert(0, str(ROOT / "servers"))
        import courseworks_mcp as cw
        with self.assertRaises(ValueError):
            cw.validate(cw.BASE + "/api/v1/courses/1/students")
        with self.assertRaises(ValueError):
            cw.validate("https://evil.example/api/v1/courses")
        with self.assertRaises(ValueError):
            cw.validate(cw.BASE + "/api/v1/courses/1/assignments?include[]=rubric")
        self.assertEqual(cw.scrub({"name": "PS", "grade": "A", "submission": {"score": 9, "submitted_at": "x"}}), {"name": "PS", "submission": {"submitted_at": "x"}})


if __name__ == "__main__":
    unittest.main()


def test_long_calendar_ids_do_not_collide(tmp_path):
    import board, json
    from datetime import datetime, timezone
    b = {"items": {}, "projects": {}, "meta": {}}
    now = datetime(2026, 11, 30, 18, tzinfo=timezone.utc)
    pre = "_60q30c1g60o30e1i60o4ac1g60rj8gpl88rj2c1h84s34h9g60s30c1g60o30c1g"
    evs = [{"id": pre + "aaa", "summary": "One", "start": {"dateTime": "2026-12-01T10:00:00-05:00"}},
           {"id": pre + "bbb", "summary": "Two", "start": {"dateTime": "2026-12-02T10:00:00-05:00"}}]
    board.ingest_calendar(b, evs, "school", {}, now)
    assert len([i for i in b["items"] if i.startswith("cal-")]) == 2


# ---- CourseWorks calendar link (canvas_feed_url), checked against the add-on's rows for the same day ----

FEED_NOW = datetime(2026, 12, 4, 21, 46, tzinfo=timezone.utc)
_CAL = "https://courseworks2.columbia.edu/calendar?include_contexts=course_%s&month=12&year=2026#assignment_%s"
_BA = " (DROMB6101_003_2026_3 - Business Analytics) [Business Analytics and AI (Besbes) FA2026]"
FEED_ROWS = [  # as read from the link in overlapping pieces: Problem Set 9 arrives twice
    ["event-assignment-1755967", "HCA [Corporate Finance (Half-Term) (Sorin Maruster) FA2026]", "20261207T140000Z", 254330, 1755967],
    ["event-assignment-1682678", "Lead 360: Final Action Plan Paper (Due Friday, December 4 at 9pm) [Lead: People, Teams, Organizations (Modupe Akinola) FA2026]", "20261205T020000Z", 254350, 1682678],
    ["event-assignment-override-140521", "BA10: Efficient frontier concept check quiz" + _BA, "20261208T211000Z", 254307, 1754879],
    ["event-assignment-1687049", "Problem Set 9 [Financial Accounting  (Syrena Shirley) FA2026]", "20261208", 254260, 1687049],
    ["event-assignment-1687049", "Problem Set 9 [Financial Accounting  (Syrena Shirley) FA2026]", "20261208", 254260, 1687049],
    ["event-assignment-1759435", "JCC In-Class Practice Exam [Corporate Finance (Half-Term) (Sorin Maruster) FA2026]", "20261209T230000Z", 254330, 1759435],
    ["event-assignment-1748786", "Measuring Effectiveness Concept Check Quiz [Marketing (Mohamed Hussein) FA2026]", "20261210T130000Z", 254370, 1748786],
    ["event-assignment-1748797", "Online Survey - Exam Questions [Marketing (Mohamed Hussein) FA2026]", "20261210T130000Z", 254370, 1748797],
    ["event-assignment-override-140525", "BA11: Evaluations concept check quiz" + _BA, "20261210T211000Z", 254307, 1754876],
    ["event-assignment-override-140485", "Homework 3" + _BA, "20261210T211000Z", 254307, 1754892],
    ["event-assignment-1760153", "MBA GEE Problem Set 5 [Global Economic Environment (Conor Walsh) FA2026]", "20261212T045800Z", 254286, 1760153],
    ["event-assignment-1752215", "Assignment #2 (Group Assignment) [Marketing (Mohamed Hussein) FA2026]", "20261211", 254370, 1752215],
    ["event-assignment-1752216", "Optional Extra Credit for Assignment #2 (Individual) [Marketing (Mohamed Hussein) FA2026]", "20261211", 254370, 1752216],
    ["event-assignment-1748788", "Final Exam - Fall 2026 (Remotely Proctored) [Marketing (Mohamed Hussein) FA2026]", "20261216T174500Z", 254370, 1748788],
    ["event-assignment-1754890", "Business Analytics Final Exam [Business Analytics and AI (Besbes) FA2026]", "20261217T180000Z", 254307, 1754890],
    ["event-calendar-event-999", "GEE12: Global Capital & Trade Flows II [Global Economic Environment (Conor Walsh) FA2026]", "20261209T140000Z", 254286, 0],
]
FEED_ROWS = [{"uid": u, "summary": s, "dtstart": d, "url": _CAL % (c, a)} for u, s, d, c, a in FEED_ROWS]
ADDON = {  # assignment id -> (name, due_at) from the CourseWorks add-on at the same moment
    1682678: ("Lead 360: Final Action Plan Paper (Due Friday, December 4 at 9pm)", "2026-12-05T02:00:00Z"),
    1755967: ("HCA", "2026-12-07T14:00:00Z"),
    1754879: ("BA10: Efficient frontier concept check quiz", "2026-12-08T21:10:00Z"),
    1687049: ("Problem Set 9", "2026-12-09T04:59:59Z"),
    1759435: ("JCC In-Class Practice Exam", "2026-12-09T23:00:00Z"),
    1748786: ("Measuring Effectiveness Concept Check Quiz", "2026-12-10T13:00:00Z"),
    1748797: ("Online Survey - Exam Questions", "2026-12-10T13:00:00Z"),
    1754876: ("BA11: Evaluations concept check quiz", "2026-12-10T21:10:00Z"),
    1754892: ("Homework 3", "2026-12-10T21:10:00Z"),
    1760153: ("MBA GEE Problem Set 5", "2026-12-12T04:58:00Z"),
    1752215: ("Assignment #2 (Group Assignment)", "2026-12-12T04:59:00Z"),
    1752216: ("Optional Extra Credit for Assignment #2 (Individual)", "2026-12-12T04:59:59Z"),
    1748788: ("Final Exam - Fall 2026 (Remotely Proctored)", "2026-12-16T17:45:00Z"),
    1754890: ("Business Analytics Final Exam", "2026-12-17T18:00:00Z"),
}


class FeedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        board.init(self.d)
        self.b = board.load(self.d)
        self.cfg = board.config(self.d)

    def tearDown(self):
        self.tmp.cleanup()

    def test_link_matches_the_addon_assignment_for_assignment(self):
        out = board.ingest_feed(self.b, FEED_ROWS, self.cfg, FEED_NOW)
        self.assertEqual(len(out), 14)  # the duplicate and the class session are dropped
        self.assertEqual({i for i in self.b["items"]}, {f"canvas-a{a}" for a in ADDON})
        for aid, (name, due) in ADDON.items():
            it = self.b["items"][f"canvas-a{aid}"]
            self.assertEqual(it["title"], name)  # course and section suffixes are cleaned off
            gap = abs((board._now(it["date"]) - board._now(due)).total_seconds())
            self.assertLess(gap, 60, name)  # date-only rows land at 11:59pm local, like the add-on
        lead = self.b["items"]["canvas-a1682678"]
        self.assertEqual(lead["org"], "Lead: People, Teams, Organizations (Modupe Akinola) FA2026")
        self.assertEqual(lead["url"], "https://courseworks2.columbia.edu/courses/254350/assignments/1682678")
        self.assertEqual(self.b["items"]["canvas-a1754890"]["type"], "event")  # exams are events
        self.assertEqual(board.ingest_feed(self.b, FEED_ROWS, self.cfg, FEED_NOW), [])  # a second read is quiet

    def test_link_and_addon_share_items_and_submitted_is_kept(self):
        rows = [{"assignment_id": a, "name": n, "course": "x", "due_at": d,
                 "html_url": "https://courseworks2.columbia.edu/courses/%s/assignments/%s" % (self._cid(a), a),
                 "submitted": a == 1687049, "missing": False} for a, (n, d) in ADDON.items()]
        for r in rows:  # the add-on reports the real course name
            r["course"] = self._course(r["assignment_id"])
        board.ingest_canvas(self.b, rows, FEED_NOW)
        self.assertEqual(board.ingest_feed(self.b, FEED_ROWS, self.cfg, FEED_NOW), [])  # nothing changes or doubles
        self.assertEqual(len(self.b["items"]), 14)
        self.assertEqual(self.b["items"]["canvas-a1687049"]["status"], "submitted")
        self.assertEqual(self.b["items"]["canvas-a1687049"]["date"], "2026-12-09T04:59:59Z")  # exact time kept

    def _cid(self, aid):
        for r in FEED_ROWS:
            if r["url"].endswith(f"#assignment_{aid}"):
                return r["url"].split("course_")[1].split("&")[0]

    def _course(self, aid):
        for r in FEED_ROWS:
            if r["url"].endswith(f"#assignment_{aid}"):
                return r["summary"].rsplit("[", 1)[1].rstrip("]")

    def test_google_calendar_copy_is_absorbed(self):
        ev = [{"id": "gcal1", "summary": "Problem Set 9 [Financial Accounting  (Syrena Shirley) FA2026]",
               "start": {"date": "2026-12-08"}, "end": {"date": "2026-12-09"}}]
        board.ingest_calendar(self.b, ev, "canvas", self.cfg, FEED_NOW)
        old = next(iter(self.b["items"]))
        self.b["items"][old]["notes"] = "started"
        out = board.ingest_feed(self.b, FEED_ROWS[3:4], self.cfg, FEED_NOW)
        self.assertEqual(out[0]["change"], "merged")
        self.assertEqual(list(self.b["items"]), ["canvas-a1687049"])
        self.assertEqual(self.b["items"]["canvas-a1687049"]["notes"], "started")

    def test_link_keeps_assignments_the_calendar_title_filter_drops(self):
        # "HCA" has no word like "case" or "assignment" in its name, so the Google Calendar path skips it
        ev = [{"id": "gcal2", "summary": "HCA [Corporate Finance (Half-Term) (Sorin Maruster) FA2026]",
               "start": {"dateTime": "2026-12-07T09:00:00-05:00"}, "end": {"dateTime": "2026-12-07T09:00:00-05:00"}}]
        self.assertEqual(board.ingest_calendar(self.b, ev, "canvas", self.cfg, FEED_NOW), [])
        self.assertEqual(board.ingest_feed(self.b, FEED_ROWS[:1], self.cfg, FEED_NOW)[0]["title"], "HCA")

    def test_grade_email_marks_the_assignment_submitted(self):
        board.ingest_feed(self.b, FEED_ROWS, self.cfg, FEED_NOW)
        sig = lambda subj: [{"kind": "graded", "subject": subj, "thread_url": "https://mail/g", "date": "2026-12-08T22:00:00Z"}]
        out = board.ingest_gmail(self.b, sig("Assignment Graded: BA10: Efficient frontier concept check quiz, Business Analytics and AI (Besbes) FA2026"), FEED_NOW)
        self.assertEqual((out[0]["id"], out[0]["status"], out[0]["ping"]), ("canvas-a1754879", "submitted", False))
        out = board.ingest_gmail(self.b, sig("Submission Posted: Problem Set 9, Financial Accounting  (Syrena Shirley) FA2026"), FEED_NOW)
        self.assertEqual(out[0]["id"], "canvas-a1687049")
        # "Assignment #2 (Group Assignment)" must not be taken for the extra-credit item, or the reverse
        out = board.ingest_gmail(self.b, sig("Assignment Graded: Optional Extra Credit for Assignment #2 (Individual), Marketing (Mohamed Hussein) FA2026"), FEED_NOW)
        self.assertEqual(out[0]["id"], "canvas-a1752216")
        self.assertEqual(self.b["items"]["canvas-a1752215"]["status"], "upcoming")
        # other courses, unknown assignments and announcements change nothing
        for subj in ("Assignment Graded: Problem Set 9, Some Other Course", "Assignment Graded: Tue Dec 1st 2026, 4pm, Business Analytics and AI (Besbes) FA2026",
                     "Review session today: Business Analytics and AI (Besbes) FA2026"):
            self.assertEqual(board.ingest_gmail(self.b, sig(subj), FEED_NOW), [])

    def test_set_accepts_only_a_calendar_feed_link(self):
        run = lambda v: subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), "set", self.d, "canvas_feed_url=" + v],
                                       capture_output=True, text=True)
        self.assertNotEqual(run("https://courseworks2.columbia.edu/courses/1").returncode, 0)
        self.assertEqual(run("https://courseworks2.columbia.edu/feeds/calendars/user_abc123.ics").returncode, 0)
        st = subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), "state", self.d], capture_output=True, text=True)
        self.assertTrue(json.loads(st.stdout)["canvas_feed_url"].endswith("user_abc123.ics"))

    def test_set_normalises_the_partiful_link_and_checks_outlook(self):
        run = lambda kv: subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), "set", self.d, kv], capture_output=True, text=True)
        self.assertEqual(run("partiful_feed_url=webcal://calendars.partiful.com/getCalendar?id=16dd510c-0000").returncode, 0)
        self.assertNotEqual(run("partiful_feed_url=https://partiful.com/e/abc").returncode, 0)
        self.assertNotEqual(run("outlook_feed_url=https://outlook.office.com/mail").returncode, 0)
        self.assertEqual(run("outlook_feed_url=https://outlook.office365.com/owa/calendar/a@gsb.columbia.edu/123/calendar.ics").returncode, 0)
        st = json.loads(subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), "state", self.d], capture_output=True, text=True).stdout)
        self.assertEqual(st["partiful_feed_url"], "https://calendars.partiful.com/getCalendar?id=16dd510c-0000")
        self.assertEqual(st["clubs"], {"starred": [], "member": []})

    def test_partiful_link_reuses_the_google_calendar_copy(self):
        gcal = [{"id": "_68pj6qa8elm50ripd5968u3bd1cmih2b", "summary": "Sunday Roast at Old Mates | Partiful",
                 "start": {"dateTime": "2026-12-06T12:30:00-05:00"}, "end": {"dateTime": "2026-12-06T14:30:00-05:00"}}]
        board.ingest_calendar(self.b, gcal, "partiful", self.cfg, FEED_NOW)
        rows = [{"uid": "233iHulPnYiRdxkhYiDK", "summary": "Sunday Roast at Old Mates | Partiful", "dtstart": "20261206T173000Z",
                 "dtend": "20261206T193000Z", "url": "https://partiful.com/e/233iHulPnYiRdxkhYiDK"},
                {"uid": "SnRIUjaqseLvMWuWKoBI", "summary": "FOLLIES FALL SHOW | Partiful", "dtstart": "20261205T010000Z", "dtend": None,
                 "url": "https://partiful.com/e/SnRIUjaqseLvMWuWKoBI"}]
        out = board.ingest_ical(self.b, rows + rows[:1], "partiful", self.cfg, FEED_NOW)
        items = self.b["items"]
        self.assertEqual(len(items), 2)  # the roast is not doubled, Follies is added once
        self.assertEqual(sorted(i["title"] for i in items.values()), ["FOLLIES FALL SHOW", "Sunday Roast at Old Mates"])
        self.assertTrue(all(i["id"].startswith("pf-") and i["status"] == "registered" for i in items.values()))
        self.assertEqual({o["change"] for o in out}, {"new", "changed"})
        self.assertEqual(board.ingest_ical(self.b, rows, "partiful", self.cfg, FEED_NOW), [])

    def test_outlook_link_reads_windows_time_zones_and_skips_repeats(self):
        rows = [{"uid": "A1", "summary": "Jaya/Darwie Case", "dtstart": "TZID=Eastern Standard Time:20261207T160000",
                 "dtend": "TZID=Eastern Standard Time:20261207T180000", "location": "", "rrule": False},
                {"uid": "A2", "summary": "BUEC6201B Global Economic Environment", "dtstart": "TZID=Eastern Standard Time:20261207T090000",
                 "dtend": "TZID=Eastern Standard Time:20261207T103000", "rrule": True},
                {"uid": "A3", "summary": "Old thing", "dtstart": "TZID=Eastern Standard Time:20261022T090000"},
                {"uid": "A4", "summary": "First round interview with Acme", "dtstart": "20261209", "rrule": False}]
        out = board.ingest_ical(self.b, rows, "outlook", self.cfg, FEED_NOW)
        self.assertEqual(sorted(o["title"] for o in out), ["First round interview with Acme", "Jaya/Darwie Case"])
        case = next(i for i in self.b["items"].values() if i["title"] == "Jaya/Darwie Case")
        self.assertEqual(board._now(case["date"]), datetime(2026, 12, 7, 21, 0, tzinfo=timezone.utc))  # 4pm New York
        self.assertEqual(case["source"], "outlook")
        self.assertTrue(next(o for o in out if "interview" in o["title"])["ping"])

    def test_jobs_accept_rows_read_from_the_public_sheet(self):
        rows = [{"Company": "Acme", "Job Title": "Product Manager Intern", "Location": "NYC", "Link": "https://acme.example/pm",
                 "First Seen": "2026-12-03", "Status": "Open", "Closed On": ""}]
        path = Path(self.d) / "jobs.json"
        path.write_text(json.dumps(rows))
        run = subprocess.run([sys.executable, str(ROOT / "scripts" / "board.py"), "ingest", self.d, "jobs", str(path)], capture_output=True, text=True)
        out = json.loads(run.stdout)
        self.assertEqual((out[0]["change"], out[0]["title"], out[0]["ping"]), ("new", "Acme: Product Manager Intern", True))
