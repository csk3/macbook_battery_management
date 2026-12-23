import io
import unittest
from unittest.mock import Mock, patch
import main

AC = (80, "AC")
LOW = (70, "Battery")
MID = (75, "Battery")
OFF = ("adapter", "disable", "--for=3m")
ON = ("adapter", "enable")


class Tests(unittest.TestCase):
    def setUp(self):
        self.commands = []

    def simulate(self, samples, **options):
        def command(*args):
            self.commands.append(args)
        self.log = io.StringIO()
        self.now = 0

        def wait(seconds):
            self.now += seconds
        main.cycle(dict(main.DEFAULTS, **options), self.log, Mock(side_effect=samples),
                   command, wait, lambda: self.now)

    def test_round_trip(self):
        self.simulate([(75, "AC"), AC, MID, LOW, AC])
        self.assertEqual(self.commands, [OFF, ON])
        self.assertIn("done,1", self.log.getvalue())

    def test_multiple(self):
        self.simulate([AC, LOW, AC, LOW, AC], cycles=2)
        self.assertEqual(self.commands, [OFF, ON] * 2)

    def test_refresh(self):
        self.simulate([AC, MID, MID, MID, LOW, AC])
        self.assertEqual(self.commands, [OFF, OFF, ON])

    def test_interrupt(self):
        with self.assertRaises(KeyboardInterrupt):
            self.simulate([AC, KeyboardInterrupt()])
        self.assertEqual(self.commands, [OFF, ON])

    def test_telemetry_loss(self):
        with self.assertRaisesRegex(RuntimeError, "telemetry"):
            self.simulate([AC] + [ValueError("missing")] * 3)
        self.assertEqual(self.commands, [OFF, ON])

    def test_timeout(self):
        with self.assertRaisesRegex(RuntimeError, "Timeout"):
            self.simulate([AC, MID, MID], phase_minutes=1)
        self.assertEqual(self.commands, [OFF, ON])

    def test_unplugged(self):
        with self.assertRaises(RuntimeError):
            self.simulate([MID])
        self.assertFalse(self.commands)

    def test_bad_limits(self):
        with patch("main.Path.read_text", return_value='{"lower":85}'):
            with self.assertRaises(ValueError):
                main.settings("config.json")

    def test_health(self):
        with patch("main.batt") as cmd, patch("sys.argv", ["main.py", "health"]):
            main.main()
            self.assertEqual([c.args for c in cmd.call_args_list],
                             [("limit", "80"), ("lower-limit-delta", "10")])

    def test_failed_disable(self):
        command = Mock(side_effect=[RuntimeError("failed"), None])
        with self.assertRaisesRegex(RuntimeError, "failed"):
            main.cycle(main.DEFAULTS, io.StringIO(), lambda: AC, command)
        self.assertEqual(command.call_args.args, ON)
