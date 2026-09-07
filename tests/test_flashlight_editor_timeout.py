import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'examples/flashlight')]
spec = importlib.util.spec_from_file_location('timeout_flashlight_run', ROOT/'examples/flashlight/run.py')
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)


class EditorTimeoutTests(unittest.TestCase):
    def config(self, editor=True, seconds=None):
        argv = ['--editor', '--editor-executable', sys.executable,
                '--editor-uproject', str(ROOT/'cpp/unreal_projects/SpearSim/SpearSim.uproject'),
                '--editor-launch-mode', 'game'] if editor else []
        args = live.parse_args(argv)
        if seconds is None:
            return live.build_config(args)
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)/'timeout.yaml'
            config.write_text(f'SPEAR:\n  INSTANCE:\n    CLIENT_INTERNAL_TIMEOUT_SECONDS: {seconds}\n')
            return live.build_config(args, user_config_files=[str(config)])

    def test_editor_uses_finite_sixty_second_timeout(self):
        self.assertEqual(self.config().SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS, 60.0)

    def test_editor_preserves_longer_configured_timeout(self):
        self.assertEqual(self.config(seconds=120.0).SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS, 120.0)

    def test_packaged_default_stays_two_seconds(self):
        self.assertEqual(self.config(editor=False).SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS, 2.0)

    def test_packaged_override_is_preserved(self):
        self.assertEqual(self.config(editor=False,seconds=15.0).SPEAR.INSTANCE.CLIENT_INTERNAL_TIMEOUT_SECONDS, 15.0)


if __name__ == '__main__':
    unittest.main()
