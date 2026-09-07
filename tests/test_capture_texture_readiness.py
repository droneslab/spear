from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
from capture_texture_readiness import CaptureTextureReadiness


class ReadinessTests(unittest.TestCase):
    def test_preparation_finishes_compilation_then_warms_view(self):
        instance=Mock(); instance.begin_frame.side_effect=lambda:nullcontext()
        instance.end_frame.side_effect=lambda **kw:nullcontext()
        settings=CaptureTextureReadiness(instance,Mock()); settings.pc=Mock()
        session=Mock(); pose={'id':'test'}
        with patch('capture_texture_readiness.live.try_execute_console_command',return_value=True) as command:
            result=settings.prepare(session,pose)
        self.assertEqual(command.call_args.kwargs['command'],'Editor.AsyncTextureCompilationFinishAll')
        self.assertTrue(result['finish_compilation_command_returned'])
        session.warmup.assert_called_once_with(pose,30)
        self.assertEqual(settings.values['Editor.AsyncTextureCompilation'],0)
        self.assertEqual(settings.values['r.Streaming.FullyLoadUsedTextures'],1)


if __name__=='__main__': unittest.main()
