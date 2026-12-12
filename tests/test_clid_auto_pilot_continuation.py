# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_auto_pilot as pilot


class PilotContinuationTests(unittest.TestCase):
    def test_new_generation_keeps_original_freeze_and_rejects_later_source_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root/'capture-input-freeze.json'
            pilot.write_json(original,{'identity':{'source':'original'}})
            saved = original.read_bytes()
            config = {'_run_root':directory}
            generation = {'identity':{'generation_id':'mall_warm64_v1'}}
            current = {'source':'continuation','acquisition_generation':generation['identity']}
            def source_identity(unused):
                config['_acquisition_generation'] = generation
                return current
            with mock.patch.object(pilot,'source_identity',side_effect=source_identity):
                self.assertEqual(pilot.freeze_inputs(config,'capture'),current)
                pilot.freeze_inputs(config,'capture')
            self.assertEqual(original.read_bytes(),saved)
            self.assertTrue((root/'capture-input-freeze-mall_warm64_v1.json').exists())
            with mock.patch.object(pilot,'source_identity',return_value={'source':'changed'}):
                with self.assertRaisesRegex(ValueError,'inputs changed'):
                    pilot.freeze_inputs(config,'capture')
            self.assertEqual(original.read_bytes(),saved)

    def test_continuation_cannot_replace_frozen_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {'_run_root':directory,'_acquisition_generation':{'identity':{'generation_id':'mall_warm64_v1'}}}
            with mock.patch.object(pilot,'source_identity',return_value={'source':'continuation'}):
                with self.assertRaisesRegex(ValueError,'discovery inputs'):
                    pilot.freeze_inputs(config,'discovery')
            self.assertEqual(list(Path(directory).iterdir()),[])

    def test_cli_passes_explicit_continuation_without_expanding_authorized_scope(self):
        config = {}
        with mock.patch.object(pilot,'load_config',return_value=config), mock.patch.object(pilot,'capture_phase') as capture:
            pilot.main(['--config','base.json','--phase','capture','--environments','shopping_mall_scene',
                        '--continuation','generation.json'])
        self.assertEqual(config['_continuation_path'],str(Path('generation.json').resolve()))
        capture.assert_called_once_with(config,['shopping_mall_scene'],pilot.DEFAULT_EDITOR,100)

    def test_final_audit_uses_strict_finalizer_once_and_preserves_failure(self):
        for succeeds in (True,False):
            with self.subTest(succeeds=succeeds), tempfile.TemporaryDirectory() as directory:
                config = {'_run_root':directory}
                writer = mock.Mock()
                result = {'state':'complete','scene_count':100}
                writer.finalize_dataset.return_value = result
                if not succeeds:
                    writer.finalize_dataset.side_effect = pilot.dataset.DatasetValidationError('Corrupt RAW')
                with mock.patch.object(pilot,'freeze_inputs'), mock.patch.object(pilot,'open_writer',return_value=writer) as opened, \
                        mock.patch.object(pilot,'load_state',return_value={}), \
                        mock.patch.object(pilot,'update_progress',return_value={'accepted_scene_count':100}) as progress, \
                        mock.patch.object(pilot.dataset,'audit_dataset') as duplicate_audit:
                    if succeeds:
                        pilot.audit_phase(config)
                        self.assertEqual(pilot.read_json(Path(directory)/'pilot-audit.json'),result)
                        self.assertEqual(progress.call_count,2)
                    else:
                        with self.assertRaisesRegex(pilot.dataset.DatasetValidationError,'Corrupt RAW'):
                            pilot.audit_phase(config)
                        self.assertFalse((Path(directory)/'pilot-audit.json').exists())
                        self.assertEqual(progress.call_count,1)
                    opened.assert_called_once_with(config,reconcile=False)
                    writer.finalize_dataset.assert_called_once_with()
                    duplicate_audit.assert_not_called()

    def test_engine_restart_preserves_partial_and_never_reuses_stale_warmup(self):
        for has_pixels in (True,False):
            with self.subTest(has_pixels=has_pixels), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                final = root/'dataset/shopping_mall_scene/new-scene'
                pending = final.with_name('.new-scene.in_progress')
                warmup = {'frames':64,'records':[{'transaction_identity':'old-engine'}]}
                assignment = {'environment_id':'shopping_mall_scene','scene_id':'new-scene',
                              'status':'pending','initial_capture_warmup':warmup}
                state = {'assignments':[assignment],'failures':[{'historic_failure':True}]}
                config = {'_run_root':directory,'_acquisition_generation':{'identity':{}}}
                writer = SimpleNamespace(scene_path=lambda *unused:final,manifest={'scenes':[]},_write_manifest=mock.Mock())
                if has_pixels:
                    pending.mkdir(parents=True)
                    (pending/'left.npy').write_bytes(b'immutable captured pixels')
                replaced = pilot.restart_pending_acquisition(config,writer,state,assignment)
                self.assertEqual(replaced,has_pixels)
                self.assertEqual(state['failures'],[{'historic_failure':True}])
                if has_pixels:
                    preserved = root/'quarantine/shopping_mall_scene/new-scene/left.npy'
                    self.assertEqual(preserved.read_bytes(),b'immutable captured pixels')
                    self.assertEqual(assignment['status'],'rejected')
                    self.assertFalse(pending.exists())
                else:
                    self.assertNotIn('initial_capture_warmup',assignment)
                    self.assertEqual(assignment['superseded_initial_capture_warmups'],[warmup])
                    self.assertEqual(assignment['status'],'pending')


if __name__ == '__main__':
    unittest.main()
