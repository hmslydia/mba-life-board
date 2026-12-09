"""Moving a board to the text number: pack the student's setup into one code, and draw the page
that gets it onto their phone (a QR code, an Open in Messages link and a Copy button).

The code is "mb1." + base64url(zlib(JSON)). The text server unpacks it in code; it is never shown
to an AI model. Short keys keep it small enough for a QR code a phone can read off a screen:
  c, p, o  CourseWorks, Partiful and Outlook calendar links
  k, s     clubs (starred first) and how many of them are starred
  a        applications in progress, "Company: Role"
  i        open items: ["a" assignment | "t" to-do, title, due (UTC, or ""), course]
  d        titles of recently finished items
  z        time zone, when it isn't New York
  gc       sites already in the student's Google Calendar ("courseworks", "partiful"), so the text
           setup doesn't send a link for them

Python 3 standard library only.
"""
import base64
import html
import json
import re
import zlib
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

PREFIX = "mb1."
GREETING = "Setup my MBA Board"  # the server's "setup" command reads the first word
MAX_CODE = 1650  # characters; keeps the QR code at a size phones read reliably off a laptop screen
ACTIVE_JOB = ("applied", "assessment", "interviewing", "offer")
FINISHED = ("submitted", "done")


def _when(s):
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _short(s, n=70):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _course(org):
    """'Financial Accounting  (Syrena Shirley) FA2026' -> 'Financial Accounting'."""
    s = re.sub(r"\s*\(.*?\)", "", str(org or ""))
    return _short(re.sub(r"\s+(FA|SP|SU)\d{4}$", "", s.strip()), 40)


def gather(b, cfg, now):
    """Everything worth carrying over, most important first within each list."""
    items = list(b.get("items", {}).values())
    clubs = cfg.get("clubs") or {}
    starred = [_short(c, 60) for c in clubs.get("starred") or []]
    member = [_short(c, 60) for c in clubs.get("member") or [] if c not in (clubs.get("starred") or [])]

    applied = [_short(f"{it.get('org')}: {it.get('title')}" if it.get("org") else it.get("title"))
               for it in items if it.get("type") == "job" and it.get("status") in ACTIVE_JOB]

    dated, undated = [], []
    for it in items:
        if it.get("type") not in ("assignment", "task") or it.get("handled_at"):
            continue
        if it.get("status") not in ("upcoming", "in_progress", "open"):
            continue
        due = _when(it.get("date"))
        # Overdue things are almost always stale: a passed assignment deadline, an old ask.
        # The student can re-add anything by text.
        if due and due < now - timedelta(days=1 if it["type"] == "assignment" else 7):
            continue
        row = ["a" if it["type"] == "assignment" else "t", _short(it.get("title")),
               due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ") if due else "", _course(it.get("org"))]
        (dated if due else undated).append(row)
    dated.sort(key=lambda r: r[2])

    done = []
    for it in items:
        if it.get("type") not in ("assignment", "task") or it.get("status") not in FINISHED:
            continue
        # Only what the text board could otherwise still nag about: handed-in work whose deadline
        # hasn't passed, and to-dos ticked off in the last few days.
        if it["type"] == "assignment":
            ref, keep = _when(it.get("date")), timedelta(days=1)
        else:
            ref, keep = _when(it.get("updated_at")), timedelta(days=3)
        if ref and ref >= now - keep:
            done.append((ref, _short(it.get("title"))))
    done = [t for _, t in sorted(done, reverse=True)]

    return {"links": {k: cfg.get(f) for k, f in (("c", "canvas_feed_url"), ("p", "partiful_feed_url"),
                                                   ("o", "outlook_feed_url")) if cfg.get(f)},
            "starred": starred, "member": member, "applied": applied,
            "dated": dated, "undated": undated, "done": done,
            "timezone": cfg.get("timezone") or "America/New_York",
            # A site Google Calendar already subscribes to needs no link by text. Google's copy runs some
            # hours behind; that's accepted.
            "in_google": [site for slot, site, link in (("canvas", "courseworks", "canvas_feed_url"),
                                                        ("partiful", "partiful", "partiful_feed_url"))
                          if (cfg.get("calendars") or {}).get(slot) and not cfg.get(link)]}


def pack(obj):
    raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).rstrip(b"=").decode()


def unpack(code):
    b64 = code[len(PREFIX):]
    return json.loads(zlib.decompress(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))))


