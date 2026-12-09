#!/usr/bin/env python3
"""The board: a local JSON store plus the deterministic half of every check.

The model never reads the whole board or a whole source. It hands raw source data
to `ingest`, which normalizes it, compares it with what is already on the board,
saves the result, and prints only what is new or changed. `triage` decides what to
ping. `view` prints a compact one-line-per-item summary for the daily next steps.

  board.py init   <dir>                          create <dir>/board.json and config.json
  board.py state  <dir>                          cursors the check needs (gmail_after, ...)
  board.py ingest <dir> gmail    <signals.json>  signals the model pulled from Gmail
  board.py ingest <dir> calendar <events.json> --source personal|partiful|campusgroups|canvas (or any extra calendar name, e.g. school)
  board.py ingest <dir> jobs     <sheet.csv|rows.json>  the job sheet as CSV, or rows read from its public link
  board.py ingest <dir> canvas   <rows.json>     CourseWorks add-on rows (submission status)
  board.py ingest <dir> feed     <rows.json>     assignments read from the CourseWorks calendar link (canvas_feed_url)
  board.py ingest <dir> ical     <rows.json> --source partiful|outlook   events read from a Partiful or Outlook calendar link
  board.py triage <dir> [--now ISO]              pings due now + whether the daily brief is due
  board.py done-check <dir> [--now ISO]          record that a check finished (moves cursors)
  board.py view   <dir> [--all]                  compact lines for the daily next steps
  board.py steps  <dir> <steps.json>             save projects + one next step each
  board.py update <dir> <id> key=value ...       chat actions: status=applied, snooze_until=...
  board.py html   <dir>                          write <dir>/board.html (open in a browser)
  board.py snapshot <dir>                        write <dir>/tmp/snapshot.json, the page's board/current doc
  board.py page   <dir>                          write <dir>/board-page.html with the snapshot built in
  board.py apply-edits <dir> <edits.json>        apply Done/Snooze presses saved by the page
  board.py synced <dir> <version>                record the page's board/current version after a write
  board.py reminders <dir> [--times JSON]        calendar reminder events to create, 30 min after each check
  board.py set    <dir> key=value ...            change config.json (page_url=..., canvas_feed_url=..., partiful_feed_url=..., outlook_feed_url=...)
  board.py text   <dir>                          write <dir>/move-to-text.html: the page that moves this board to the text number
  board.py notes-page <dir>                      write <dir>/notes-page.html: the empty notes page the text assistant keeps
                                                 facts, photos and documents in (publish it, then set notes_url=...)
  board.py claude-task <dir> [first name] [--from-old FILE]
                                                 prepare the student's own Claude task: writes its instructions to a file
                                                 and prints what to fill in (never the reply key). --from-old reuses the key
                                                 found in a saved copy of the task's current instructions (an update, no new setup text)
  board.py claude-task-id <dir> <trig_...>       record the task's id once it has been created
  board.py text-offered <dir>                    record that the move to text was offered (it is offered once)
  board.py text-done <dir>                       record that the student moved to text, and remove the page file

Python 3 standard library only. Times are stored as ISO 8601 with offsets.
"""
import csv
import hashlib
import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import match_jobs  # noqa: E402
import text_move  # noqa: E402

TRACKS = {
    "job": ["discovered", "interested", "applied", "assessment", "interviewing", "offer", "rejected", "dropped"],
    "event": ["suggested", "interested", "registered", "attended", "skipped"],
    "assignment": ["upcoming", "in_progress", "submitted", "done"],
    "task": ["open", "done", "dismissed"],
}
DONE = {"offer", "rejected", "dropped", "attended", "skipped", "submitted", "done", "dismissed"}
GMAIL_KIND = {  # signal kind -> (item type, status, ping?)
    "applied": ("job", "applied", False),
    "assessment": ("job", "assessment", True),
    "interview": ("job", "interviewing", True),
    "rejected": ("job", "rejected", False),
    "offer": ("job", "offer", True),
    "event_registered": ("event", "registered", False),
    "ask": ("task", "open", True),
    "graded": ("assignment", "submitted", False),  # a CourseWorks grade email: the work was handed in
}
DEFAULT_CONFIG = {
    "timezone": "America/New_York",
    "quiet_hours": [23, 7],
    "brief_hour": 8,
    "job_focus": {"ping": ["product manag", "strateg"], "skip": ["software engineer"]},
    "calendars": {"personal": "", "partiful": "", "campusgroups": "", "canvas": ""},
    "job_sheet_id": "",
    "canvas_feed_url": "",  # the student's CourseWorks calendar link (.ics); read directly, no Google Calendar needed
    "partiful_feed_url": "",  # the student's Partiful calendar-sync link (iCalendar), read directly
    "outlook_feed_url": "",  # the student's published Outlook calendar link (.ics), read directly
    "clubs": {"starred": [], "member": []},  # CampusGroups groups, as named on the student's My Groups page
    # Shared sheets every board reads (anyone with the link can view). The student is never asked about them.
    "job_sheet_url": "https://docs.google.com/spreadsheets/d/1ZIOzzjr2iIL5C5qSq-cqGNYnaG8EbO7Zfvwgt2i53JQ/gviz/tq?tqx=out:csv&gid=472716796",
    "events_sheet_url": "https://docs.google.com/spreadsheets/d/1hDAb8mul_iaaeEPKgnLELsy9M-WP-IxkboJnb4C5x94/gviz/tq?tqx=out:csv&gid=110537614",
    "page_url": "",
    "interests": ["AI", "tech", "product", "VC", "recruiting"],
    # The board's text number. A student who moves there texts it instead of opening Claude. Empty turns the offer off.
    "text_number": "+16193403237",
    "text_moved_at": "",  # set once the student has moved to the text number
    "text_server": "https://aoeyfqryydxycqlmwbhd.supabase.co/functions/v1",  # where the text number's server lives
    "notes_url": "",  # the student's private "MBA Board notes" artifact, kept up by their text assistant
}
TEXT_TEMPLATE = Path(__file__).resolve().parent.parent / "page" / "text-page.html"
PAIR_TEMPLATE = Path(__file__).resolve().parent.parent / "page" / "pair-page.html"
HULK_SERVER = "hulk"  # the Hulk connector's name in .mcp.json, as the page addresses it
PAIR_MAX_CODE = 5800  # the code goes to the board through Hulk, not a QR code, so it can be much longer
TEXT_PAGE = "move-to-text.html"
CLAUDE_PROMPT_TEMPLATE = Path(__file__).resolve().parent.parent / "page" / "claude-task-prompt.txt"
CLAUDE_PROMPT = "claude-task-prompt.txt"
CLAUDE_TASK_NAME = "MBA Board text reply"
NOTES_TEMPLATE = Path(__file__).resolve().parent.parent / "page" / "notes-page.html"
NOTES_PAGE = "notes-page.html"
NOTES_TITLE = "MBA Board notes"
NOTES_URL_RE = r"https://claude\.ai/(?:code/)?artifact/[A-Za-z0-9_-]{8,80}"
# Installed once into the task's cloud environment and cached there, so iPhone photos (HEIC) open without a wait.
CLAUDE_SETUP_SCRIPT = "#!/bin/bash\npip install -q pillow-heif || pip install -q --break-system-packages pillow-heif || true\n"
REMINDER_TITLE = "MBA Board:"  # prefix of the calendar reminders setup creates; never a board item
REMINDER_LAG_MIN = 30  # reminders go off this long after each scheduled check


