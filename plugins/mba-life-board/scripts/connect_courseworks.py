#!/usr/bin/env python3
"""Save a personal CourseWorks token for the add-on (owner testing only).

Run in Terminal: python3 connect_courseworks.py
The token is typed hidden and saved to ~/.config/mba-life-board/canvas-token (mode 600).
For classmates, the add-on needs Canvas OAuth approved by the school instead.
"""
import getpass
import os
import sys
from pathlib import Path

if not sys.stdin.isatty():
    sys.exit("Run this in Terminal so the token stays hidden.")
tok = getpass.getpass("Paste your CourseWorks token (hidden), then press Return: ").strip()
if not tok or not tok.isascii() or any(c.isspace() for c in tok):
    sys.exit("That doesn't look like a token. Copy it exactly from CourseWorks and try again.")
d = Path.home() / ".config" / "mba-life-board"
d.mkdir(mode=0o700, parents=True, exist_ok=True)
p = d / "canvas-token"
fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(tok)
print("Saved. Go back to Claude and say: CourseWorks is connected.")
