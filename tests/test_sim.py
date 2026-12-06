from pathlib import Path
import tempfile
import unittest

from sim.regress import compare, scenarios
from sim.session import Session, source_for


class SimulatorTests(unittest.TestCase):
    def test_three_designs_match_icarus_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            for design, scenario in scenarios().items():
                with self.subTest(design=design):
                    evidence = compare(design, scenario, Path(tmp) / design)
                    self.assertTrue(evidence["replay_identical"])

    def test_continuous_model_reset_and_disconnect(self):
        session = Session("counter")
        self.addCleanup(session.close)
        pid = session.process.pid
        for index in range(64):
            frame = session.step({"key_i": index % 2})
            self.assertEqual(frame["seq"], index + 1)
            self.assertEqual(frame["tick"], 2 * (index + 1))
        self.assertEqual(pid, session.process.pid)
        self.assertEqual(frame["values"]["count_o"], 0)
        previous = session.run_id
        baseline = session.reset()
        self.assertNotEqual(previous, baseline["run_id"])
        self.assertEqual((baseline["tick"], baseline["events"]), (0, []))
        session.process.kill()
        session.process.wait(3)
        with self.assertRaises(RuntimeError):
            session.step({"key_i": 1})
        self.assertEqual(session.reset()["values"]["seg_o"], 63)

    def test_bad_events_preserve_session(self):
        session = Session()
        self.addCleanup(session.close)
        session.step({"key_i": 1})
        before = session.record()
        for inputs, cycles in [({"led_o": 1}, 1), ({"sw_i": 2}, 1), ({}, True), ({}, 257)]:
            with self.assertRaises(ValueError):
                session.step(inputs, cycles)
        with self.assertRaises(ValueError):
            session.replay([{"inputs": {}, "cycles": 1, "tick": 20}])
        self.assertEqual(session.record(), before)

    def test_local_rtl_build_and_port_mismatch(self):
        source = source_for("logic")
        modified = source.replace("assign led_o = key_i", "assign led_o = ~key_i")
        session = Session("logic", rtl=modified)
        self.addCleanup(session.close)
        self.assertEqual(session.backend, "local-build")
        self.assertEqual(session.step({"key_i": 1})["values"]["led_o"], 0)
        self.assertEqual(session.step({"key_i": 0})["values"]["led_o"], 1)
        mismatch = source.replace("[6:0] seg_o", "[7:0] seg_o").replace("7'b0", "8'b0")
        with self.assertRaisesRegex(ValueError, "seg_o"):
            Session("logic", rtl=mismatch)


if __name__ == "__main__":
    unittest.main()