def reminder_events(times, page_url=None, lag=REMINDER_LAG_MIN):
    """times: {"weekdays": ["08:00", "13:00", "18:00"], "weekends": ["10:00"]} (the check schedule).
    Returns Google Calendar create_event inputs: one weekly-recurring 5-minute event per check time,
    `lag` minutes after it, free time, with a pop-up at its start."""
    days = {"weekdays": "MO,TU,WE,TH,FR", "weekends": "SA,SU"}
    out = []
    for group, hhmms in times.items():
        for hhmm in hhmms:
            h, m = (int(x) for x in hhmm.split(":"))
            t = h * 60 + m + lag
            start, end = f"{t // 60:02d}:{t % 60:02d}", f"{(t + 5) // 60:02d}:{(t + 5) % 60:02d}"
            desc = "Your board just updated. " + (f"Open it: {page_url}" if page_url else
                                                   "Say \"show my board\" in your MBA Board project.")
            out.append({"summary": f"{REMINDER_TITLE} take a look", "description": desc,
                        "start": start, "end": end, "recurrence": [f"RRULE:FREQ=WEEKLY;BYDAY={days[group]}"],
                        "availability": "AVAILABILITY_FREE", "overrideReminders": [{"method": "popup", "minutes": 0}]})
    return out


INTERVIEW = re.compile(r"interview|\bscreen\b|1st round|first round|superday|recruiter", re.I)


# ---------- storage ----------

def _now(s=None):
    if s:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)  # all-day dates carry no offset
    return datetime.now(timezone.utc)


def _iso(d):
    return d.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _tz(cfg):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(cfg.get("timezone") or "America/New_York")
    except Exception:
        return timezone(timedelta(hours=-5))


def load(d):
    p = Path(d) / "board.json"
    if not p.exists():
        raise SystemExit(f"No board at {p}. Run: board.py init {d}")
    return json.loads(p.read_text())


def save(d, b):
    p = Path(d) / "board.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(b, indent=1, sort_keys=True))
    os.replace(tmp, p)


def config(d):
    p = Path(d) / "config.json"
    cfg = dict(DEFAULT_CONFIG)
    if p.exists():
        cfg.update(json.loads(p.read_text()))
    return cfg


def init(d):
    Path(d).mkdir(parents=True, exist_ok=True)
    if not (Path(d) / "config.json").exists():
        (Path(d) / "config.json").write_text(json.dumps(DEFAULT_CONFIG, indent=1))
    if not (Path(d) / "board.json").exists():
        save(d, {"items": {}, "projects": {}, "meta": {"jobs_seen": [], "pinged": {}}})
    return {"ok": True, "board": str(Path(d) / "board.json"), "config": str(Path(d) / "config.json")}


# ---------- upsert with forward-only status ----------

def _rank(item):
    track = TRACKS.get(item.get("type"), [])
    return track.index(item["status"]) if item.get("status") in track else -1


SIG_KEYS = ("title", "date", "end", "status", "next_action", "url", "org")


def _sig(item):
    return hashlib.sha1(json.dumps({k: item.get(k) for k in SIG_KEYS}, sort_keys=True).encode()).hexdigest()[:12]


def upsert(b, new, now, by="agent", note=None):
    """Merge `new` into the board. Returns ("new"|"changed"|None, item).

    Status only moves forward automatically; going backward needs the user (update).
    Fields the user set (snooze_until, handled_at, notes) are never overwritten.
    """
    items = b["items"]
    old = items.get(new["id"])
    if not old:
        item = dict(new, created_at=_iso(now), updated_at=_iso(now), history=[])
        item["history"].append({"at": _iso(now), "from": None, "to": item.get("status"), "by": by, "note": note})
        item["sig"] = _sig(item)
        items[item["id"]] = item
        return "new", item
    item = dict(old)
    for k, v in new.items():
        if k in ("status",) or v in (None, "", []):
            continue
        if k in ("snooze_until", "handled_at", "notes"):
            continue
        if k == "linked_threads":
            seen = {t.get("url") for t in item.get("linked_threads", [])}
            item["linked_threads"] = item.get("linked_threads", []) + [t for t in v if t.get("url") not in seen]
            continue
        item[k] = v
    if new.get("status") and new["status"] != old.get("status"):
        cand = dict(item, status=new["status"])
        if _rank(cand) > _rank(old):
            item["status"] = new["status"]
            item.setdefault("history", []).append(
                {"at": _iso(now), "from": old.get("status"), "to": new["status"], "by": by, "note": note})
            item["history"] = item["history"][-30:]
    sig = _sig(item)
    if sig == old.get("sig"):
        return None, old
    item["sig"], item["updated_at"] = sig, _iso(now)
    items[item["id"]] = item
    return "changed", item


def _slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:n].strip("-") or "x"


def _event_id(b, prefix, raw, title):
    """Stable item id for a calendar event. Imported calendars (school, CampusGroups, Gmail-made
    events) use long ids that share a 40-character prefix, so a plain slug collides and every event
    overwrites the last. Long ids get a hash suffix; an item already stored under the old short id
    for this same event keeps it."""
    raw = raw or title
    full = re.sub(r"[^a-z0-9]+", "-", (raw or "").lower()).strip("-")
    if len(full) <= 40:
        return prefix + _slug(raw)
    old = prefix + _slug(raw)
    if (b.get("items") or {}).get(old, {}).get("source_id") == raw:
        return old
    return prefix + full[:31].strip("-") + "-" + hashlib.sha1(raw.encode()).hexdigest()[:8]


# ---------- sources ----------

def ingest_gmail(b, signals, now):
    """Signals are what the check's model pulled out of Gmail search results, one per email:
    {kind, company?, title, req_id?, thread_url, subject, date, when?, deadline?, text?, area?}
    """
    out = []
    jobs = [i for i in b["items"].values() if i.get("type") == "job"]
    newest = b["meta"].get("gmail_after")
    for s in signals:
        kind = s.get("kind")
        if kind not in GMAIL_KIND:
            continue
        typ, status, ping = GMAIL_KIND[kind]
        thread = {"subject": s.get("subject"), "url": s.get("thread_url"), "date": s.get("date")}
        if s.get("date") and (not newest or s["date"] > newest):
            newest = s["date"]
        if kind == "graded":
            it = _graded_item(b, s.get("subject"))
            if it and it.get("status") not in DONE:
                what, item = upsert(b, {"id": it["id"], "status": "submitted",
                                        "linked_threads": [thread] if thread["url"] else []},
                                    now, note=f"gmail: {s.get('subject')}")
                if what:
                    out.append({"change": what, "id": item["id"], "title": item.get("title"),
                                "status": item.get("status"), "ping": False})
            continue
        base = {"status": status, "type": typ, "linked_threads": [thread] if thread["url"] else [],
                "source": "gmail", "priority": "now" if ping else "digest"}
        if typ == "job":
            res = match_jobs.match({"company": s.get("company"), "title": s.get("title"),
                                    "req_id": s.get("req_id"), "url": s.get("posting_url"),
                                    "text": " ".join(filter(None, [s.get("subject"), s.get("text")]))}, jobs)
            if res["ambiguous"]:
                iid = res["ambiguous"][0]
                base.update(id=iid, needs_me=True, next_action=f"Which {s.get('company')} role is this about?")
                base.pop("status")
            else:
                iid = res["match"] or res["new_id"]
                base.update(id=iid, org=s.get("company"), area="recruiting", req_id=res["req_id"])
                if not res["match"]:
                    base["title"] = s.get("title") or f"{s.get('company')} role"
        elif typ == "event":
            iid = "gm-" + _slug(f"{s.get('title')}-{(s.get('when') or '')[:10]}")
            base.update(id=iid, title=s.get("title"), org=s.get("company"), area=s.get("area") or "social",
                        date=s.get("when"), date_kind="start")
        else:
            iid = "task-" + _slug(s.get("subject") or s.get("title"))
            base.update(id=iid, title=s.get("title") or s.get("subject"), area=s.get("area") or "other",
                        needs_me=True, next_action=s.get("next_action"), date=s.get("deadline"),
                        date_kind="deadline" if s.get("deadline") else None)
        if kind == "interview" and s.get("when"):
            base["next_action"] = f"Interview {s['when']}"
        if kind == "assessment" and s.get("deadline"):
            base.update(next_action=f"Assessment due {s['deadline']}", date=s["deadline"], date_kind="deadline")
        what, item = upsert(b, base, now, note=f"gmail: {s.get('subject')}")
        if what:
            out.append({"change": what, "id": item["id"], "title": item.get("title"), "status": item.get("status"),
                        "ping": ping})
            if item.get("type") == "job" and what == "new":
                jobs.append(item)
    if newest:
        b["meta"]["gmail_after_pending"] = newest
    return out