def build(g, max_code=MAX_CODE, claude=None):
    """Return (code, carried, left_out). When everything doesn't fit, the least useful things go first:
    clubs that aren't starred, then finished items, then to-dos with no date.
    claude, when given, is {"trig", "reply_hash", "name"}: the details that let the text number
    hand this student's texts to the scheduled task in their own Claude account."""
    left_out = []
    has_claude = bool(claude and claude.get("trig") and claude.get("reply_hash"))
    if has_claude:
        max_code -= TOKEN_ROOM  # the token is added to the text in the page
    drops = [None, ("member", "clubs you haven't starred"), ("done", "finished items"),
             ("undated", "to-dos with no date"), ("starred", "starred clubs"), ("dated", "open deadlines")]
    g = dict(g)
    for step in drops:
        if step:
            key, label = step
            if not g[key]:
                continue
            g[key] = []
            left_out.append(label)
        obj = dict(g["links"])
        clubs = g["starred"] + g["member"]
        if clubs:
            obj["k"] = clubs
            if g["starred"]:
                obj["s"] = len(g["starred"])
        if g["applied"]:
            obj["a"] = g["applied"]
        if g["dated"] or g["undated"]:
            obj["i"] = g["dated"] + g["undated"]
        if g["done"]:
            obj["d"] = g["done"]
        if g["timezone"] != "America/New_York":
            obj["z"] = g["timezone"]
        if g.get("in_google"):
            obj["gc"] = g["in_google"]
        if has_claude:
            obj.update({"t": claude["trig"], "r": claude["reply_hash"]})
            if claude.get("name"):
                obj["n"] = claude["name"]
        code = pack(obj)
        if len(code) <= max_code:
            break
    names = {"c": "CourseWorks", "p": "Partiful", "o": "Outlook"}
    carried = {"calendars": [names[k] for k in ("c", "p", "o") if k in g["links"]],
               "clubs": len(g["starred"]) + len(g["member"]), "applications": len(g["applied"]),
               "open_items": len(g["dated"]) + len(g["undated"]), "finished_items": len(g["done"]),
               "claude": has_claude}
    return code, carried, left_out


def pretty_number(n):
    m = re.fullmatch(r"\+1(\d{3})(\d{3})(\d{4})", n or "")
    return f"+1 ({m[1]}) {m[2]}-{m[3]}" if m else n


def sms_uri(number, message):
    # "?&body=" is the form both iPhone and Android accept
    return f"sms:{number}?&body={quote(message, safe='')}"


# ---------- QR code (byte mode, error correction level L, versions 1-40) ----------

_ECC_PER_BLOCK = [None, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28,
                  28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30]
_BLOCKS = [None, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8,
           8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25]


def _raw_modules(ver):
    n = (16 * ver + 128) * ver + 64
    if ver >= 2:
        a = ver // 7 + 2
        n -= (25 * a - 10) * a - 55
        if ver >= 7:
            n -= 36
    return n


def _data_codewords(ver):
    return _raw_modules(ver) // 8 - _ECC_PER_BLOCK[ver] * _BLOCKS[ver]


def _gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree):
    out = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            out[j] = _gf_mul(out[j], root)
            if j + 1 < degree:
                out[j] ^= out[j + 1]
        root = _gf_mul(root, 2)
    return out


def _rs_remainder(data, divisor):
    out = [0] * len(divisor)
    for byte in data:
        factor = byte ^ out.pop(0)
        out.append(0)
        for i, coef in enumerate(divisor):
            out[i] ^= _gf_mul(coef, factor)
    return out


def _align_positions(ver):
    if ver == 1:
        return []
    size = ver * 4 + 17
    n = ver // 7 + 2
    step = 26 if ver == 32 else (ver * 4 + n * 2 + 1) // (n * 2 - 2) * 2
    return [6] + sorted(size - 7 - i * step for i in range(n - 1))


