"""Build a standalone, local-review-only history workbench from this checkout."""
import argparse
import hashlib
import json
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source_bytes(path):
    # The review bundle contains only text files. Canonicalize Git checkout line endings.
    return path.read_bytes().replace(b"\r\n", b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    files = {}
    # No frozen external base package or live writer/relay dependency.
    for rel in ("windows-agent/history_workbench.py", "windows-agent/history_workbench_panel.py",
                "windows-agent/import_xlsx_history.py", "windows-agent/build_history_archive.py",
                "windows-agent/stage_scheduled_history.py", "windows-agent/receive_history_capture.py",
                "windows-agent/history_private_path.py", "windows-agent/history_source_preview.py",
                "windows-agent/history_connection_diagnostic.py",
                "windows-agent/history_completion.py", "windows-agent/history_completion_panel.py",
                "windows-agent/tests/test_history_completion.py",
                "windows-agent/connection_diagnostic/Read-ConnectionDiagnostic.ps1",
                "windows-agent/connection_diagnostic/RelayConnectionReport.ps1",
                "windows-agent/tests/test_history_connection_diagnostic.py",
                "windows-agent/tests/test_connection_report.ps1",
                "root-cause/extract.py", "reconciliation/reconcile.py"):
        files["history-workbench/" + rel] = source_bytes(root / rel)
    common = root / "release/root-cause-fresh-install/Common.ps1"
    files["history-workbench/windows-agent/connection_diagnostic/Common.ps1"] = source_bytes(common)
    files["START-HERE.md"] = source_bytes(root / "windows-agent/HISTORY_CONNECTION_REVIEW.md")
    files["run_history.py"] = source_bytes(root / "scripts/run-history-workbench-desktop.py")
    files["Open-ONES-History.cmd"] = (b'@echo off\r\nsetlocal\r\ncd /d "%~dp0" || exit /b 1\r\n'
        b'python -B run_history.py %*\r\nexit /b %errorlevel%\r\n')
    # Entire output must be new and local; no user profile or fixture output copied.
    args.output.mkdir(exist_ok=False)
    for rel, data in files.items():
        target = args.output / rel
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    result = {"version": "history-connection-source-review-v1", "files":
              {name: sha(data) for name, data in sorted(files.items())}}
    payload = json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2).encode("utf-8")
    (args.output / "manifest-sha256.json").write_bytes(payload)
    print(json.dumps({"files": len(files), "manifestSha256": sha(payload)}))


if __name__ == "__main__":
    main()