def _event_time(e, key):
    v = (e.get(key) or {})
    return v.get("dateTime") or (v.get("date") and v["date"] + "T00:00:00"), "date" in v and "dateTime" not in v


EXAM = re.compile(r"\bexam\b", re.I)
_SECTION = re.compile(r"\s*\([^()]*_[^()]*\)\s*$")  # "(ACCTB6001_003_2026_3 - Financial Accounting)"


def _norm(s, title=False):
    s = _SECTION.sub("", s or "") if title else (s or "")
    return re.sub(r"\s+", " ", s).strip().lower()


def _from_addon(it):
    return it.get("source") == "canvas" and it.get("id") == "canvas-a" + str(it.get("source_id"))


def _canvas_twin(b, title, org, date, addon):
    """The same CourseWorks item from the other source (add-on if `addon`, else calendar feed), if any.

    The calendar feed and the add-on name the same assignment differently, so match on
    title, course and a due time within 36 hours."""
    try:
        due = _now(date)
    except (TypeError, ValueError, AttributeError):
        return None
    for it in b["items"].values():
        if not str(it.get("id", "")).startswith("canvas-") or _from_addon(it) != addon:
            continue
        if _norm(it.get("title"), True) != _norm(title, True):
            continue
        if org and it.get("org") and _norm(org) != _norm(it["org"]):
            continue
        try:
            if abs(_now(it["date"]) - due) <= timedelta(hours=36):
                return it
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return None


GRADED_SUBJECT = re.compile(r"^\s*(?:assignment graded|submission posted)\s*:\s*(.+)$", re.I)


def _graded_item(b, subject):
    """The open CourseWorks assignment a grade email is about, or None.

    CourseWorks subjects read "Assignment Graded: <assignment>, <course>". Assignment names can
    hold commas, so match the board's own titles against the start of the subject, longest first."""
    m = GRADED_SUBJECT.match(subject or "")
    if not m:
        return None
    rest = _norm(m.group(1))
    best = None
    for it in b["items"].values():
        if not str(it.get("id", "")).startswith("canvas-") or it.get("type") != "assignment":
            continue
        for title in {_norm(it.get("title")), _norm(it.get("title"), True)}:
            if not title or not rest.startswith(title + ","):
                continue
            if it.get("org") and _norm(it["org"]) not in rest:
                continue
            if not best or len(title) > best[0]:
                best = (len(title), it)
    return best[1] if best else None


def _absorb_twin(b, twin, item, keep_ping=True):
    """Drop the calendar copy of an assignment once the same assignment is stored under its
    CourseWorks id, and point projects and ping memory at the kept item."""
    del b["items"][twin["id"]]
    for p in b.get("projects", {}).values():
        if twin["id"] in p.get("item_ids", []):
            p["item_ids"] = [item["id"] if i == twin["id"] else i for i in p["item_ids"]]
    pinged = b["meta"].setdefault("pinged", {})
    if pinged.pop(twin["id"], None) and keep_ping:
        pinged[item["id"]] = item.get("sig")  # already told the student about it


_FEED_COURSE = re.compile(r"\s*\[([^\]]+)\]\s*$")
_FEED_AID = re.compile(r"#assignment_(\d+)")
_FEED_UID_AID = re.compile(r"^event-assignment-(\d+)$")
_FEED_COURSE_ID = re.compile(r"course_(\d+)")
_FEED_HOST = re.compile(r"^(https://[^/]+)/")


def _feed_time(v, cfg):
    """(ISO time in UTC, all_day) from an iCalendar DTSTART as the feed writes it."""
    v = (v or "").strip().split(":")[-1]
    if re.fullmatch(r"\d{8}", v):  # a date-only due date means the end of that day, local time
        due = datetime.strptime(v, "%Y%m%d").replace(hour=23, minute=59, tzinfo=_tz(cfg))
        return due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), True
    m = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", v)
    if not m:
        return None, False
    t = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    t = t.replace(tzinfo=timezone.utc if m.group(3) else _tz(cfg))
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), False


_WINDOWS_TZ = {  # Outlook writes Windows zone names in its feed
    "eastern standard time": "America/New_York", "central standard time": "America/Chicago",
    "mountain standard time": "America/Denver", "pacific standard time": "America/Los_Angeles",
    "gmt standard time": "Europe/London", "w. europe standard time": "Europe/Berlin",
    "china standard time": "Asia/Shanghai", "india standard time": "Asia/Kolkata",
    "tokyo standard time": "Asia/Tokyo", "utc": "UTC",
}