def _penalty(m):
    size = len(m)
    score = 0
    lines = [row for row in m] + [[m[y][x] for y in range(size)] for x in range(size)]
    finder = [True, False, True, True, True, False, True]
    for line in lines:
        run, prev = 0, None
        for v in line:
            if v == prev:
                run += 1
                if run == 5:
                    score += 3
                elif run > 5:
                    score += 1
            else:
                run, prev = 1, v
        for i in range(size - 6):
            if line[i:i + 7] == finder:
                before = line[max(0, i - 4):i]
                after = line[i + 7:i + 11]
                if (len(before) == 4 and not any(before)) or i == 0 or \
                        (len(after) == 4 and not any(after)) or i + 7 == size:
                    score += 40
    for y in range(size - 1):
        for x in range(size - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(sum(row) for row in m)
    score += (abs(dark * 20 - size * size * 10) // (size * size)) * 10
    return score


_MASKS = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
          lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
          lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
          lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]


def qr_matrix(data, mask=None):
    """data: bytes. Returns a square list of rows of booleans (True = dark)."""
    data = bytes(data)
    for ver in range(1, 41):
        count_bits = 8 if ver < 10 else 16
        if 4 + count_bits + 8 * len(data) <= _data_codewords(ver) * 8:
            break
    else:
        raise ValueError("too long for a QR code")
    size = ver * 4 + 17

    # data codewords: mode, length, bytes, terminator, padding
    bits = [0, 1, 0, 0] + [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for byte in data:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    cap = _data_codewords(ver) * 8
    bits += [0] * min(4, cap - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < cap // 8:
        words.append(pad)
        pad ^= 0xEC ^ 0x11

    # split into blocks, add error correction, interleave
    nblocks, ecc_len = _BLOCKS[ver], _ECC_PER_BLOCK[ver]
    raw = _raw_modules(ver) // 8
    short_count = nblocks - raw % nblocks
    short_len = raw // nblocks
    divisor = _rs_divisor(ecc_len)
    blocks, k = [], 0
    for i in range(nblocks):
        n = short_len - ecc_len + (0 if i < short_count else 1)
        dat = words[k:k + n]
        k += n
        blocks.append((dat, _rs_remainder(dat, divisor)))
    stream = []
    for i in range(short_len - ecc_len + 1):
        stream += [dat[i] for dat, _ in blocks if i < len(dat)]
    for i in range(ecc_len):
        stream += [ecc[i] for _, ecc in blocks]

    m = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def put(x, y, dark):
        m[y][x] = bool(dark)
        fn[y][x] = True

    for i in range(size):  # timing
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finders and their separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    pos = _align_positions(ver)
    for i, cy in enumerate(pos):  # alignment
        for j, cx in enumerate(pos):
            if (i == 0 and j == 0) or (i == 0 and j == len(pos) - 1) or (i == len(pos) - 1 and j == 0):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    put(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

    def put_format(mask_id):
        d = (1 << 3) | mask_id  # level L
        rem = d
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        f = ((d << 10) | rem) ^ 0x5412
        bit = lambda i: (f >> i) & 1  # noqa: E731
        for i in range(6):
            put(8, i, bit(i))
        put(8, 7, bit(6))
        put(8, 8, bit(7))
        put(7, 8, bit(8))
        for i in range(9, 15):
            put(14 - i, 8, bit(i))
        for i in range(8):
            put(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            put(8, size - 15 + i, bit(i))
        put(8, size - 8, True)

    put_format(0)  # reserves the format area before data goes in
    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        v = (ver << 12) | rem
        for i in range(18):
            a, c = size - 11 + i % 3, i // 3
            put(a, c, (v >> i) & 1)
            put(c, a, (v >> i) & 1)

    i = 0  # data, in the zigzag from the bottom right
    total = len(stream) * 8
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if (right + 1) & 2 == 0 else vert
                if not fn[y][x] and i < total:
                    m[y][x] = bool((stream[i >> 3] >> (7 - (i & 7))) & 1)
                    i += 1
        right -= 2

    def masked(mask_id):
        f = _MASKS[mask_id]
        out = [[m[y][x] ^ (not fn[y][x] and f(x, y)) for x in range(size)] for y in range(size)]
        return out

    best = None
    for mask_id in (range(8) if mask is None else [mask]):
        put_format(mask_id)
        cand = masked(mask_id)
        score = _penalty(cand)
        if best is None or score < best[0]:
            best = (score, cand)
    return best[1]


def qr_svg(matrix, quiet=4):
    size = len(matrix)
    total = size + quiet * 2
    parts = []
    for y, row in enumerate(matrix):
        x = 0
        while x < size:
            if row[x]:
                start = x
                while x < size and row[x]:
                    x += 1
                parts.append(f"M{start + quiet} {y + quiet}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" shape-rendering="crispEdges" '
            f'role="img" aria-label="QR code that opens the setup text on your phone">'
            f'<rect width="{total}" height="{total}" fill="#fff"/><path fill="#000" d="{"".join(parts)}"/></svg>')


# ---------- the page ----------

def _count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def carried_lines(carried):
    out = []
    if carried["calendars"]:
        cals = carried["calendars"]
        names = cals[0] if len(cals) == 1 else ", ".join(cals[:-1]) + " and " + cals[-1]
        out.append(f"Your {names} calendar {'link' if len(cals) == 1 else 'links'}")
    if carried["clubs"]:
        out.append(_count(carried["clubs"], "club", "clubs"))
    if carried["applications"]:
        out.append(_count(carried["applications"], "application in progress", "applications in progress"))
    if carried["open_items"]:
        out.append(_count(carried["open_items"], "open deadline or to-do", "open deadlines and to-dos"))
    if carried["finished_items"]:
        out.append(_count(carried["finished_items"], "recently finished item", "recently finished items"))
    if carried.get("claude"):
        out.append("The address of your Claude task, so your texts are answered by your own Claude")
    return out


TOKEN_ROOM = 125  # characters the page adds to the text when the student pastes their Claude token


def render(template, number, code, carried, left_out=()):
    """The page. When the code carries a Claude task, the page asks for that task's token and its own script
    redraws the QR code with the token added, so the token never has to be in this file or in the chat."""
    message = f"{GREETING} {code}"
    note = ""
    if left_out:
        note = ("<p class=\"muted\">Left out to keep the text short: " + html.escape(", ".join(left_out)) +
                ". You can tell the board about any of them by text.</p>")
    fills = {
        "__NUMBER_RAW__": html.escape(number, quote=True),
        "__NUMBER__": html.escape(pretty_number(number)),
        "__SMS_URI__": html.escape(sms_uri(number, message), quote=True),
        "__MESSAGE__": html.escape(message),
        "__QR__": qr_svg(qr_matrix(sms_uri(number, message).encode())),
        "__NEEDS_TOKEN__": "1" if carried.get("claude") else "",
        "__LEFT_OUT__": note,
    }
    out = template
    for k, v in fills.items():
        out = out.replace(k, v)
    return out
