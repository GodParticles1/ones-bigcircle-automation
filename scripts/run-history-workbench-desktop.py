"""Manifest-verified standalone local history launcher."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--test", action="store_true", help="Hidden synthetic Tk and receiver tests only")
    modes.add_argument("--test-expiry", action="store_true", help="Only the synthetic cross-midnight history confirmation check")
    modes.add_argument("--test-restart", action="store_true", help="Only two-process synthetic history restart and replay")
    modes.add_argument("--test-reselect", action="store_true", help="Only the bad-source selection and recovery acceptance")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest-sha256.json").read_bytes())
    for name, expected in manifest["files"].items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or hashlib.sha256((root / path).read_bytes()).hexdigest() != expected:
            raise SystemExit("HISTORY_PACKAGE_INVALID")
    print("HISTORY_CHECKSUMS_OK", len(manifest["files"]), flush=True)
    module = root / "history-workbench" / "windows-agent"
    if args.test_reselect:
        env = dict(os.environ, PYTHONPATH=str(module))
        subprocess.run([sys.executable, "-B", str(module / "tests" / "test_history_workbench.py"),
                        "HistoryWorkbenchTests.test_bad_native_selection_recover_correct_folder_preserves_batch", "-v"],
                       cwd=module, env=env, check=True)
        return
    if args.test_restart:
        env = dict(os.environ, PYTHONPATH=str(module))
        subprocess.run([sys.executable, "-B", str(module / "tests" / "test_history_workbench_restart.py")],
                       cwd=module, env=env, check=True)
        return
    if args.test_expiry:
        env = dict(os.environ, PYTHONPATH=str(module))
        subprocess.run([sys.executable, "-B", str(module / "tests" / "test_history_workbench.py"),
                        "HistoryWorkbenchTests.test_bound_folder_expired_after_preview_preserves_xlsx_baseline", "-v"],
                       cwd=module, env=env, check=True)
        return
    if args.test:
        # Use exact packaged components; do not inherit unrelated PYTHONPATH.
        env = dict(os.environ, PYTHONPATH=str(module))
        for pattern in ("test_history_workbench.py", "test_receive_history_capture.py"):
            subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", str(module / "tests"),
                            "-p", pattern, "-v"], cwd=module, env=env, check=True)
        return
    # Candidate-owned sibling state; never share an existing formal inbox.
    state = root.with_name(root.name + "-history-state")
    subprocess.run([sys.executable, "-B", str(module / "history_workbench_panel.py"),
                    "--state-dir", str(state)], cwd=module, check=True)


if __name__ == "__main__":
    main()
