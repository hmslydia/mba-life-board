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
