"""Synthetic acceptance for the desktop connection page and its read-only adapter."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import history_connection_diagnostic as diagnostic
from history_workbench_panel import HistoryPanel


def report(port):
    return dict(
        schema=diagnostic.SCHEMA, extensionEnabled="UNKNOWN", siteAuthorization="UNKNOWN",
        readOnlyPairing="NOT_SUPPORTED_BY_BUNDLE", readOnlyPairingBlocker="BLOCKED_NO_TRUSTED_ISSUER",
        writerAvailability="HOLD_WRITER_FIX", relayStatus="HEALTHY",
        executorStatus="NO_CURRENT_HEARTBEAT", relayPortAgreement="RELAY_PORT_MISMATCH",
        packageVersion="0.1.0", bridgeVersionExpected="0.5.17", relayVersionExpected="0.3.8",
        bridgeVersionObserved=None, relayVersionObserved="0.3.8", sourceHead="1" * 40,
        bridgePort=18731, relayConfiguredPort=port, freshExecutorCount=0,
        previousProcessHeartbeatCount=1,
    )


class ConnectionReviewTests(unittest.TestCase):
    def test_preferences_validate_and_roundtrip(self):
        with TemporaryDirectory() as tmp:
            state = Path(tmp)
            for address in ("https://127.0.0.1:31011", "http://localhost:31011",
                            "http://127.0.0.1:31011/path", "http://127.0.0.1:65536"):
                with self.assertRaises(ValueError):
                    diagnostic.relay_port(address)
            self.assertEqual(diagnostic.relay_port(" http://127.0.0.1:31011/ "), 31011)
            diagnostic.save_target(state, "daily", 31011)
            with self.assertRaises(ValueError):
                diagnostic.save_target(state, "test", 31011)
            with self.assertRaises(ValueError):
                diagnostic.save_target(state, "test", 18731)
            diagnostic.save_target(state, "test", 31012)
            self.assertEqual(diagnostic.read_targets(state),
                             {"activeRole": "test", "ports": {"daily": 31011, "test": 31012}})

    def test_report_never_trusts_or_exports_arbitrary_fields(self):
        raw = dict(report(31012), token="synthetic-hidden", record="synthetic-hidden")
        view = diagnostic.safe_report(raw)
        self.assertNotIn("token", view)
        self.assertNotIn("record", view)
        self.assertEqual(view["relayAddress"], "http://127.0.0.1:31012")
        with self.assertRaises(ValueError):
            diagnostic.safe_report(dict(raw, readOnlyPairing="PAIRED"))

    def test_native_tk_switch_and_restart(self):
        with TemporaryDirectory() as tmp:
            state = Path(tmp) / "preferences"
            master = tk.Tk()
            master.withdraw()
            self.addCleanup(master.destroy)
            panel = HistoryPanel(master, state)
            panel.connection_check_button.invoke()
            view = panel.connection_diagnostic
            self.assertEqual(view.window.state(), "withdrawn")
            self.assertFalse(state.exists())
            view.address.set("http://127.0.0.1:31011")
            view.save_button.invoke()
            view.role_buttons["test"].invoke()
            view.address.set("http://127.0.0.1:31012")
            view.save_button.invoke()
            view.window.destroy()
            panel.connection_check_button.invoke()
            view = panel.connection_diagnostic
            self.assertEqual(view.role.get(), "test")
            self.assertEqual(view.address.get(), "http://127.0.0.1:31012")
            view.role_buttons["daily"].invoke()
            self.assertEqual(view.address.get(), "http://127.0.0.1:31011")
            gate = Event()

            def probe(_installation, port):
                if port == 31011 and not gate.wait(4):
                    raise RuntimeError("fixture result was not released")
                return diagnostic.safe_report(report(port)), None

            def flush():
                deadline = time.monotonic() + 4
                while view.pending is not None and time.monotonic() < deadline:
                    master.update()
                    time.sleep(0.01)
                self.assertIsNone(view.pending)

            with patch.object(diagnostic.filedialog, "askdirectory", return_value=tmp), \
                    patch.object(diagnostic, "read_diagnostic", side_effect=probe):
                view.check_button.invoke()
                self.assertIsNotNone(view.pending)
                view.role_buttons["test"].invoke()
                view.role_buttons["daily"].invoke()
                gate.set()
                flush()
                self.assertIsNone(view.report)
                self.assertTrue(view.export_button.instate(["disabled"]))
                view.role_buttons["test"].invoke()
                view.check_button.invoke()
                flush()
            self.assertEqual(view.report["relayConfiguredPort"], 31012)
            self.assertIn("当前不可配对", view.status.get())
            self.assertEqual(list(state.iterdir()), [state / diagnostic.CONNECTION_PREF])
            view.window.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
