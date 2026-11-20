"""Synthetic I/O boundary tests of the actual production transaction body."""
import errno
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('display', Path(__file__).resolve().parents[1] / 'tablet-display-control.py')
display = importlib.util.module_from_spec(spec)
spec.loader.exec_module(display)


class World:
    def __init__(self, fault=None):
        self.binding = display.LEGACY
        self.override_value = ''
        self.blocked = {'simplefb': False, 'simpledrm': False}
        self.clients = {'simplefb': 0, 'simpledrm': 0}
        self.loaded = False
        self.running = False
        self.foreign_unit = False
        self.graphics_mode = False
        self.phase = None
        self.geometry = True
        self.trace = []
        self.fault, self.fired = fault, False

    def operation(self, label, body=lambda: None):
        self.trace.append(label)
        if self.fault == (label, 'before') and not self.fired:
            self.fired = True
            raise OSError('injected '+label)
        result = body()
        if self.fault == (label, 'after') and not self.fired:
            self.fired = True
            raise OSError('injected '+label)
        return result

    def verify(self):
        return self.operation('verify')

    def snapshot(self):
        return self.operation('snapshot', lambda: dict(driver=self.binding, override=self.override_value, rotation=3))

    def publish(self, phase):
        return self.operation('publish:'+phase, lambda: setattr(self, 'phase', phase))

    def block(self, name, blocked):
        def write():
            if blocked and self.clients[name]:
                raise OSError(errno.EBUSY, 'live file lifetime')
            self.blocked[name] = blocked
        return self.operation('block:'+name+':'+str(blocked), write)

    def load_display(self):
        return self.operation('load_display', lambda: setattr(self, 'loaded', True))

    def graphics(self, enabled):
        return self.operation('graphics:'+str(enabled), lambda: setattr(self, 'graphics_mode', enabled))

    def override(self, value):
        return self.operation('override:'+value, lambda: setattr(self, 'override_value', value))

    def unbind(self, owner):
        def write():
            assert self.binding == owner
            if owner == display.LEGACY:
                assert self.blocked['simplefb'] and not self.clients['simplefb']
            else:
                assert self.blocked['simpledrm'] and not self.clients['simpledrm']
            self.binding = None
        return self.operation('unbind:'+owner, write)

    def bind(self, owner):
        def write():
            assert self.binding is None and self.override_value == owner
            self.binding = owner
        return self.operation('bind:'+owner, write)

    def check_display(self):
        def check():
            assert self.binding == display.DISPLAY
        return self.operation('check_display', check)

    def start_session(self, rotation):
        def start():
            assert rotation == 3 and self.binding == display.DISPLAY
            assert not self.blocked['simpledrm']
            self.running = True
            self.clients['simpledrm'] += 1
        return self.operation('start_session', start)

    def stop_session(self):
        def stop():
            if self.foreign_unit:
                raise RuntimeError('foreign invocation; no stop')
            if self.running:
                self.clients['simpledrm'] -= 1
            self.running = False
        return self.operation('stop_session', stop)

    def driver(self):
        return self.operation('driver', lambda: self.binding)

    def display_loaded(self):
        return self.operation('display_loaded', lambda: self.loaded)

    def check_console(self):
        def check():
            if self.binding != display.LEGACY or not self.geometry:
                raise RuntimeError('wrong console owner/geometry')
        return self.operation('check_console', check)

    def restore_console(self, initial):
        return self.operation('restore_console', lambda: setattr(self, 'graphics_mode', False))

    def clear_owner(self):
        return self.operation('clear_owner', lambda: setattr(self, 'phase', None))


class TransactionTests(unittest.TestCase):
    def assert_console(self, world):
        self.assertEqual(world.binding, display.LEGACY)
        self.assertEqual(world.override_value, '')
        self.assertFalse(world.graphics_mode)
        self.assertFalse(world.running)
        self.assertFalse(world.blocked['simplefb'])
        self.assertIsNone(world.phase)

    def test_positive_enter_and_return(self):
        world = World()
        transaction = display.Handover(world)
        transaction.enter()
        self.assertEqual(world.binding, display.DISPLAY)
        self.assertEqual(world.phase, 'desktop')
        self.assertTrue(world.running)
        transaction.restore()
        self.assert_console(world)

    def test_every_entry_boundary_failure_attempts_safe_return(self):
        successful = World()
        display.Handover(successful).enter()
        for label in successful.trace:
            for when in ('before', 'after'):
                with self.subTest(label=label, when=when):
                    world = World((label, when))
                    with self.assertRaises(OSError):
                        display.Handover(world).enter()
                    self.assertTrue(world.fired)
                    self.assert_console(world)

    def test_busy_legacy_has_no_unbind_or_session_start(self):
        world = World()
        world.clients['simplefb'] = 1
        with self.assertRaises(OSError) as error:
            display.Handover(world).enter()
        self.assertEqual(error.exception.errno, errno.EBUSY)
        self.assertFalse(any(label.startswith(('unbind:', 'bind:')) for label in world.trace))
        self.assertFalse(world.loaded)
        self.assert_console(world)

    def test_foreign_initial_owner_is_untouched(self):
        world = World()
        world.binding = 'foreign'
        with self.assertRaises(RuntimeError):
            display.Handover(world).enter()
        self.assertEqual(world.binding, 'foreign')
        self.assertIsNone(world.phase)
        self.assertEqual(world.trace, ['verify', 'snapshot'])

    def test_external_display_reference_refuses_return_unbind(self):
        world = World()
        transaction = display.Handover(world)
        transaction.enter()
        world.clients['simpledrm'] += 1
        start = len(world.trace)
        with self.assertRaises(OSError):
            transaction.restore()
        self.assertEqual(world.binding, display.DISPLAY)
        self.assertEqual(world.phase, 'failed')
        self.assertFalse(any(label.startswith('unbind:') for label in world.trace[start:]))

    def test_foreign_session_is_not_stopped(self):
        world = World()
        transaction = display.Handover(world)
        transaction.enter()
        world.foreign_unit = True
        with self.assertRaises(RuntimeError):
            transaction.restore()
        self.assertTrue(world.running)
        self.assertEqual(world.binding, display.DISPLAY)
        self.assertEqual(world.phase, 'failed')

    def test_entry_and_return_errors_are_both_preserved(self):
        world = World(('start_session', 'after'))
        world.foreign_unit = True
        with self.assertRaises(BaseExceptionGroup) as error:
            display.Handover(world).enter()
        self.assertEqual(len(error.exception.exceptions), 2)
        self.assertIsInstance(error.exception.exceptions[0], OSError)
        self.assertIsInstance(error.exception.exceptions[1], RuntimeError)
        self.assertEqual(world.phase, 'failed')


if __name__ == '__main__':
    unittest.main(verbosity=2)
