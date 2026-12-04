"""Exercise the real one-shot Windows local receiver in isolated directories."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_history_workbench import make_capture, PERSON, digest
import receive_history_capture as receiver


class LocalCaptureReceiveTests(unittest.TestCase):
    def test_complete_local_landing_receives_once_and_conflict_preserves_previous(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            source, batch, state = (base / p for p in ("producer", "bound-folder", "ledger"))
            batch.mkdir(); state.mkdir()
            make_capture(source, "one-scan", 16, text="synthetic original notes")
            script = Path(receiver.__file__)
            def invoke(*, date="2026-06-15", table="table-synthetic"):
                run = subprocess.run([sys.executable, "-B", str(script), "--batch-dir", str(batch),
                                      "--state-dir", str(state), "--person", PERSON,
                                      "--root-id", "synthetic-root", "--table", table, "--run-date", date],
                                     capture_output=True, check=False)
                return run.returncode, json.loads(run.stdout)
            expected_files = receiver.NAMES
            self.assertEqual(invoke(), (4, {"status":"WAIT_FILES", "missingFiles":4, "writeJobs":0}))
            for i, name in enumerate(expected_files[:-1], 1):
                shutil.copyfile(source / name, batch / name)
                self.assertEqual(invoke()[1]["missingFiles"], 4-i)
                self.assertFalse((state / "history-reconciliation.json").exists())
            shutil.copyfile(source / expected_files[-1], batch / expected_files[-1])
            original_hashes = {name:digest((batch/name).read_bytes()) for name in expected_files}
            wrong = invoke(table="wrong-table")
            self.assertEqual(wrong[0], 2)
            self.assertFalse((state / "history-reconciliation.json").exists())
            stale = invoke(date="2026-06-16")
            self.assertEqual(stale[0], 2)
            code, receipt = invoke()
            self.assertEqual(code, 0)
            self.assertEqual(receipt["status"], "LOCAL_RECEIVED")
            self.assertEqual((receipt["sourceRows"], receipt["ledgerSnapshots"], receipt["writeJobs"]), (1, 1, 0))
            self.assertEqual(receipt["authority"], "METADATA_BOUND_NATIVE_ORIGIN_NOT_VERIFIED")
            path = state / "history-reconciliation.json"
            exact = path.read_bytes()
            self.assertEqual(receipt["ledgerSha256"], digest(exact))
            repeat = invoke()
            self.assertEqual(repeat[0], 0)
            self.assertEqual(repeat[1]["status"], "DUPLICATE")
            self.assertEqual(path.read_bytes(), exact)
            self.assertEqual(original_hashes, {name:digest((batch/name).read_bytes()) for name in expected_files})
            make_capture(batch, "one-scan", 16, text="same scan different synthetic content")
            self.assertEqual(invoke()[0], 2)
            self.assertEqual(path.read_bytes(), exact)
            proof = batch / "capture-proof.json"
            broken = json.loads(proof.read_bytes()); del broken["readThrough"]
            broken["sameReadThrough"] = True
            proof.write_bytes(json.dumps(broken).encode())
            self.assertEqual(invoke()[0], 2)
            self.assertEqual(path.read_bytes(), exact)


if __name__ == "__main__":
    unittest.main()
