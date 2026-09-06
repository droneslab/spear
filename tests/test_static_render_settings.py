from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'examples/flashlight')]
import static_render_settings as settings


class StaticSettingsTests(unittest.TestCase):
    def exercise(self, fail=None):
        instance = mock.MagicMock()
        guard = settings.StaticRenderSettings(instance, object(), {'a': 32, 'b': 1})
        state = {'a': 10, 'b': 0}
        def read(game, name):
            return dict(readback_ok=True, value=state[name])
        def execute(**kwargs):
            name, value = kwargs['command'].split()
            state[name] = int(value)
            if name == 'b' and int(value) == 1 and fail is not None:
                raise fail
            return True
        live = settings.replay.flashlight_live
        with mock.patch.object(live, 'get_player_controller'), \
                mock.patch.object(live, 'try_read_console_variable_int', side_effect=read), \
                mock.patch.object(live, 'try_execute_console_command', side_effect=execute):
            try:
                if fail is None:
                    self.assertEqual(guard.apply()['a']['value'], 32)
                    self.assertEqual(state, {'a': 32, 'b': 1})
                else:
                    with self.assertRaises(type(fail)):
                        guard.apply()
            finally:
                guard.restore()
            self.assertEqual(state, {'a': 10, 'b': 0})
            self.assertEqual(instance.begin_frame.call_count, 2)
            self.assertEqual(instance.end_frame.call_count, 2)

    def test_settings_restored_after_success(self):
        self.exercise()

    def test_partial_failure_and_interrupt_restore_all_settings(self):
        for failure in (RuntimeError('RPC'), KeyboardInterrupt()):
            with self.subTest(failure=failure):
                self.exercise(failure)

    def test_unverified_snapshot_never_changes_settings(self):
        instance = mock.MagicMock()
        guard = settings.StaticRenderSettings(instance, object(), {'a': 32})
        live = settings.replay.flashlight_live
        with mock.patch.object(live, 'get_player_controller'), \
                mock.patch.object(live, 'try_read_console_variable_int', return_value={}), \
                mock.patch.object(live, 'try_execute_console_command') as execute:
            with self.assertRaisesRegex(ValueError, 'Cannot snapshot'):
                guard.apply()
            guard.restore()
            execute.assert_not_called()
            self.assertEqual(instance.end_frame.call_count, 1)

    def test_restore_failure_is_not_silently_ignored(self):
        guard = settings.StaticRenderSettings(mock.MagicMock(), object(), {})
        guard.previous = {'a': 10, 'b': 0}
        with mock.patch.object(guard, '_set', side_effect=ValueError('failure')) as setter:
            with self.assertRaisesRegex(ValueError, 'did not restore'):
                guard.restore()
            self.assertEqual(setter.call_count, 2)
            self.assertTrue(guard.previous)


if __name__ == '__main__':
    unittest.main()