def _ical_time(v, cfg):
    """A Google-Calendar-style time ({"dateTime": ISO} or {"date": day}) from an iCalendar
    DTSTART/DTEND as a feed writes it: 20261205T010000Z, 20261208, or
    TZID=Eastern Standard Time:20261207T123000. None if it can't be read."""
    v = (v or "").strip()
    if not v:
        return None
    zone, _, stamp = v.rpartition(":")
    stamp = stamp.strip()
    if re.fullmatch(r"\d{8}", stamp):
        return {"date": f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"}
    m = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", stamp)
    if not m:
        return None
    t = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    if m.group(3):
        tz = timezone.utc
    else:
        tz = _tz(cfg)
        name = re.search(r"TZID=([^;:]+)", zone)
        if name:
            try:
                from zoneinfo import ZoneInfo
                raw = name.group(1).strip().strip('"')
                tz = ZoneInfo(_WINDOWS_TZ.get(raw.lower(), raw))
            except Exception:
                pass
    return {"dateTime": t.replace(tzinfo=tz).isoformat()}


def ingest_ical(b, rows, source, cfg, now):
    """Events read straight from a calendar link (Partiful's calendar-sync link, a published
    Outlook calendar). Rows: {uid, summary, dtstart, dtend?, location?, url?, rrule?}.

    The link is read in overlapping pieces, so an event can arrive twice. A board that used to
    read the same calendar through Google Calendar already holds these events under Google's
    ids; an event with the same title and start time keeps that item instead of doubling."""
    prefix = "pf-" if source == "partiful" else "cal-"
    known = [i for i in b["items"].values()
             if str(i.get("id", "")).startswith(prefix) and i.get("date") and i.get("source_id")]

    def key(title, date):
        try:
            return _norm(re.sub(r"\s*\|\s*Partiful\s*$", "", title or "")), _now(date)
        except (TypeError, ValueError):
            return None, None

    events, seen = [], set()
    flat = []
    for r in rows or []:
        flat.extend(r if isinstance(r, list) else [r])
    for r in flat:
        uid = str((r or {}).get("uid") or "").strip()
        start = _ical_time(r.get("dtstart"), cfg) if uid else None
        if not start or uid in seen:
            continue
        seen.add(uid)
        title = (r.get("summary") or "").strip()
        if source == "partiful":
            title = re.sub(r"\s*\|\s*Partiful\s*$", "", title)
        e = {"id": uid, "summary": title, "start": start, "end": _ical_time(r.get("dtend"), cfg) or start,
             "htmlLink": r.get("url") or None}
        if r.get("rrule"):
            e["recurringEventId"] = uid  # repeating classes and holds: same rule as Google Calendar events
        when = start.get("dateTime") or start["date"] + "T00:00:00"
        t, d = key(title, when)
        for it in known:  # the Google Calendar copy of this event, if the board has one
            t2, d2 = key(it.get("title"), it["date"])
            if t and t == t2 and d2 and abs(d2 - d) <= timedelta(minutes=5):
                e["id"] = it["source_id"]
                break
        events.append(e)
    return ingest_calendar(b, events, "partiful" if source == "partiful" else source, cfg, now)


def ingest_feed(b, rows, cfg, now, horizon_days=21):
    """Assignments read straight from the student's CourseWorks calendar link.

    Rows: {uid, summary, dtstart, url}, one per VEVENT whose uid starts "event-assignment".
    The link is read in overlapping pieces, so the same assignment can arrive twice.
    Due dates only: the link can't say whether something was submitted, so status never
    moves here (the add-on, a grade email or the student does that)."""
    out, seen = [], set()
    until = now + timedelta(days=horizon_days)
    flat = []
    for r in rows or []:
        flat.extend(r if isinstance(r, list) else [r])
    for r in flat:
        uid = str((r or {}).get("uid") or "")
        if not uid.startswith("event-assignment"):
            continue
        url = r.get("url") or ""
        aid = _FEED_AID.search(url) or _FEED_UID_AID.match(uid)
        key = aid.group(1) if aid else uid
        if key in seen:
            continue
        seen.add(key)
        summary = (r.get("summary") or "").strip()
        course = _FEED_COURSE.search(summary)
        title = _SECTION.sub("", _FEED_COURSE.sub("", summary)).strip()
        if not title or NOT_DELIVERABLE.search(title):
            continue
        date, all_day = _feed_time(r.get("dtstart"), cfg)
        if not date:
            continue
        st = _now(date)
        if st > until or st < now - timedelta(days=1):
            continue
        org = course.group(1).strip() if course else None
        is_exam = bool(EXAM.search(title))
        iid = f"canvas-a{aid.group(1)}" if aid else "canvas-" + hashlib.sha1(uid.encode()).hexdigest()[:12]
        host, cid = _FEED_HOST.match(url), _FEED_COURSE_ID.search(url)
        link = f"{host.group(1)}/courses/{cid.group(1)}/assignments/{aid.group(1)}" if host and cid and aid else (url or None)
        new = {"id": iid, "title": title, "org": org, "area": "academic",
               "type": "event" if is_exam else "assignment", "date": date,
               "date_kind": "start" if is_exam else "due", "url": link, "source": "canvas",
               "source_id": aid.group(1) if aid else uid,
               "status": "registered" if is_exam else "upcoming", "priority": "digest"}
        old = b["items"].get(iid)
        if old and old.get("date"):
            try:  # keep a stored time that is the same moment, or (date-only rows) the same local day:
                was = _now(old["date"])  # the add-on knows the exact time, and rewriting it would look like a change
                same_day = was.astimezone(_tz(cfg)).date() == st.astimezone(_tz(cfg)).date()
                if abs(was - st) < timedelta(minutes=1) or (all_day and same_day):
                    new.pop("date")
            except (TypeError, ValueError):
                pass
        twin = None if old else _canvas_twin(b, title, org, date, addon=False)
        if twin:  # the Google Calendar copy of the same assignment: keep what the student did to it
            for k in ("snooze_until", "handled_at", "notes", "project"):
                if twin.get(k):
                    new[k] = twin[k]
            if twin.get("status") in DONE:
                new["status"] = twin["status"]
        what, item = upsert(b, new, now, note="courseworks link")
        if twin:
            _absorb_twin(b, twin, item)
            what = "merged"
        if what:
            out.append({"change": what, "id": item["id"], "title": item["title"], "date": item.get("date"),
                        "status": item.get("status"), "ping": False})
    return out


DELIVERABLE = re.compile(r"quiz|problem set|homework|survey|assignment|paper|case|exam|project|memo|deliverable", re.I)
NOT_DELIVERABLE = re.compile(r"^session \d|review session|student hours|office hours|reading", re.I)


def ingest_calendar(b, events, source, cfg, now, horizon_days=21):
    out = []
    until = now + timedelta(days=horizon_days)
    wanted = [w.lower() for w in cfg.get("interests", [])]
    suggested = 0
    for e in events:
        if e.get("status") == "cancelled":
            continue
        title = (e.get("summary") or "").strip()
        if title.startswith(REMINDER_TITLE):
            continue  # the board's own "look at your board" reminders
        start, all_day = _event_time(e, "start")
        end, _ = _event_time(e, "end")
        if not start:
            continue
        try:
            st = _now(start)  # any UTC offset, east or west; all-day dates count as UTC
        except ValueError:
            continue
        if st > until or st < now - timedelta(days=1):
            continue
        new = {"title": title, "date": start, "end": end, "all_day": all_day, "url": e.get("htmlLink"),
               "source": source if source != "personal" else "calendar", "source_id": e.get("id"),
               "date_kind": "start", "type": "event", "priority": "digest"}
        if source == "partiful":
            new.update(id=_event_id(b, "pf-", e.get("id"), title), area="social", status="registered")
        elif source == "campusgroups":
            if suggested >= 5 or not any(w in title.lower() for w in wanted):
                continue
            suggested += 1
            new.update(id=_event_id(b, "cgs-", e.get("id"), title), area="social", status="suggested")
        elif source == "canvas":
            clean = re.sub(r"\s*\[[^\]]*\]\s*$", "", title)
            if NOT_DELIVERABLE.search(clean) or not DELIVERABLE.search(clean):
                continue
            course = re.search(r"\[([^\]]+)\]\s*$", title)
            is_exam = bool(EXAM.search(clean))
            new.update(id="canvas-" + hashlib.sha1((e.get("id") or title).encode()).hexdigest()[:12],
                       title=clean, org=course.group(1) if course else None, area="academic",
                       type="event" if is_exam else "assignment", status="registered" if is_exam else "upcoming",
                       date_kind="start" if is_exam else "due")
            if all_day and not is_exam:  # "due on the 8th" means the end of that day, local time
                due = datetime.fromisoformat(start[:10] + "T23:59:00").replace(tzinfo=_tz(cfg))
                new["date"] = new["end"] = due.astimezone(timezone.utc).isoformat()
            if _canvas_twin(b, clean, new.get("org"), new["date"], addon=True):
                continue  # the add-on already tracks this one, with submission status
        else:  # personal and any extra calendar (e.g. school): one-off events only; interviews move the job
            if e.get("recurringEventId"):
                continue
            if INTERVIEW.search(title + " " + (e.get("description") or "")):
                new.update(id=_event_id(b, "cal-", e.get("id"), title), area="recruiting", status="registered",
                           priority="now", next_action=f"Interview: {title}")
            else:
                new.update(id=_event_id(b, "cal-", e.get("id"), title), area="other", status="registered")
        what, item = upsert(b, new, now, note=f"calendar:{source}")
        if what:
            out.append({"change": what, "id": item["id"], "title": item["title"], "date": item.get("date"),
                        "ping": item.get("priority") == "now"})
    return out


def ingest_jobs(b, rows, cfg, now):
    focus = cfg.get("job_focus") or {}
    ping = [re.compile(p, re.I) for p in focus.get("ping", [])]
    skip = [re.compile(p, re.I) for p in focus.get("skip", [])]
    seen = set(b["meta"].get("jobs_seen", []))
    out = []
    by_url = {i.get("url"): i for i in b["items"].values() if i.get("type") == "job" and i.get("url")}
    for r in rows:
        link = (r.get("Link") or "").strip()
        if not link:
            continue
        if r.get("Status") == "Closed" and link in by_url:
            it = by_url[link]
            if it.get("status") in ("interested", "applied", "assessment", "interviewing") and not it.get("closed_on"):
                upsert(b, {"id": it["id"], "closed_on": r.get("Closed On") or _iso(now)[:10],
                           "next_action": "The posting closed."}, now)
                out.append({"change": "closed", "id": it["id"], "title": it.get("title"), "ping": True})
        if link in seen or r.get("Status") != "Open":
            continue
        seen.add(link)
        title = r.get("Job Title") or ""
        fit = "digest" if any(p.search(title) for p in skip) else ("ping" if any(p.search(title) for p in ping) else "digest")
        new = {"id": f"job-{_slug(r.get('Company'), 24)}-{_slug(title)}", "type": "job", "status": "discovered",
               "title": title, "org": r.get("Company"), "area": "recruiting", "url": link, "source": "jobs",
               "notes": r.get("Location"), "priority": "now" if fit == "ping" else "digest"}
        what, item = upsert(b, new, now, note="job tracker")
        if what:
            out.append({"change": what, "id": item["id"], "title": f"{item['org']}: {item['title']}",
                        "url": link, "ping": fit == "ping"})
    b["meta"]["jobs_seen"] = sorted(seen)
    return out


def ingest_canvas(b, rows, now):
    """Rows from the CourseWorks add-on: {assignment_id, name, course, due_at, html_url, submitted, missing}."""
    out = []
    for r in rows:
        if not r.get("due_at"):
            continue
        name = r.get("name") or ""
        if NOT_DELIVERABLE.search(name) and not r.get("missing"):
            continue  # pre-class reading and review sessions: nothing to hand in
        is_exam = bool(EXAM.search(name))
        new = {"id": f"canvas-a{r['assignment_id']}", "title": name, "org": r.get("course"),
               "area": "academic", "type": "event" if is_exam else "assignment", "date": r["due_at"],
               "date_kind": "start" if is_exam else "due",
               "url": r.get("html_url"), "source": "canvas", "source_id": str(r["assignment_id"]),
               "status": "registered" if is_exam else ("submitted" if r.get("submitted") else "upcoming"),
               "priority": "digest"}
        overdue = not is_exam and not r.get("submitted") and _now(r["due_at"]) < now
        if overdue:
            new.update(needs_me=True, priority="now",
                       next_action="CourseWorks marks this missing." if r.get("missing") else "Past due and not submitted.")
        twin = None if new["id"] in b["items"] else _canvas_twin(b, name, new["org"], new["date"], addon=False)
        if twin:  # the calendar feed's copy of the same assignment: keep what the student did to it
            for k in ("snooze_until", "handled_at", "notes", "project"):
                if twin.get(k):
                    new[k] = twin[k]
            if twin.get("status") == "done" and new["status"] == "upcoming":
                new["status"] = "done"
        what, item = upsert(b, new, now, note="courseworks")
        if twin:
            _absorb_twin(b, twin, item, keep_ping=not overdue)
            if item.get("status") in ("upcoming", "registered") and not overdue:
                what = "merged"
        if what:
            out.append({"change": what, "id": item["id"], "title": item["title"], "status": item["status"],
                        "ping": overdue})
    return out


# ---------- triage ----------

def triage(b, cfg, now):
    tz = _tz(cfg)
    local = now.astimezone(tz)
    q0, q1 = cfg.get("quiet_hours", [23, 7])
    quiet = local.hour >= q0 or local.hour < q1
    pinged = b["meta"].setdefault("pinged", {})
    pings = []
    for it in b["items"].values():
        if it.get("status") in DONE or it.get("handled_at"):
            continue
        if it.get("snooze_until") and _now(it["snooze_until"]) > now:
            continue
        why = None
        if it.get("date") and (it.get("type") in ("assignment", "task") or it.get("date_kind") == "deadline"):
            try:
                due = _now(it["date"]) if it.get("date") else None
            except ValueError:
                due = None
            if due and now <= due <= now + timedelta(hours=48):
                why = "due within 48h"
        if it.get("priority") == "now":
            why = why or "needs you now"
        if not why:
            continue
        if pinged.get(it["id"]) == it.get("sig"):
            continue  # already pinged and nothing changed
        urgent = it.get("status") in ("interviewing", "offer")
        if quiet and not urgent:
            continue
        pings.append({"id": it["id"], "area": it.get("area"), "title": it.get("title"), "org": it.get("org"),
                      "date": it.get("date"), "next_action": it.get("next_action"), "url": it.get("url"), "why": why})
    brief_due = (not quiet and local.hour >= cfg.get("brief_hour", 8)
                 and b["meta"].get("last_brief_date") != local.date().isoformat())
    # Graded work due in the next 24 hours that isn't marked submitted. Listed on every check
    # until it is submitted, done or snoozed, whether or not it was pinged before: the board
    # can't see CourseWorks submissions, so it keeps saying so until the student answers.
    due_soon = []
    for it in b["items"].values():
        if it.get("type") != "assignment" or it.get("status") in DONE or it.get("handled_at"):
            continue
        if it.get("snooze_until") and _now(it["snooze_until"]) > now:
            continue
        try:
            due = _now(it["date"])
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if now <= due <= now + timedelta(hours=24):
            due_soon.append({"id": it["id"], "title": it.get("title"), "org": it.get("org"), "date": it["date"],
                             "due_local": due.astimezone(tz).isoformat(timespec="minutes"),
                             "hours_left": round((due - now).total_seconds() / 3600, 1), "url": it.get("url")})
    due_soon.sort(key=lambda p: p["date"])
    first = {d["id"] for d in due_soon}
    pings = sorted(pings, key=lambda p: (p["id"] not in first, p.get("date") or "9"))
    # The move to the text number is offered once, alongside a brief, to a board that hasn't moved.
    text_offer = bool(brief_due and cfg.get("text_number") and not cfg.get("text_moved_at")
                      and not b["meta"].get("text_offered_at"))
    return {"quiet_hours": quiet, "due_soon": due_soon, "pings": pings, "brief_due": brief_due,
            "text_offer": text_offer, "local_time": local.isoformat(timespec="minutes")}


def done_check(b, cfg, now, pinged_ids=()):
    if b["meta"].get("gmail_after_pending"):
        b["meta"]["gmail_after"] = b["meta"].pop("gmail_after_pending")
    for i in pinged_ids:
        if i in b["items"]:
            b["meta"].setdefault("pinged", {})[i] = b["items"][i].get("sig")
    b["meta"]["last_check_at"] = _iso(now)


# ---------- views ----------

def view(b, show_all=False):
    rows = []
    for it in sorted(b["items"].values(), key=lambda i: (i.get("area") or "", i.get("date") or "9")):
        if not show_all and (it.get("status") in DONE or it.get("handled_at")):
            continue
        rows.append(" | ".join([it["id"], it.get("area") or "-", it.get("status") or "-",
                                (it.get("date") or "-")[:16], (it.get("org") or "") + ": " + (it.get("title") or ""),
                                it.get("next_action") or "", "project=" + (it.get("project") or "-")]))
    return rows


def save_steps(b, steps, now, cfg):
    """steps.json: {"projects": [{id, title, area, summary, next_step, item_ids}], "headline": "..."}"""
    b["projects"] = {}
    for p in steps.get("projects", []):
        pid = p.get("id") or _slug(p.get("title"))
        b["projects"][pid] = dict(p, id=pid, updated_at=_iso(now))
        for iid in p.get("item_ids", []):
            if iid in b["items"]:
                b["items"][iid]["project"] = pid
    b["meta"]["headline"] = steps.get("headline")
    b["meta"]["last_brief_date"] = now.astimezone(_tz(cfg)).date().isoformat()


def render_html(b):
    def esc(s):
        return html.escape(str(s or ""))
    parts = [f"<h1>MBA Life Board</h1><p>{esc(b['meta'].get('headline'))}</p>"]
    for p in b.get("projects", {}).values():
        parts.append(f"<section><h2>{esc(p.get('title'))} <small>{esc(p.get('area'))}</small></h2>"
                     f"<p>{esc(p.get('summary'))}</p><p><b>Next step:</b> {esc(p.get('next_step'))}</p></section>")
    parts.append("<h2>Open items</h2><table><tr><th>Area</th><th>Item</th><th>Status</th><th>Date</th><th>Next</th></tr>")
    for it in sorted(b["items"].values(), key=lambda i: i.get("date") or "9"):
        if it.get("status") in DONE:
            continue
        link = f"<a href='{esc(it.get('url'))}'>{esc(it.get('title'))}</a>" if it.get("url") else esc(it.get("title"))
        parts.append(f"<tr><td>{esc(it.get('area'))}</td><td>{esc(it.get('org'))} {link}</td><td>{esc(it.get('status'))}</td>"
                     f"<td>{esc((it.get('date') or '')[:16])}</td><td>{esc(it.get('next_action'))}</td></tr>")
    parts.append("</table>")
    style = ("body{font:14px/1.6 ui-monospace,Menlo,Consolas,monospace;max-width:900px;margin:24px auto;padding:0 16px;"
             "color:#4dff7a;background:#000;color-scheme:dark}"
             "h1,h2{color:#00ff41;text-shadow:0 0 6px rgba(0,255,65,.55)}a{color:#00ff41}"
             "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #0f3d1c;padding:6px;text-align:left}"
             "th{color:#2fae55}section{border:1px solid #0f3d1c;border-radius:2px;padding:8px 14px;margin:10px 0;background:#050d07}")
    return f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>MBA Life Board</title><style>{style}</style>" + "".join(parts)


# ---------- the private board page ----------

PAGE_TEMPLATE = Path(__file__).resolve().parent.parent / "page" / "board-page.html"
PAGE_FIELDS = ("id", "type", "area", "status", "title", "org", "date", "next_action", "url", "project", "snooze_until")
PAGE_MAX_ITEMS = 400


def snapshot(b, cfg, now):
    """The one document the page shows: open items, projects, headline. No email text."""
    items = []
    for it in sorted(b["items"].values(), key=lambda i: i.get("date") or "9"):
        if it.get("status") in DONE or it.get("handled_at"):
            continue
        row = {k: it.get(k) for k in PAGE_FIELDS if it.get(k) not in (None, "")}
        if not str(row.get("url", "")).startswith("https://"):
            row.pop("url", None)
        items.append(row)
    order = {"recruiting": 0, "academic": 1, "social": 2}
    projects = [{k: p.get(k) for k in ("id", "title", "area", "summary", "next_step") if p.get(k)}
                for p in sorted(b.get("projects", {}).values(), key=lambda p: order.get(p.get("area"), 3))]
    return {"updated_at": _iso(now), "timezone": cfg.get("timezone"), "headline": b["meta"].get("headline") or "",
            "projects": projects, "items": items[:PAGE_MAX_ITEMS]}


def render_page(snap, template=None):
    t = Path(template or PAGE_TEMPLATE).read_text()
    data = json.dumps(snap, ensure_ascii=False).replace("<", "\\u003c")
    return t.replace("__SNAPSHOT__", data, 1)


EDIT_STATUS = {  # page button -> status per item type
    "done": {"task": "done", "assignment": "done", "event": "attended", "job": "dropped"},
    "drop": {"task": "dismissed", "assignment": "done", "event": "skipped", "job": "dropped"},
}
EDIT_ACTIONS = {"snooze", *EDIT_STATUS}


def apply_edits(b, edits, now):
    """edits: ArtifactData list rows ({doc_id|id, data:{item_id, action, until}}) or bare dicts.
    Returns what was applied and the edit doc ids to delete from the page."""
    applied, skipped, delete = [], [], []
    for e in edits:
        doc_id = e.get("doc_id") or e.get("id")
        d = e.get("data") if isinstance(e.get("data"), dict) else e
        iid, action = d.get("item_id"), d.get("action")
        if doc_id:
            delete.append({"doc_id": doc_id, "version": e.get("version")})
        it = b["items"].get(iid)
        if not it or action not in EDIT_ACTIONS:
            skipped.append(iid)
            continue
        if action == "snooze":
            try:
                until = _iso(_now(d["until"]))
            except (KeyError, TypeError, ValueError, AttributeError):
                skipped.append(iid)
                continue
            it["snooze_until"] = until
        else:
            to = EDIT_STATUS[action].get(it.get("type"), "done")
            it.setdefault("history", []).append({"at": _iso(now), "from": it.get("status"), "to": to, "by": "user"})
            it["status"] = to
        it["sig"], it["updated_at"] = _sig(it), _iso(now)
        applied.append(iid)
    return {"applied": applied, "skipped": [s for s in skipped if s], "delete": delete}


# ---------- CLI ----------

def _flag(args, name, default=None):
    if name in args:
        i = args.index(name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return default


def main(argv):
    args = list(argv)
    now = _now(_flag(args, "--now"))
    if len(args) < 2:
        print(__doc__)
        return 2
    cmd, d = args[0], args[1]
    if cmd == "init":
        print(json.dumps(init(d)))
        return 0
    b, cfg = load(d), config(d)
    out = None
    if cmd == "state":
        m = b["meta"]
        out = {"gmail_after": m.get("gmail_after"), "last_check_at": m.get("last_check_at"),
               "last_brief_date": m.get("last_brief_date"), "calendars": cfg.get("calendars"),
               "job_sheet_id": cfg.get("job_sheet_id"), "canvas_feed_url": cfg.get("canvas_feed_url") or None,
               "partiful_feed_url": cfg.get("partiful_feed_url") or None, "outlook_feed_url": cfg.get("outlook_feed_url") or None,
               "clubs": cfg.get("clubs"), "job_sheet_url": cfg.get("job_sheet_url"), "events_sheet_url": cfg.get("events_sheet_url"),
               "page_url": cfg.get("page_url") or None,
               "text_number": cfg.get("text_number") or None, "text_moved_at": cfg.get("text_moved_at") or None, "notes_url": cfg.get("notes_url") or None,
               "page_version": m.get("page_version"), "open_items": sum(1 for i in b["items"].values() if i.get("status") not in DONE)}
    elif cmd == "ingest":
        src, path = args[2], args[3]
        source = _flag(args, "--source", "personal")
        if src == "gmail":
            out = ingest_gmail(b, json.load(open(path)), now)
        elif src == "calendar":
            data = json.load(open(path))
            out = ingest_calendar(b, data.get("events", data) if isinstance(data, dict) else data, source, cfg, now)
        elif src == "jobs":
            if path.endswith(".json"):  # rows read from the shared sheet's public link
                data = json.load(open(path))
                rows = data.get("rows", data) if isinstance(data, dict) else data
            else:
                rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
            out = ingest_jobs(b, rows, cfg, now)
        elif src == "canvas":
            data = json.load(open(path))
            out = ingest_canvas(b, data.get("rows", data) if isinstance(data, dict) else data, now)
        elif src == "feed":
            data = json.load(open(path))
            out = ingest_feed(b, data.get("rows", data) if isinstance(data, dict) else data, cfg, now)
        elif src == "ical":
            data = json.load(open(path))
            out = ingest_ical(b, data.get("rows", data) if isinstance(data, dict) else data, source, cfg, now)
        else:
            print(__doc__)
            return 2
        save(d, b)
    elif cmd == "triage":
        out = triage(b, cfg, now)
    elif cmd == "done-check":
        done_check(b, cfg, now, [a for a in args[2:]])
        save(d, b)
        out = {"ok": True, "gmail_after": b["meta"].get("gmail_after")}
    elif cmd == "view":
        print("\n".join(view(b, "--all" in args)))
        return 0
    elif cmd == "steps":
        save_steps(b, json.load(open(args[2])), now, cfg)
        save(d, b)
        (Path(d) / "board.html").write_text(render_html(b))
        out = {"ok": True, "projects": len(b["projects"])}
    elif cmd == "update":
        iid = args[2]
        if iid not in b["items"]:
            raise SystemExit(f"No item {iid}")
        it = b["items"][iid]
        for kv in args[3:]:
            k, v = kv.split("=", 1)
            if k == "status":
                it.setdefault("history", []).append({"at": _iso(now), "from": it.get("status"), "to": v, "by": "user"})
            it[k] = v or None
        it["sig"], it["updated_at"] = _sig(it), _iso(now)
        save(d, b)
        out = {"ok": True, "id": iid, "status": it.get("status")}
    elif cmd == "html":
        (Path(d) / "board.html").write_text(render_html(b))
        out = {"ok": True, "path": str(Path(d) / "board.html")}
    elif cmd == "snapshot":
        (Path(d) / "tmp").mkdir(exist_ok=True)
        snap = snapshot(b, cfg, now)
        path = Path(d) / "tmp" / "snapshot.json"
        path.write_text(json.dumps(snap, ensure_ascii=False))
        out = {"ok": True, "path": str(path), "bytes": path.stat().st_size, "items": len(snap["items"])}
    elif cmd == "page":
        path = Path(d) / "board-page.html"
        path.write_text(render_page(snapshot(b, cfg, now)))
        out = {"ok": True, "path": str(path), "page_url": cfg.get("page_url") or None}
    elif cmd == "reminders":
        times = json.loads(_flag(args, "--times", None) or
                           '{"weekdays": ["08:00", "13:00", "18:00"], "weekends": ["10:00"]}')
        out = {"events": reminder_events(times, cfg.get("page_url") or None)}
    elif cmd == "synced":
        b["meta"]["page_version"] = int(args[2])
        b["meta"]["page_synced_at"] = _iso(now)
        save(d, b)
        out = {"ok": True, "page_version": b["meta"]["page_version"]}
    elif cmd == "set":
        cfg_path = Path(d) / "config.json"
        raw = json.loads(cfg_path.read_text())
        for kv in args[2:]:
            k, v = kv.split("=", 1)
            if k not in DEFAULT_CONFIG or isinstance(DEFAULT_CONFIG[k], (dict, list)):
                raise SystemExit(f"Can't set {k} here; edit config.json")
            if k == "page_url" and v and not v.startswith("https://claude.ai/"):
                raise SystemExit("page_url must be a claude.ai link")
            if k == "notes_url" and v:
                v = v.split("?")[0].split("#")[0]
                if not re.fullmatch(NOTES_URL_RE, v):
                    raise SystemExit("notes_url must be the notes page's claude.ai artifact link")
            if k == "partiful_feed_url" and v:
                v = re.sub(r"^webcal://", "https://", v)
                if not re.fullmatch(r"https://calendars\.partiful\.com/getCalendar\?id=[\w-]+", v):
                    raise SystemExit("partiful_feed_url must be the iCalendar link from Partiful's Calendar Sync settings")
            if k == "outlook_feed_url" and v and not re.fullmatch(r"https://outlook\.office365\.com/owa/calendar/\S+\.ics", v):
                raise SystemExit("outlook_feed_url must be the ICS link from Outlook's Publish a calendar setting")
            if k == "canvas_feed_url" and v and not re.fullmatch(r"https://[^/\s]+/feeds/calendars/\S+\.ics", v):
                raise SystemExit("canvas_feed_url must be the CourseWorks Calendar Feed link (https://.../feeds/calendars/....ics)")
            if k == "text_number" and v and not re.fullmatch(r"\+\d{8,15}", v):
                raise SystemExit("text_number must look like +16195550123")
            raw[k] = int(v) if isinstance(DEFAULT_CONFIG[k], int) else v
        cfg_path.write_text(json.dumps(raw, indent=1))
        out = {"ok": True}
    elif cmd == "text":
        if not cfg.get("text_number"):
            raise SystemExit("No text number is set for this board")
        code, carried, left_out = text_move.build(text_move.gather(b, cfg, now), claude=cfg.get("claude"))
        path = Path(d) / TEXT_PAGE
        path.write_text(text_move.render(TEXT_TEMPLATE.read_text(), cfg["text_number"], code, carried, left_out))
        b["meta"]["text_offered_at"] = b["meta"].get("text_offered_at") or _iso(now)
        save(d, b)
        # The code itself is never printed: it holds the student's calendar links.
        out = {"ok": True, "path": str(path), "number": text_move.pretty_number(cfg["text_number"]),
               "carried": text_move.carried_lines(carried), "left_out": left_out}
    elif cmd == "pair-page":
        # The page the student pastes their token into. It hands the token and this setup code to the Hulk connector
        # itself (start_text_setup) and shows the short code to text. The token never reaches a model or this file.
        if not cfg.get("text_number"):
            raise SystemExit("No text number is set for this board")
        claude = cfg.get("claude") or {}
        if not (claude.get("trig") and claude.get("reply_hash")):
            raise SystemExit("Create the texting task first: board.py claude-task, then board.py claude-task-id")
        code, carried, left_out = text_move.build(text_move.gather(b, cfg, now), max_code=PAIR_MAX_CODE, claude=claude)
        setup_json = json.dumps({"code": code, "number": cfg["text_number"], "server": HULK_SERVER}).replace("<", "\\u003c")
        note = ""
        if left_out:
            note = ('<p class="muted">Left out to keep the setup small: ' + html.escape(", ".join(left_out)) +
                    ". You can tell the board about any of them by text.</p>")
        page = (PAIR_TEMPLATE.read_text().replace("__NUMBER__", html.escape(text_move.pretty_number(cfg["text_number"])))
                .replace("__SETUP_JSON__", setup_json).replace("__LEFT_OUT__", note)
                .replace("__TASK_URL__", f"https://claude.ai/code/routines/{claude['trig']}"))
        path = Path(d) / TEXT_PAGE
        path.write_text(page)
        b["meta"]["text_offered_at"] = b["meta"].get("text_offered_at") or _iso(now)
        save(d, b)
        # The code itself is never printed: it holds the student's calendar links.
        out = {"ok": True, "path": str(path), "number": text_move.pretty_number(cfg["text_number"]),
               "carried": text_move.carried_lines(carried), "left_out": left_out,
               "declare": {"mcp": {"servers": [{"server": HULK_SERVER, "tools": ["start_text_setup"]}]}}}
    elif cmd == "notes-page":
        path = Path(d) / NOTES_PAGE
        path.write_text(NOTES_TEMPLATE.read_text())
        out = {"ok": True, "path": str(path), "title": NOTES_TITLE, "notes_url": cfg.get("notes_url") or None}
    elif cmd == "claude-task":
        # The student's texts are answered by a scheduled task in their own Claude account.
        # A reply key is made here. It goes only into the task's instructions (written to a file, never printed);
        # the server is told its hash through the setup text.
        import secrets as _secrets
        from urllib.parse import urlparse
        server = (cfg.get("text_server") or "").rstrip("/")
        if not re.fullmatch(r"https://[a-z0-9.-]+(/[\w./-]*)?", server):
            raise SystemExit("text_server is not set")
        notes_url = cfg.get("notes_url") or ""
        if notes_url and not re.fullmatch(NOTES_URL_RE, notes_url):
            raise SystemExit("notes_url must be the notes page's claude.ai artifact link")
        # The notes page is made once the student is confirmed on their phone, after this task exists:
        # without a link yet, the task finds the page by its title.
        if notes_url:
            notes_where = f"at {notes_url} "
        else:
            notes_where = ("which you find with your Artifact tool's list action by its exact title "
                           f'"{NOTES_TITLE}" (if there are several, use the one with the most entries) ')
        old_file = _flag(args, "--from-old", None)
        words = [x for x in args[2:] if not x.startswith("--")]
        cfg_path = Path(d) / "config.json"
        raw = json.loads(cfg_path.read_text())
        had = raw.get("claude") or {}
        if old_file:
            # An update: the task already exists and the server already knows its key's fingerprint.
            # Take the key from a saved copy of the task's current instructions, so no new setup text is needed.
            found = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", Path(old_file).read_text()))
            if had.get("reply_hash"):
                found = {k for k in found if hashlib.sha256(f"reply:{k}".encode()).hexdigest() == had["reply_hash"]}
            if len(found) != 1:
                raise SystemExit("Couldn't find this board's reply key in that file. Save the task's current instructions to it, whole, and try again.")
            key = found.pop()
            Path(old_file).unlink(missing_ok=True)  # it holds the reply key
        else:
            key = _secrets.token_hex(32)
        name = re.sub(r"[^\w .'-]", "", " ".join(words).strip())[:40] or had.get("name") or "the student"
        cals = {k: v for k, v in (cfg.get("calendars") or {}).items() if isinstance(v, str) and v.strip()}
        cal_line = "; ".join(f'{re.sub(r"[^A-Za-z0-9 _-]", "", k)[:30]} = {v.strip()[:120]}' for k, v in list(cals.items())[:15]) or "(none listed)"
        prompt = (CLAUDE_PROMPT_TEMPLATE.read_text()
                  .replace("__NAME__", name).replace("__TZ__", cfg.get("timezone") or "America/New_York")
                  .replace("__KEY__", key).replace("__REPLY_URL__", f"{server}/board-claude/reply")
                  .replace("__MEDIA_URL__", f"{server}/board-claude/media").replace("at __NOTES_URL__ ", notes_where)
                  .replace("__FOLLOWUP_URL__", f"{server}/board-check/followup").replace("__CALENDARS__", cal_line))
        path = Path(d) / CLAUDE_PROMPT
        path.write_text(prompt)
        raw["claude"] = {"reply_hash": hashlib.sha256(f"reply:{key}".encode()).hexdigest(),
                         "name": "" if name == "the student" else name,
                         "trig": had.get("trig", "") if old_file else "", "made_at": _iso(now)}
        cfg_path.write_text(json.dumps(raw, indent=1))
        out = {"ok": True, "task_name": CLAUDE_TASK_NAME, "instructions_file": str(path), "update": bool(old_file),
               "connectors": ["Gmail", "Google Calendar", HULK_SERVER], "allow_domain": urlparse(server).hostname,
               "setup_script": CLAUDE_SETUP_SCRIPT}
    elif cmd == "claude-task-id":
        trig = (args[2] if len(args) > 2 else "").strip()
        if not re.fullmatch(r"trig_[A-Za-z0-9]{10,40}", trig):
            raise SystemExit("That isn't a task id. It looks like trig_ followed by letters and digits.")
        cfg_path = Path(d) / "config.json"
        raw = json.loads(cfg_path.read_text())
        if not (raw.get("claude") or {}).get("reply_hash"):
            raise SystemExit("Run claude-task first")
        raw["claude"]["trig"] = trig
        cfg_path.write_text(json.dumps(raw, indent=1))
        out = {"ok": True}
    elif cmd == "text-offered":
        b["meta"]["text_offered_at"] = b["meta"].get("text_offered_at") or _iso(now)
        save(d, b)
        out = {"ok": True}
    elif cmd == "text-done":
        cfg_path = Path(d) / "config.json"
        raw = json.loads(cfg_path.read_text())
        raw["text_moved_at"] = raw.get("text_moved_at") or _iso(now)  # an update keeps the date of the move
        cfg_path.write_text(json.dumps(raw, indent=1))
        (Path(d) / TEXT_PAGE).unlink(missing_ok=True)
        (Path(d) / CLAUDE_PROMPT).unlink(missing_ok=True)  # it holds the reply key
        (Path(d) / NOTES_PAGE).unlink(missing_ok=True)
        out = {"ok": True, "text_moved_at": raw["text_moved_at"]}
    elif cmd == "apply-edits":
        data = json.load(open(args[2]))
        rows = data.get("documents", data.get("docs", data)) if isinstance(data, dict) else data
        out = apply_edits(b, rows, now)
        save(d, b)
    else:
        print(__doc__)
        return 2
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
