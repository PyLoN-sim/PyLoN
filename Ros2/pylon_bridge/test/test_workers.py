from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from pylon_bridge.workers import Worker, check_workers


class WorkerTest(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

        def make(n):
            w = Worker(f"sim{n}", base / f"game{n}", base / f"out{n}",
                       46000+2*n, 46001+2*n, 82+n)
            w.queue.mkdir(parents=True)
            w.saves.mkdir(parents=True)
            w.output.mkdir()
            (w.saves / "Lab-S.sfs").touch()
            return w

        self.a, self.b = make(1), make(2)

    def test_domain_ports_paths(self):
        a, b = self.a, self.b
        check_workers([a, b], check_ports=False)
        for change in (dict(domain=a.domain), dict(game=a.game), dict(name=a.name),
                       dict(output=a.output), dict(output=a.queue), dict(state=b.command),
                       dict(command=a.state), dict(domain=400), dict(state=-1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_workers([a, replace(b, **change)], check_ports=False)
        self.assertIn(f"-pylon-statePort={a.state}", a.ksp_args())
        self.assertIn(str(a.command), a.bridge_args("localhost"))

    def test_consumed_load_is_a_historical_record(self):
        (self.a.queue / "20261224T0203041234567Z.request").write_text("Lab-old")
        check_workers([self.a], check_ports=False)
        self.a.request("load", "Lab-S")
        with self.assertRaises(ValueError):
            check_workers([self.a], check_ports=False)

    def test_exclusive_queue(self):
        a = self.a
        a.request("time", "pause")
        with self.assertRaises(FileExistsError):
            a.request("time", "resume")
        self.assertEqual((a.queue / "time.request").read_text(), "pause")
        with self.assertRaises(ValueError):
            check_workers([a], check_ports=False)

    def test_bounds(self):
        for action, value in (("load", "../Lab-S"), ("save", "old"), ("quit", "all"),
                              ("time", "0"), ("time", "501"), ("time", "inf"),
                              ("delete", "Lab-S")):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.a.request(action, value)
        with self.assertRaises(FileNotFoundError):
            self.a.request("load", "Lab-NotPresent")
        with self.assertRaises(FileExistsError):
            self.a.request("save", "Lab-S")

    def test_wait_ignores_old_marker(self):
        a = self.a
        (a.queue / "previous_Lab-S.ready").write_text("a"*32)

        def emit():
            (a.queue / "new_Lab-S.ready").write_text("b"*32)
            return True

        _, value = a.load("Lab-S", instance="b"*32, alive=emit)
        self.assertEqual(value, "b"*32)

    def test_reject_reused_identity_on_other_worker(self):
        def emit():
            (self.b.queue / "new_Lab-S.ready").write_text("a"*32)
            return True
        with self.assertRaises(ValueError):
            self.b.load("Lab-S", instance="b"*32, alive=emit)

    def test_process_exit(self):
        with self.assertRaises(RuntimeError):
            self.a.load("Lab-S", alive=lambda: False)
