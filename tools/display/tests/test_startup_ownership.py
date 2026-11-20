"""Actual IO.start_session/stop_session; filesystem/manager replies synthetic."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('control', Path(__file__).resolve().parents[1] / 'tablet-display-control.py')
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


class StartupTests(unittest.TestCase):
    def fixture(self, failed_unit):
        temporary = tempfile.TemporaryDirectory(prefix='display-start-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        platform = root/'sys/devices/platform/framebuffer'
        platform.mkdir(parents=True)
        cards = root/'sys/class/drm'
        (cards/'card0').mkdir(parents=True)
        (cards/'card0/device').symlink_to(platform)
        (cards/'renderD128/device').mkdir(parents=True)
        panfrost = root/'drivers/panfrost'
        panfrost.mkdir(parents=True)
        (cards/'renderD128/device/driver').symlink_to(panfrost)
        runtime = root/'run'
        (runtime/'wayland').mkdir(parents=True)
        sock = socket.socket(socket.AF_UNIX)
        sock.bind(str(runtime/'wayland/wayland-0'))
        self.addCleanup(sock.close)
        (runtime/'seat').mkdir()
        seat = socket.socket(socket.AF_UNIX)
        seat.bind(str(runtime/'seat/seatd.sock'))
        self.addCleanup(seat.close)
        io = object.__new__(c.IO)
        io.platform, io.directory, io.units = platform, root/'cohort', {}
        states = {u: dict(ActiveState='inactive', InvocationID='', ExecMainStartTimestampMonotonic='0', MainPID='0', ControlPID='0', ControlGroup='', FragmentPath='/etc/systemd/system/'+u, Result='success') for u in c.UNITS}
        io.m = dict(files={})
        io.secure = lambda path: None  # UID/ancestor ownership is a separate namespace test.
        for unit in c.UNITS:
            fragment = '/etc/systemd/system/'+unit
            target = root/fragment.lstrip('/');target.parent.mkdir(parents=True,exist_ok=True);target.write_text('SYNTHETIC owned unit '+unit)
            io.m['files'][fragment] = dict(sha256=c.hashlib.sha256(target.read_bytes()).hexdigest())
        commands = []
        io.graphics = lambda enabled: commands.append(['SYNTHETIC graphics', str(enabled)])
        io.properties = lambda unit: dict(states[unit])
        def run(argv, **kwargs):
            commands.append(argv)
            if argv[:2] == ['systemctl', 'start']:
                unit = argv[2]
                states[unit].update(ActiveState='active', InvocationID=('a' if unit == c.UNITS[0] else 'b')*32, ExecMainStartTimestampMonotonic='123')
                if unit == failed_unit:
                    states[unit]['ActiveState'] = 'failed'
                    raise subprocess.CalledProcessError(1, argv, stderr='SYNTHETIC startup failure')
            elif argv[:2] == ['systemctl', 'stop']:
                if states[argv[2]]['ActiveState'] != 'failed':
                    states[argv[2]]['ActiveState'] = 'inactive'
            elif argv[:2] == ['systemctl', 'reset-failed']:
                states[argv[2]]['ActiveState'] = 'inactive'
            return json.dumps([dict(name='SYNTHETIC-1')])
        io.run = run
        def mapped(*parts):
            p = Path(*parts)
            return root/str(p).lstrip('/') if p.is_absolute() and not p.is_relative_to(root) else p
        return io, states, commands, mapped, runtime


    def test_successful_start_preserves_initial_blank_or_lit_policy(self):
        for brightness in (0, 300):
            with self.subTest(brightness=brightness):
                io, states, commands, mapped, runtime = self.fixture(None)
                backlight = mapped('/sys/class/backlight/backlight/brightness')
                backlight.parent.mkdir(parents=True)
                backlight.write_text(str(brightness))
                with patch.object(c, 'Path', mapped), patch.object(c, 'RUNTIME', runtime):
                    io.start_session(0)
                    io.stop_session()
                off = [argv for argv in commands if argv[-2:] == ['--off', 'SYNTHETIC-1']]
                self.assertEqual(bool(off), brightness == 0)
                self.assertTrue(all(state['ActiveState'] == 'inactive' for state in states.values()))

    def test_failed_owned_start_is_recorded_and_recoverable(self):
        for failed in c.UNITS:
            with self.subTest(unit=failed):
                io, states, commands, mapped, runtime = self.fixture(failed)
                with patch.object(c, 'Path', mapped), patch.object(c, 'RUNTIME', runtime):
                    with self.assertRaises(subprocess.CalledProcessError):
                        io.start_session(0)
                    self.assertIn(failed, io.units)
                    io.stop_session()
                self.assertTrue(all(s['ActiveState'] == 'inactive' for s in states.values()))
                self.assertIn(['systemctl','reset-failed',failed], commands)
                records = list(runtime.glob('*.failure.json'))
                self.assertEqual(len(records), 1)
                self.assertEqual(json.loads(records[0].read_text())['state']['ActiveState'], 'failed')

    def test_busy_or_foreign_failed_unit_is_not_reset(self):
        for field, value in [('ControlPID','99'), ('FragmentPath','/FOREIGN')]:
            with self.subTest(field=field):
                io, states, commands, mapped, runtime = self.fixture(c.UNITS[0])
                with patch.object(c, 'Path', mapped), patch.object(c, 'RUNTIME', runtime):
                    with self.assertRaises(subprocess.CalledProcessError):
                        io.start_session(0)
                    states[c.UNITS[0]][field] = value
                    with self.assertRaisesRegex(RuntimeError, 'foreign or busy failed session'):
                        io.stop_session()
                self.assertFalse(any(a[:2] == ['systemctl','reset-failed'] for a in commands))

    def test_foreign_replacement_after_failed_start_is_not_stopped(self):
        io, states, commands, mapped, runtime = self.fixture(c.UNITS[0])
        with patch.object(c, 'Path', mapped), patch.object(c, 'RUNTIME', runtime):
            with self.assertRaises(subprocess.CalledProcessError):
                io.start_session(0)
            states[c.UNITS[0]]['InvocationID'] = 'f'*32
            with self.assertRaises(RuntimeError):
                io.stop_session()
        self.assertFalse(any(a[:2] == ['systemctl', 'stop'] for a in commands))


if __name__ == '__main__':
    unittest.main(verbosity=2)
