"""Build a standalone, local-review-only history workbench from this checkout."""
import argparse
import hashlib
import json
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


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
                "root-cause/extract.py", "reconciliation/reconcile.py",
                "windows-agent/tests/test_history_workbench.py", "windows-agent/tests/test_history_archive.py",
                "windows-agent/tests/test_receive_history_capture.py",
                "windows-agent/tests/test_history_workbench_restart.py",
                "windows-agent/tests/test_xlsx_history.py", "windows-agent/tests/test_scheduled_history.py"):
        files["history-workbench/" + rel] = (root / rel).read_bytes()
    files["history-workbench/README.md"] = (root / "windows-agent/HISTORY_WORKBENCH.md").read_bytes()
    for name in ("HISTORY_ARCHIVE.md", "SCHEDULED_HISTORY.md", "XLSX_HISTORY.md"):
        files["history-workbench/windows-agent/" + name] = (root / "windows-agent" / name).read_bytes()
    files["run_history.py"] = (root / "scripts/run-history-workbench-desktop.py").read_bytes()
    files["Open-ONES-History.cmd"] = (b'@echo off\r\nsetlocal\r\ncd /d "%~dp0" || exit /b 1\r\n'
        b'"%USERPROFILE%\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe" -B run_history.py %*\r\n'
        b'exit /b %errorlevel%\r\n')
    # Entire output must be new and local; no user profile or fixture output copied.
    args.output.mkdir(exist_ok=False)
    for rel, data in files.items():
        target = args.output / rel
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    result = {"version": "standalone-history-local-review-v1", "files":
              {name: sha(data) for name, data in sorted(files.items())}}
    payload = json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2).encode("utf-8")
    (args.output / "manifest-sha256.json").write_bytes(payload)
    print(json.dumps({"files": len(files), "manifestSha256": sha(payload)}))


if __name__ == "__main__":
    main()
