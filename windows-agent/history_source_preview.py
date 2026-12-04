"""Source-only interpretation; independent of inventory and write planning."""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reconciliation"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "root-cause"))
import extract
import reconcile


def substantive(value):
    placeholder = re.fullmatch(r"(?:无|暂无|不详|未知|待定|待补充|待确认|未填写|无解决方案|暂无解决办法|N/?A|TBD|TODO|[-—.?？]+)[。.]?", value.strip(), re.I)
    return not placeholder and not extract.uncertainty_cues(value)


def confirmed_two_section_proposal(remarks):
    """Use the same strict two-section interpretation in source-only previews."""
    lines = [s.strip() for s in remarks.splitlines() if s.strip()]
    sections = extract.extract_sections(remarks)
    if len(lines) != 2 or len(sections) != 2:
        return None
    root, solution = sections
    if (root["label"] in extract.ROOT_LABELS and solution["label"] in {"解决办法", "解决方案"}
            and all(re.fullmatch(re.escape(s["label"]) + r"\s*[:：]\s*" + re.escape(s["text"]), line)
                    for line, s in zip(lines, sections))
            and extract.classify_remarks(lines[0])["rootCauseState"] == "CONFIRMED"
            and all(substantive(section["text"]) for section in sections)):
        return "根因：" + root["text"] + "\n解决办法：" + solution["text"]
    return None
