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
    parser.add_argument("--test", action="store_true", help="Run the packaged synthetic Tk acceptance")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest-sha256.json").read_bytes())
    for name, expected in manifest["files"].items():
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or hashlib.sha256((root / path).read_bytes()).hexdigest() != expected:
            raise SystemExit("HISTORY_PACKAGE_INVALID")
    print("HISTORY_CHECKSUMS_OK", len(manifest["files"]), flush=True)
    module = root / "history-workbench" / "windows-agent"
    if args.test:
        env = dict(os.environ, PYTHONPATH=str(module))
        for test in ("test_history_connection_diagnostic.py", "test_history_completion.py"):
            subprocess.run([sys.executable, "-B", str(module / "tests" / test)],
                           cwd=module, env=env, check=True)
        return
    # Candidate-owned sibling state; never share an existing formal inbox.
    state = root.with_name(root.name + "-history-state")
    subprocess.run([sys.executable, "-B", str(module / "history_workbench_panel.py"),
                    "--state-dir", str(state)], cwd=module, check=True)


if __name__ == "__main__":
    main()
