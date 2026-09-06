import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'examples/flashlight')]
import sewer_capture_quality as quality
import sewer_stereo_raw as stereo
import render_sewer_static_stereo_raw as runner


def policy():
    args = runner.parse_args(['--stage', 'chart-preflight', '--output-dir', '/tmp/unused',
                              '--user-config', 'unused.yaml', '--capture-binary', '/unused/UnrealEditor'])
    return runner._resolved_capture_policy(args)


class QualityTests(unittest.TestCase):
    def test_active_config_is_not_remerged_for_dependency_binding(self):
        args = SimpleNamespace(user_config=['normalized.yaml'], capture_binary='/wrong/UnrealEditor')
        config = SimpleNamespace(SPEAR=SimpleNamespace(LAUNCH_MODE='editor',
            INSTANCE=SimpleNamespace(EDITOR_EXECUTABLE='/actual/UnrealEditor')))
        with mock.patch.object(runner.spear, 'get_config', side_effect=AssertionError('must not remerge')) as get:
            with self.assertRaisesRegex(ValueError, 'configured source UnrealEditor'):
                runner._render_dependencies(args, config=config)
            get.assert_not_called()

    def test_bounded_sampling_and_interactive_qualification_arguments(self):
        common = ['--stage', 'preflight', '--output-dir', '/tmp/unused',
            '--user-config', 'unused', '--capture-binary', 'unused', '--diagnostic-location', 'corridor']
        self.assertEqual(runner.parse_args(common + ['--diagnostic-native-frames', '1536']).diagnostic_native_frames, 1536)
        args = runner.parse_args(common + ['--diagnostic-interactive-sweep', '--static-samples', '256', '--temporal-ao-quality'])
        self.assertTrue(args.diagnostic_interactive_sweep)
        self.assertEqual(args.static_samples, 256)
        for extra in (['--diagnostic-native-frames', '1537'],
                      ['--diagnostic-interactive-sweep', '--diagnostic-native-frames', '10'],
                      ['--diagnostic-interactive-sweep', '--bilinear-probe-quality']):
            with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
                runner.parse_args(common + extra)

    def test_diagnostic_cannot_be_used_as_production_preflight(self):
        with self.assertRaises(SystemExit):
            runner.parse_args(['--stage', 'chart-preflight', '--output-dir', '/tmp/unused',
                '--user-config', 'unused', '--capture-binary', 'unused', '--diagnostic-location', 'corridor'])
        with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
            runner.parse_args(['--stage','preflight','--output-dir','/tmp/unused',
                '--user-config','unused','--capture-binary','unused','--diagnostic-native-frames','96'])
        with mock.patch('sys.stderr'), self.assertRaises(SystemExit):
            runner.parse_args(['--stage','preflight','--output-dir','/tmp/unused',
                '--user-config','unused','--capture-binary','unused','--diagnostic-disable-volumetric-fog'])
        args = runner.parse_args(['--stage','preflight','--output-dir','/tmp/unused',
            '--user-config','unused','--capture-binary','unused','--diagnostic-native-frames','24',
            '--diagnostic-location','corridor','--diagnostic-disable-volumetric-fog'])
        self.assertEqual(runner._resolved_capture_policy(args)['offline_lumen_cvars'],{'r.VolumetricFog':0})

    def test_offline_quality_does_not_change_physical_light_policy(self):
        args = runner.parse_args(['--stage', 'preflight', '--output-dir', '/tmp/unused',
            '--user-config', 'unused', '--capture-binary', 'unused', '--offline-lumen-quality'])
        p = runner._resolved_capture_policy(args)
        self.assertEqual(p['physical_light_properties'], policy()['physical_light_properties'])
        self.assertEqual(p['offline_lumen_cvars'], quality.OFFLINE_CVARS)
        dense = runner.parse_args(['--stage', 'preflight', '--output-dir', '/tmp/unused',
            '--user-config', 'unused', '--capture-binary', 'unused', '--dense-lumen-quality'])
        d = runner._resolved_capture_policy(dense)
        self.assertEqual(d['offline_lumen_cvars'],quality.DENSE_OFFLINE_CVARS)
        for key in p:
            if key != 'offline_lumen_cvars':
                self.assertEqual(p[key],d[key])
        temporal = runner.parse_args(['--stage', 'preflight', '--output-dir', '/tmp/unused',
            '--user-config', 'unused', '--capture-binary', 'unused', '--temporal-ao-quality'])
        t = runner._resolved_capture_policy(temporal)
        self.assertEqual(t['offline_lumen_cvars'],quality.TEMPORAL_AO_CVARS)
        for key in p:
            if key != 'offline_lumen_cvars':
                self.assertEqual(p[key],t[key])
        bilinear = runner.parse_args(['--stage', 'preflight', '--output-dir', '/tmp/unused',
            '--user-config', 'unused', '--capture-binary', 'unused', '--bilinear-probe-quality'])
        b = runner._resolved_capture_policy(bilinear)
        self.assertEqual(b['offline_lumen_cvars'],quality.BILINEAR_PROBE_CVARS)
        for key in p:
            if key != 'offline_lumen_cvars':
                self.assertEqual(p[key],b[key])

    def test_adaptive_settling_waits_and_caps(self):
        p = policy()
        p.update(lumen_settle_captures=3, max_settle_captures=8)
        values = iter([1., 2., 3., 4., 4., 4.])
        def capture():
            pixels = np.full((4, 4, 3), next(values))
            return ({e: pixels for e in ('left', 'right')}, {}, {})
        progress = mock.Mock()
        window, evidence = quality.converge(capture, p, progress)
        self.assertEqual(evidence['captures'], 6)
        self.assertEqual([call.args[0] for call in progress.call_args_list],[3,4,5,6])
        self.assertEqual(len(window), 3)
        counter = iter(range(100))
        with self.assertRaisesRegex(ValueError, 'did not converge after 8'):
            quality.converge(lambda: ({e: np.full((4, 4, 3), next(counter))
                                      for e in ('left', 'right')}, {}, {}), p)

    def test_nan_and_dark_drift_fail(self):
        a = np.full((4, 4, 3), .01)
        self.assertFalse(quality.stable(quality.metrics(a, a * 1.3), policy()))
        with self.assertRaisesRegex(ValueError, 'Invalid convergence'):
            quality.metrics(a, a * np.nan)

    def test_world_time_and_parent_join_not_verdict_flags(self):
        records = []
        for power in (0, 100):
            records.append(dict(location='a', power_percent=power,
                world_times={e: dict(state='verified', actual=0.) for e in ('left', 'right')},
                transaction_identity=power, engine_frame_identities={'left': power, 'right': power},
                actual_eye_transforms={}, actual_light_transform={}))
        m = dict(geometry_evidence=dict(records=records),
                 freeze_evidence=dict(verified=True, world_times=[r['world_times'] for r in records]),
                 parents=[dict(capture_provenance=copy.deepcopy(r)) for r in records])
        quality.require_frozen(m)
        changed = copy.deepcopy(m)
        changed['geometry_evidence']['records'][1]['world_times']['left']['actual'] = 54.
        with self.assertRaisesRegex(ValueError, 'World time advanced'):
            quality.require_frozen(changed)
        changed = copy.deepcopy(m)
        changed['parents'][0]['capture_provenance']['transaction_identity'] = 123
        with self.assertRaisesRegex(ValueError, 'does not join geometry'):
            quality.require_frozen(changed)

    def test_photometry_reads_bounce_range_source_and_inverse_square(self):
        quality.require_light(quality.LIGHT_PROPERTIES)
        for key in quality.LIGHT_PROPERTIES:
            changed = dict(quality.LIGHT_PROPERTIES)
            changed[key] = None
            with self.assertRaisesRegex(ValueError, key):
                quality.require_light(changed)

    def test_profile_and_capture_helpers_bound_but_viewer_body_not_bound(self):
        p = policy()
        for name in ('flashlight_profiles.json', 'flashlight_profiles.py', 'render_lumen_raw_path.py',
                     'run.py', 'render_recorded_path.py', 'run_orbit_collection.py', 'sewer_capture_quality.py'):
            self.assertIn('examples/flashlight/' + name, p['implementation_sha256'])
        original = Path.read_text
        def altered(path, *args, **kwargs):
            text = original(path, *args, **kwargs)
            if path == Path(stereo.__file__):
                text = text.replace('Sewer stereo RAW viewer', 'Pure display wording changed')
            return text
        with mock.patch.object(Path, 'read_text', altered):
            self.assertEqual(p, policy())

    def test_preview_is_full_size_unit_gain_and_mask_only_raw_saturation(self):
        raw = np.full((24, 32), 8192, dtype=np.uint16)
        preview = cv2.imdecode(np.frombuffer(stereo._preview_png(raw), np.uint8), cv2.IMREAD_UNCHANGED)
        self.assertEqual(preview.shape, (24, 32, 3))
        self.assertLess(int(preview.max()), 110)
        raw[5, 6] = 65535
        mask = cv2.imdecode(np.frombuffer(stereo._preview_png(raw, True), np.uint8), cv2.IMREAD_UNCHANGED)
        self.assertEqual(np.count_nonzero(mask[..., 3]), 1)
        self.assertEqual(mask[5, 6].tolist(), [255, 0, 255, 255])

    def test_browser_legacy_label_dynamic_power_range_no_raw_modification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'manifest.json').write_text(json.dumps(dict(dataset_name='test',
                locations=[dict(id='scene', label='Scene')], light_levels_percent=[0, 100],
                contract_version='spear.sewer_static_stereo_raw.v1')))
            hashes = {}
            for power in (0, 100):
                folder = root / 'scene' / f'P{power / 100:.2f}'
                folder.mkdir(parents=True)
                for exposure in stereo.EXPOSURES_US:
                    for eye in ('left', 'right'):
                        path = folder / (stereo.canonical_stem('test_scene', power, exposure, eye) + '.npy')
                        np.save(path, np.full((8, 8), 8192, dtype=np.uint16))
                        hashes[path] = stereo.sha256_file(path)
            page = stereo.write_browser(root).read_text()
            self.assertIn('powers.length-1', page)
            self.assertIn('Legacy v1 captures lack', page)
            self.assertIn('previews_v2/', page)
            self.assertIn('default 1× brightness', page)
            self.assertEqual(hashes, {p: stereo.sha256_file(p) for p in hashes})

    def test_new_audit_rejects_legacy_before_expensive_io(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'manifest.json').write_text(json.dumps(dict(
                status='complete', contract_version='spear.sewer_static_stereo_raw.v1')))
            with self.assertRaisesRegex(ValueError, 'legacy data lacks'):
                stereo.audit_dataset(root)

    def test_quality_audit_recomputes_pixels_and_requires_matrix(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            p = policy()
            def artifact(name, value=1.):
                path = root / (name + '.npy')
                np.save(path, np.full((4, 4, 3), value, dtype='<f2'))
                sha = stereo.sha256_file(path)
                return dict(warped=path.name, warped_sha256=sha,
                            renderer_original=path.name, renderer_original_sha256=sha)
            states, parents, repeats = [], [], []
            for power in (0, 100):
                for sweep in ('ascending', 'descending'):
                    groups = {str(i): {e: artifact(f'{power}_{sweep}_{i}_{e}')
                              for e in ('left', 'right')} for i in range(3)}
                    states.append(dict(location='a', power_percent=power, sweep=sweep,
                                       artifacts=groups, captures=6, runtime_records=[dict(
                                           location='a', power_percent=power,
                                           actual_light_properties=quality.LIGHT_PROPERTIES,
                                           world_times={e: dict(state='verified', actual=0.) for e in ('left', 'right')}) for _ in range(3)]))
                    if sweep == 'ascending':
                        for eye in ('left', 'right'):
                            f = groups['2'][eye]
                            parents.append(dict(parent=f['warped'], parent_sha256=f['warped_sha256'],
                                capture_provenance=dict(location='a', power_percent=power, eye=eye)))
                    else:
                        repeats.append(dict(location='a', power_percent=power, artifacts=groups['2']))
            m = dict(resolved_capture_policy=p, locations=[dict(id='a')], light_levels_percent=[0, 100],
                convergence_evidence=states, parents=parents, repeat_evidence=repeats,
                geometry_evidence=dict(records=[dict(world_times={e: dict(actual=0.) for e in ('left', 'right')})]),
                texture_warmup_evidence=[dict(location='a', frames=30)],
                residual_lighting_evidence=dict(records=[dict(location='a', artifacts=dict(
                    off_reference={e: artifact('dark_'+e) for e in ('left', 'right')}))]))
            stereo.audit_quality_evidence(root, m)
            altered = copy.deepcopy(m)
            altered['convergence_evidence'][0]['artifacts']['1']['left'] = artifact('poison', 2.)
            with self.assertRaisesRegex(ValueError, 'did not converge'):
                stereo.audit_quality_evidence(root, altered)
            altered = copy.deepcopy(m)
            altered['repeat_evidence'].pop()
            with self.assertRaisesRegex(ValueError, 'Incomplete reverse sweep'):
                stereo.audit_quality_evidence(root, altered)
            # Even an unchanged pixel array must retain its recorded identity.
            altered = copy.deepcopy(m)
            altered['residual_lighting_evidence']['records'][0]['artifacts']['off_reference']['left']['warped_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                stereo.audit_quality_evidence(root, altered)


if __name__ == '__main__':
    unittest.main()
