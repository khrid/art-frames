"""Automatic backups: once a week, the same file as "Download backup" with private values, kept in
<data>/backups. Art Frames keeps the newest KEEP files and deletes older ones.

The switch is on by default. ART_FRAMES_AUTO_BACKUP=1 or 0 overrides the switch on the Server page.
The state (switch, last run, last failure) is saved in <data>/autobackup.json.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import private_write

log = logging.getLogger(__name__)

STATE_FILE = "autobackup.json"
FOLDER = "backups"
WEEK = 7 * 24 * 3600
TICK = 3600
KEEP = 8
NAME = re.compile(r"^art-frames-auto-(\d{8}-\d{4})\.zip$")


class AutoBackups:
    def __init__(self, root: Path, make, *, forced=None, clock=time.time, keep=KEEP):
        """make() returns the bytes of a backup zip with private values."""
        self.root, self.make, self.forced, self.clock, self.keep = root, make, forced, clock, keep
        self.path = root / STATE_FILE
        self.folder = root / FOLDER
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread = None

    def _state(self):
        try:
            value = json.loads(self.path.read_bytes())
        except (OSError, ValueError):
            return {}
        return value if isinstance(value, dict) else {}

    def _save(self, **changes):
        private_write(self.path, json.dumps({**self._state(), **changes}, indent=2).encode())

    @property
    def enabled(self):
        if self.forced is not None:
            return self.forced
        return bool(self._state().get("on", True))

    def set_enabled(self, on):
        if self.forced is not None:
            raise ValueError("ART_FRAMES_AUTO_BACKUP sets this switch. Change it there.")
        self._save(on=bool(on))

    def files(self):
        """The saved backups, newest first: [{"name", "size", "when"}]."""
        found = []
        if self.folder.is_dir():
            for item in self.folder.iterdir():
                match = NAME.match(item.name)
                if match and item.is_file():
                    when = datetime.strptime(match.group(1), "%Y%m%d-%H%M")
                    found.append({"name": item.name, "size": item.stat().st_size, "when": when})
        return sorted(found, key=lambda entry: entry["name"], reverse=True)

    def file(self, name):
        """The path of a saved backup, or None for any other name."""
        if not NAME.match(name or ""):
            return None
        path = self.folder / name
        return path if path.is_file() else None

    def view(self):
        state = self._state()
        return {
            "enabled": self.enabled,
            "forced": self.forced is not None,
            "files": self.files(),
            "failed": bool(state.get("failed")),
            "keep": self.keep,
        }

    def due(self):
        return self.enabled and self.clock() - float(self._state().get("last") or 0) >= WEEK

    def run(self):
        """Save a backup now and delete the oldest ones. A failure is saved and logged, never raised."""
        with self.lock:
            try:
                data = self.make()
                stamp = datetime.fromtimestamp(self.clock()).strftime("%Y%m%d-%H%M")
                private_write(self.folder / f"art-frames-auto-{stamp}.zip", data)
            except Exception:
                log.exception("The automatic backup failed")
                self._save(last=self.clock(), failed=True)
                return None
            for old in self.files()[self.keep:]:
                (self.folder / old["name"]).unlink(missing_ok=True)
            self._save(last=self.clock(), failed=False)
            log.info("Saved an automatic backup in %s", self.folder)
            return stamp

    def _loop(self):
        wait = 300  # five minutes after start, so the TVs and layouts are loaded first
        while not self.stopping.wait(wait):
            wait = TICK
            if self.due():
                self.run()

    def start(self):
        self.thread = threading.Thread(target=self._loop, name="auto-backup", daemon=True)
        self.thread.start()

    def stop(self):
        self.stopping.set()
