"""Synthetic receipt contract for the diagnostic observer; never dispatches a job."""
from local_trace import Trace

ORDER = ("IMPORT", "OWNER_RECEIPT", "FIELD_RECEIPT", "PREVIEW")
OUTCOMES = {
    "IMPORT": frozenset(("OK", "FAILED")),
    "OWNER_RECEIPT": frozenset(("OK", "MISSING", "UNVERIFIED", "TIMEOUT", "WRONG_ACCOUNT", "PERMISSION_DENIED")),
    "FIELD_RECEIPT": frozenset(("OK", "MISSING", "UNVERIFIED", "TIMEOUT", "WRONG_ACCOUNT", "PERMISSION_DENIED", "CONFLICT")),
    "PREVIEW": frozenset(("COMPLETE", "CONFLICT", "FAILED")),
}

class ReceiptFlow:
    def __init__(self, trace):
        self.trace = trace
        self.accepted = {}
        self.closed = False

    def observe(self, receipt):
        if not isinstance(receipt, dict) or set(receipt) != {"runId", "stage", "code"}:
            return "INVALID"
        if receipt["runId"] != self.trace.run_id:
            return "WRONG_RUN"
        stage, code = receipt["stage"], receipt["code"]
        if not isinstance(stage, str) or not isinstance(code, str) or code not in OUTCOMES.get(stage, ()):
            return "INVALID"
        if stage in self.accepted:
            return "DUPLICATE" if self.accepted[stage] == code else "CONFLICTING_RECEIPT"
        if self.closed:
            return "CLOSED"
        if stage != ORDER[len(self.accepted)]:
            return "WRONG_STAGE"
        self.accepted[stage] = code
        self.trace.event(stage, code)
        if code != "OK" or stage == "PREVIEW":
            self.closed = True
        return "ACCEPTED"

    def lost(self, stage):
        # Unknown outcome terminates diagnostic observation, never dispatches/retries.
        if stage not in ("OWNER_RECEIPT", "FIELD_RECEIPT"):
            return "INVALID"
        return self.observe({"runId":self.trace.run_id, "stage":stage, "code":"TIMEOUT"})
