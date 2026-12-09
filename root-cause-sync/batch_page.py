"""Project already-verified batch receipts into a private local review page."""
from collections import defaultdict
from datetime import date, datetime, timezone
import json
from pathlib import Path

from batch_preview import proposals, reconcile, required


def page_model(feed, snapshots, result):
    owner = snapshots["ownerUuid"]
    tickets = {}
    now = datetime.now(timezone.utc)
    for phase in ("before", "after"):
        for job in snapshots[phase]["jobs"]:
            inv = job["result"]
            for stamp in ("capturedAt", "relayExecutedAt"):
                dt = datetime.fromisoformat(inv[stamp].replace("Z", "+00:00"))
                required(dt.utcoffset() is not None and 0 <= (now-dt).total_seconds() <= 300, "INVENTORY_NOT_FRESH")
            if phase == "before":
                for ticket in inv["tickets"]:
                    if (ticket.get("assignee") or {}).get("uuid") == owner:
                        tickets[ticket["onesDisplayId"]] = ticket
    by_key = defaultdict(list)
    for case in feed["cases"]:
        by_key[case.get("sourceTicketKey")].append(case)
    claims = proposals(feed)
    rows = []
    names = set()
    for item in result["items"]:
        ticket = tickets[item["displayId"]]
        name = ticket["assignee"].get("name")
        required(isinstance(name, str) and name.strip(), "OWNER_NAME_UNAVAILABLE")
        names.add(name)
        row = {"id":item["displayId"], "reason":item["reason"], "date":None}
        cases = by_key[ticket.get("sourceTicketKey")]
        if len(cases) == 1:
            case = cases[0]
            try:
                day = date.fromisoformat(case["date"])
                if day.isoformat() == case["date"]:
                    row["date"] = day.isoformat()
            except (TypeError, ValueError, KeyError):
                pass
            people, _ = reconcile.derive_effective_persons(case.get("handlerPersons") or [], case.get("dutyPersons") or [])
            if row["reason"] in {"PREVIEW_ONLY", "UNCHANGED"}:
                if not row["date"]:
                    row["reason"] = "SOURCE_DATE_UNVERIFIED"
                elif not reconcile.person_scope_compatible(people, ticket["assignee"]):
                    row["reason"] = "SOURCE_HANDLER_MISMATCH"
                elif item.get("sections"):
                    desired = claims[case["sourceTicketKey"]][0]
                    cause, solution = desired.split("\n")
                    task = ticket["onesTaskUuid"]
                    proof = snapshots["after"]["fieldJobs"][task]["result"]["reads"][0]
                    row["canFill"] = (row["reason"] == "PREVIEW_ONLY" and proof["value"] == "")
                    row.update(rootCause=cause.split("：",1)[1], solution=solution.split("：",1)[1],
                               current=proof["value"], changes=item["sections"])
                    if row["reason"] == "PREVIEW_ONLY":
                        # paired_preview already matched the one field image and reproduced its exact bytes.
                        read, = (v for v in snapshots["after"]["proofs"] if v.get("taskUuid") == task)
                        if read["image"]["representation"] == "SCALAR":
                            row["nativeTarget"] = dict(taskUuid=task, fieldId=read["binding"]["fieldId"],
                                origin=snapshots["sourceOrigin"], digest=read["image"]["digest"], desired=desired)
        rows.append(row)
    required(len(names) <= 1, "OWNER_NAME_UNAVAILABLE")
    return {"owner":owner, "name":next(iter(names), owner), "otherOwners":result["ownerMismatchOrUnknown"], "rows":rows}


def eligible_ids(model, owner, start, end):
    required(owner == model["owner"], "SELF_SCOPE_MISMATCH")
    required(date.fromisoformat(start).isoformat() == start and date.fromisoformat(end).isoformat() == end
             and start <= end, "INVALID_CASE_DATE_RANGE")
    return {r["id"] for r in model["rows"] if r.get("canFill")
            and start <= r["date"] <= end}


def write_page(model, path):
    template = Path(__file__).with_name("batch_page.html").read_text(encoding="utf-8")
    data = json.dumps(model, ensure_ascii=True).replace("<", "\\u003c")
    with path.open("x", encoding="utf-8") as stream:
        stream.write(template.replace("__MODEL__", data))
