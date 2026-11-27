#!/usr/bin/env python3
"""Match job applications to board items per role, not per company.

A company can have several roles on the board (two Amazon PM internships are two
items). An application email belongs to an existing item only when it's the same
role: same requisition ID, else same posting link, else the same role title.
Same company with a different role is a new item.

Usage:
  python3 agent/match_jobs.py <board_jobs.json> <applications.json>

  board_jobs.json    list of board job items: {id, org, title, url?, req_id?, status}
  applications.json  list of {company, title?, req_id?, url?, text?} parsed from emails;
                     `text` (subject + body snippet) is searched for a req ID if req_id is missing

Prints one result per application:
  {"match": "<item id>" | null, "new_id": "<id to create>" | null,
   "ambiguous": [<item ids>] | null, "req_id": ..., "reason": "..."}
`ambiguous` means the email names the company but not the role and several roles
are on the board: don't merge; ask the user or create the item with a note.
"""
import json
import re
import sys

COMPANY_NOISE = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|plc|gmbh|services|the)\b|\.com\b|[.,]", re.I)
REQ_PATTERNS = [
    r"(?:job|req(?:uisition)?|posting|position)\s*(?:id|#|number|no\.?)\s*[:#]?\s*([A-Z]{0,4}-?\d{4,})",
    r"\b(R-?\d{5,}|JR-?\d{4,}|REQ-?\d{4,})\b",
]
TITLE_NOISE = re.compile(r"\b(job|req(?:uisition)?|id)\b|[^a-z0-9 ]", re.I)


def norm_company(s):
    s = COMPANY_NOISE.sub(" ", (s or "").lower())
    return " ".join(s.split())


def norm_title(s):
    s = re.sub(r"\(.*?\)", " ", (s or "").lower())        # drop "(Summer 2027)" style asides
    s = TITLE_NOISE.sub(" ", s)
    s = re.sub(r"\b\d{4,}\b", " ", s)                       # stray req numbers
    return " ".join(s.split())


def norm_url(u):
    u = (u or "").strip().lower().split("#")[0].rstrip("/")
    return re.sub(r"^https?://(www\.)?", "", u)


def norm_req(r):
    return re.sub(r"[^a-z0-9]", "", (r or "").lower()) or None


def extract_req_id(text):
    for pat in REQ_PATTERNS:
        m = re.search(pat, text or "", re.I)
        if m:
            return m.group(1).upper()
    return None


def same_title(a, b):
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return False
    if a == b:
        return True
    ta, tb = set(a.split()), set(b.split())
    return len(ta & tb) / len(ta | tb) >= 0.8


def slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:n].strip("-")


def new_id(app, req):
    company = slug(norm_company(app.get("company")), 24) or "unknown"
    return f"job-{company}-{slug(req) if req else slug(norm_title(app.get('title'))) or 'role'}"


def match(app, board):
    req = norm_req(app.get("req_id") or extract_req_id(app.get("text")))
    company = norm_company(app.get("company"))
    same_co = [j for j in board if company and norm_company(j.get("org")) == company]

    for j in same_co:                                   # 1. requisition ID decides when both sides have one
        if req and norm_req(j.get("req_id")) == req:
            return {"match": j["id"], "new_id": None, "ambiguous": None, "req_id": req, "reason": "same req ID"}
    url = norm_url(app.get("url"))
    for j in same_co:                                   # 2. same posting link
        if url and norm_url(j.get("url")) == url:
            return {"match": j["id"], "new_id": None, "ambiguous": None, "req_id": req, "reason": "same posting link"}
    for j in same_co:                                   # 3. same role title, unless req IDs disagree
        jreq = norm_req(j.get("req_id"))
        if same_title(app.get("title"), j.get("title")) and not (req and jreq and req != jreq):
            return {"match": j["id"], "new_id": None, "ambiguous": None, "req_id": req, "reason": "same role title"}
    if same_co and not app.get("title") and not req and not url:
        if len(same_co) == 1:
            return {"match": same_co[0]["id"], "new_id": None, "ambiguous": None, "req_id": None,
                    "reason": "only role at this company (email doesn't name the role)"}
        return {"match": None, "new_id": None, "ambiguous": [j["id"] for j in same_co], "req_id": None,
                "reason": "email names the company but not the role, and several roles are on the board"}

    nid, taken, n = new_id(app, req), {j["id"] for j in board}, 2
    base = nid
    while nid in taken:
        nid, n = f"{base}-{n}", n + 1
    why = "different role at a company already on the board" if same_co else "company not on the board"
    return {"match": None, "new_id": nid, "ambiguous": None, "req_id": req, "reason": why}


def match_all(apps, board):
    board = list(board)
    out = []
    for app in apps:
        res = match(app, board)
        out.append(res)
        if res["new_id"]:   # later emails in the same batch can match the item this one creates
            board.append({"id": res["new_id"], "org": app.get("company"), "title": app.get("title"),
                          "url": app.get("url"), "req_id": res["req_id"]})
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    board = json.load(open(argv[0]))
    board = [b.get("data", b) | {"id": b.get("id") or b.get("data", {}).get("id")} for b in board]
    apps = json.load(open(argv[1]))
    print(json.dumps(match_all(apps, board), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
