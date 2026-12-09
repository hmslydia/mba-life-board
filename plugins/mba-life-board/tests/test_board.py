import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import board  # noqa: E402
import text_move  # noqa: E402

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


class TextMoveTest(unittest.TestCase):
    """Moving a board to the text number: the setup code, the QR code and the page."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        board.init(self.d)
        cfg_path = Path(self.d) / "config.json"
        raw = json.loads(cfg_path.read_text())
        raw["canvas_feed_url"] = "https://courseworks2.columbia.edu/feeds/calendars/user_abc.ics"
        raw["clubs"] = {"starred": ["AI Club"], "member": ["Wine Society", "AI Club"]}
        cfg_path.write_text(json.dumps(raw))
        b = board.load(self.d)

        def add(i, **kw):
            b["items"][i] = dict(id=i, updated_at="2026-11-30T12:00:00Z", **kw)
        add("due", type="assignment", status="upcoming", title="Homework 3",
            org="Marketing (Mohamed Hussein) FA2026", date="2026-12-03T21:10:00Z")
        add("stale", type="assignment", status="upcoming", title="Old quiz", date="2026-11-20T21:10:00Z")
        add("in", type="assignment", status="submitted", title="Problem Set 9", date="2026-12-02T04:59:00Z")
        add("old-in", type="assignment", status="submitted", title="Problem Set 1", date="2026-10-02T04:59:00Z")
        add("todo", type="task", status="open", title="Reply to Angela")
        add("job", type="job", status="interviewing", title="Summer Associate", org="BCG")
        add("seen", type="job", status="discovered", title="APM Intern", org="Google")
        add("party", type="event", status="registered", title="Holiday party", date="2026-12-05T23:00:00Z")
        board.save(self.d, b)
        self.b, self.cfg = board.load(self.d), board.config(self.d)

    def tearDown(self):
        self.tmp.cleanup()

    def test_code_carries_what_matters_and_round_trips(self):
        code, carried, left_out = board.text_move.build(board.text_move.gather(self.b, self.cfg, NOW))
        obj = board.text_move.unpack(code)
        self.assertTrue(code.startswith("mb1."))
        self.assertRegex(code, r"^mb1\.[A-Za-z0-9_-]+$")  # survives a text message and a URL unchanged
        self.assertEqual(obj["c"], "https://courseworks2.columbia.edu/feeds/calendars/user_abc.ics")
        self.assertEqual(obj["k"], ["AI Club", "Wine Society"])  # starred first, no repeats
        self.assertEqual(obj["s"], 1)
        self.assertEqual(obj["a"], ["BCG: Summer Associate"])  # roles only seen on the job list stay behind
        self.assertEqual(obj["i"], [["a", "Homework 3", "2026-12-03T21:10Z", "Marketing"], ["t", "Reply to Angela", "", ""]])
        self.assertEqual(obj["d"], ["Problem Set 9"])  # handed in and not yet due; long-past work is left out
        self.assertNotIn("z", obj)  # New York is the server's default
        self.assertEqual(left_out, [])
        self.assertEqual(carried["open_items"], 2)

    def test_code_names_sites_already_in_google_calendar(self):
        cfg = dict(self.cfg, calendars={"canvas": "x@import.calendar.google.com", "partiful": "y@import.calendar.google.com"},
                   canvas_feed_url="https://courseworks2.columbia.edu/feeds/calendars/user_abc.ics", partiful_feed_url=None)
        obj = board.text_move.unpack(board.text_move.build(board.text_move.gather(self.b, cfg, NOW))[0])
        self.assertEqual(obj["gc"], ["partiful"])  # CourseWorks has its own link already, so only Partiful is named
        cfg["calendars"] = {}
        self.assertNotIn("gc", board.text_move.unpack(board.text_move.build(board.text_move.gather(self.b, cfg, NOW))[0]))

    def test_a_long_board_drops_the_least_useful_parts_first(self):
        g = board.text_move.gather(self.b, self.cfg, NOW)
        g["member"] = [f"A club with quite a long name, number {i}" for i in range(60)]
        code, carried, left_out = board.text_move.build(g, max_code=400)
        self.assertLessEqual(len(code), 400)
        self.assertEqual(left_out[0], "clubs you haven't starred")
        self.assertEqual(carried["open_items"], 2)  # deadlines are the last thing to go
        self.assertIn("c", board.text_move.unpack(code))  # links are never dropped

    def test_qr_code_has_the_right_shape(self):
        m = board.text_move.qr_matrix(b"sms:+16195550123?&body=hello")
        size = len(m)
        self.assertEqual(size, 25)  # version 2
        self.assertTrue(all(len(row) == size for row in m))
        finder = [[max(abs(x - 3), abs(y - 3)) not in (2, 4) for x in range(7)] for y in range(7)]
        for ox, oy in ((0, 0), (size - 7, 0), (0, size - 7)):
            self.assertEqual([row[ox:ox + 7] for row in m[oy:oy + 7]], finder)
        self.assertTrue(m[size - 8][8])  # the fixed dark module
        with self.assertRaises(ValueError):
            board.text_move.qr_matrix(b"x" * 3000)

    def test_text_command_writes_the_page_without_printing_the_code(self):
        out = io.StringIO()
        old, sys.stdout = sys.stdout, out
        try:
            board.main(["text", self.d, "--now", "2026-11-30T15:00:00Z"])
        finally:
            sys.stdout = old
        printed = out.getvalue()
        page = (Path(self.d) / "move-to-text.html").read_text()
        code = board.text_move.build(board.text_move.gather(self.b, self.cfg, NOW))[0]
        self.assertIn(code, page)
        self.assertNotIn(code, printed)
        self.assertNotIn("user_abc", printed)
        self.assertIn("sms:+16193403237?&amp;body=Setup%20my%20MBA%20Board%20mb1.", page)
        self.assertNotIn("__", page.split("<svg")[0] + page.split("</svg>")[1])
        self.assertIn("+1 (619) 340-3237", json.loads(printed)["number"])

    def test_offer_is_made_once_with_a_brief_and_never_after_moving(self):
        self.assertTrue(board.triage(self.b, self.cfg, NOW)["text_offer"])
        board.main(["text-offered", self.d])
        self.assertFalse(board.triage(board.load(self.d), self.cfg, NOW)["text_offer"])
        fresh = tempfile.TemporaryDirectory()
        board.init(fresh.name)
        board.main(["text", fresh.name])
        board.main(["text-done", fresh.name])
        self.assertFalse((Path(fresh.name) / "move-to-text.html").exists())
        self.assertTrue(board.config(fresh.name)["text_moved_at"])
        self.assertFalse(board.triage(board.load(fresh.name), board.config(fresh.name), NOW)["text_offer"])
        fresh.cleanup()

    def test_claude_details_travel_in_the_code(self):
        claude = {"trig": "trig_0123456789abcdef", "reply_hash": "ab" * 32, "name": "Ana"}
        g = text_move.gather(board.load(self.d), board.config(self.d), board._now())
        code, carried, _ = text_move.build(g, claude=claude)
        obj = text_move.unpack(code)
        self.assertEqual((obj["t"], obj["r"], obj["n"]), ("trig_0123456789abcdef", "ab" * 32, "Ana"))
        self.assertTrue(carried["claude"])
        code2, carried2, _ = text_move.build(g, claude={"trig": "", "reply_hash": "ab" * 32})
        self.assertNotIn("t", text_move.unpack(code2))
        page = text_move.render(board.TEXT_TEMPLATE.read_text(), "+16195550123", code, carried)
        self.assertIn('data-needs="1"', page)
        self.assertIn('data-number="+16195550123"', page)
        self.assertIsNone(re.search(r"__[A-Z_]{3,}__", page))
        self.assertIn('data-needs=""', text_move.render(board.TEXT_TEMPLATE.read_text(), "+16195550123", code2, carried2))
        long = dict(g, dated=[["a", "x" * 60, "2026-12-10T00:00:00Z", "c"]] * 60)
        with_task, _, _ = text_move.build(long, claude=claude)
        self.assertLessEqual(len(with_task), text_move.MAX_CODE - text_move.TOKEN_ROOM)
        self.assertFalse(carried2["claude"])

    def test_claude_task_command_keeps_the_key_out_of_its_output(self):
        import hashlib, io, contextlib
        # Without a notes link yet, the task is told to find the page by its title.
        early = io.StringIO()
        with contextlib.redirect_stdout(early):
            board.main(["claude-task", self.d, "Ana"])
        early_prompt = Path(json.loads(early.getvalue())["instructions_file"]).read_text()
        self.assertIn('by its exact title "MBA Board notes"', early_prompt)
        self.assertNotIn("__", early_prompt)
        with self.assertRaises(SystemExit):
            board.main(["set", self.d, "notes_url=https://example.com/artifact/abcdefgh"])
        with contextlib.redirect_stdout(io.StringIO()):
            board.main(["set", self.d, "notes_url=https://claude.ai/artifact/DsvKRJGdjEf4NDnXCNi6Qr?org=1"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            board.main(["claude-task", self.d, "Ana"])
        out = json.loads(buf.getvalue())
        prompt = Path(out["instructions_file"]).read_text()
        self.assertNotIn("__", prompt)
        self.assertIn("Ana", prompt)
        self.assertIn("https://claude.ai/artifact/DsvKRJGdjEf4NDnXCNi6Qr ", prompt)
        # Replies, attachments and follow-ups go through the Hulk connector, never the shell.
        for tool in ("send_reply", "get_attachment", "set_followup", "setup_browser"):
            self.assertIn(tool, prompt)
        self.assertNotIn("curl", prompt.replace("Never use curl", ""))
        self.assertIn("(none listed)", prompt)
        self.assertIn("hulk", out["connectors"])
        self.assertFalse(out["update"])
        key = re.search(r"is exactly: ([0-9a-f]{64})\n", prompt).group(1)
        self.assertNotIn(key, buf.getvalue())
        saved = json.loads((Path(self.d) / "config.json").read_text())["claude"]
        self.assertEqual(saved["reply_hash"], hashlib.sha256(f"reply:{key}".encode()).hexdigest())
        self.assertNotIn("token_page", out)
        self.assertNotIn(key, json.dumps(saved))
        with contextlib.redirect_stdout(io.StringIO()):
            board.main(["claude-task-id", self.d, "trig_0123456789abcdef"])

        # An update reuses the key found in the task's current instructions, keeps the task id, and removes the saved copy.
        old = Path(self.d) / "old-instructions.txt"
        old.write_text(prompt.replace("STEP 0", "an older wording"))
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            board.main(["claude-task", self.d, "--from-old", str(old)])
        out2 = json.loads(buf2.getvalue())
        self.assertTrue(out2["update"])
        self.assertNotIn(key, buf2.getvalue())
        self.assertFalse(old.exists())
        again = Path(out2["instructions_file"]).read_text()
        self.assertIn(key, again)
        self.assertIn("Ana", again)  # the name is remembered
        saved2 = json.loads((Path(self.d) / "config.json").read_text())["claude"]
        self.assertEqual((saved2["reply_hash"], saved2["trig"]), (saved["reply_hash"], "trig_0123456789abcdef"))
        # A file holding some other key is refused.
        old.write_text("key is exactly: " + "ab" * 32)
        with self.assertRaises(SystemExit):
            board.main(["claude-task", self.d, "--from-old", str(old)])

        with contextlib.redirect_stdout(io.StringIO()):
            board.main(["text-done", self.d])
        self.assertFalse(Path(out["instructions_file"]).exists())

    def test_pair_page_carries_the_code_but_never_prints_it(self):
        import io, contextlib
        with self.assertRaises(SystemExit):  # the texting task comes first
            board.main(["pair-page", self.d])
        with contextlib.redirect_stdout(io.StringIO()):
            board.main(["set", self.d, "notes_url=https://claude.ai/artifact/DsvKRJGdjEf4NDnXCNi6Qr"])
            board.main(["claude-task", self.d, "Ana"])
            board.main(["claude-task-id", self.d, "trig_0123456789abcdef"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            board.main(["pair-page", self.d, "--now", "2026-11-30T15:00:00Z"])
        out = json.loads(buf.getvalue())
        page = Path(out["path"]).read_text()
        setup = json.loads(re.search(r'<script type="application/json" id="setup">(.*?)</script>', page, re.S).group(1))
        obj = board.text_move.unpack(setup["code"])
        self.assertEqual((obj["t"], obj["n"]), ("trig_0123456789abcdef", "Ana"))
        self.assertEqual(setup["server"], "hulk")
        self.assertNotIn(setup["code"], buf.getvalue())
        self.assertIsNone(re.search(r"__[A-Z_]{3,}__", page))
        self.assertNotIn("sk-ant-oat01-A", page)  # no token is ever in the page file
        self.assertEqual(out["declare"], {"mcp": {"servers": [{"server": "hulk", "tools": ["start_text_setup", "setup_links"]}]}})
        self.assertIn('callTool(SERVER, "start_text_setup"', page)
        self.assertEqual(setup["task"], "trig_0123456789abcdef")  # the page links to the task and passes it to Hulk
        self.assertIn('"https://claude.ai/code/routines/" + setup.task', page)

    def test_notes_page_is_written_empty_with_its_two_lists(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            board.main(["notes-page", self.d])
        out = json.loads(buf.getvalue())
        page = Path(out["path"]).read_text()
        self.assertEqual(out["title"], "MBA Board notes")
        self.assertIn("<!-- NEW NOTES GO ABOVE THIS LINE -->", page)
        self.assertIn("<!-- NEW DOCUMENTS GO ABOVE THIS LINE -->", page)
        self.assertNotIn("<li>", page)
        prompt = (Path(board.__file__).resolve().parent.parent / "page" / "claude-task-prompt.txt").read_text()
        for marker in ("<!-- NEW NOTES GO ABOVE THIS LINE -->", "<!-- NEW DOCUMENTS GO ABOVE THIS LINE -->"):
            self.assertIn(marker, prompt)  # the task's instructions and the page agree on where lines go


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

    def test_due_soon_lists_unsubmitted_graded_work_first_until_it_is_submitted(self):
        board.ingest_feed(self.b, FEED_ROWS, self.cfg, FEED_NOW)  # 4:46pm New York on Dec 4
        self.b["items"]["job-x"] = {"id": "job-x", "type": "job", "status": "interviewing", "priority": "now",
                                    "title": "PM Intern", "org": "Acme", "area": "recruiting", "sig": "s"}
        tri = board.triage(self.b, self.cfg, FEED_NOW)
        self.assertEqual([d["id"] for d in tri["due_soon"]], ["canvas-a1682678"])  # the Lead paper, due 9pm
        self.assertEqual(tri["due_soon"][0]["hours_left"], 4.2)
        self.assertEqual(tri["pings"][0]["id"], "canvas-a1682678")  # ahead of recruiting
        board.done_check(self.b, self.cfg, FEED_NOW, [p["id"] for p in tri["pings"]])
        again = board.triage(self.b, self.cfg, FEED_NOW)
        self.assertEqual(again["pings"], [])  # already pinged...
        self.assertEqual(len(again["due_soon"]), 1)  # ...but still listed until the student answers
        self.b["items"]["canvas-a1682678"]["status"] = "submitted"
        self.assertEqual(board.triage(self.b, self.cfg, FEED_NOW)["due_soon"], [])
