"""Proposed local-only, one-file diagnostic receipt. No payload inputs."""
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

STAGES = frozenset(("IMPORT", "OWNER_RECEIPT", "FIELD_RECEIPT", "PREVIEW"))
CODES = frozenset(("START", "OK", "MISSING", "UNVERIFIED", "TIMEOUT", "WRONG_ACCOUNT",
                   "PERMISSION_DENIED", "CONFLICT", "RETRY", "FAILED", "COMPLETE"))
MAX_EVENTS = 64
MAX_BYTES = 16384

class Trace:
    def __init__(self, destination=None):
        self.path = Path(destination) if destination else None
        self.run_id = str(uuid4())
        self.started = monotonic()
        self.events = []
        self.dropped = 0
        self.failed = False

    def event(self, stage, code):
        if self.path is None or stage not in STAGES or code not in CODES:
            return
        if len(self.events) >= MAX_EVENTS:
            self.dropped += 1
            return
        self.events.append({"stage":stage, "code":code,
                            "elapsedMs":max(0, int((monotonic()-self.started)*1000))})

    def export(self):
        if self.path is None:
            return
        created = False
        try:
            data = json.dumps({"schema":"ones.local-preview-diagnostic/v1", "runId":self.run_id,
                               "dropped":self.dropped, "events":self.events}).encode()
            if len(data) > MAX_BYTES:
                raise ValueError("TRACE_SIZE_LIMIT")
            # Exclusive destination; do not overwrite arbitrary existing files.
            with self.path.open("xb") as out:
                created = True
                out.write(data)
        except (OSError, ValueError):
            self.failed = True
            if created:
                try:
                    self.path.unlink()
                except OSError:
                    self.failed = True
