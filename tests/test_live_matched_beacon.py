import unittest
from unittest import mock
from tests.test_flashlight_editor_timeout import live


class LiveMatchedBeaconTests(unittest.TestCase):
    def test_matched_defaults_and_linear_endpoints(self):
        args = live.parse_args(['--matched-beacon'])
        self.assertEqual(args.flashlight_profile, 'beacon_physical_60')
        self.assertEqual(args.live_lighting_mode, 'realistic')
        self.assertEqual((args.intensity, args.intensity_max), (3400, 3400))
        self.assertEqual(live.live_beacon_intensity(args, 0), 0)
        self.assertEqual(live.live_beacon_intensity(args, 1700), 1700)

    def test_fitted_curve_used_for_trigger_output(self):
        args = live.parse_args(['--matched-beacon', '--intensity', '1700'])
        args.live_power_response = {'curve': {
            'contract': 'spear.beacon_power_response.v1', 'center_cd': 3400,
            'commands_percent': list(range(0, 101, 10)),
            'output_fractions': [(x / 100) ** 2 for x in range(0, 101, 10)]},
            'source_sha256': 'a' * 64}
        spot = mock.Mock()
        with mock.patch.object(live, 'get_input_axis_value', return_value=0), \
                mock.patch.object(live, 'compute_live_flashlight_intensity',
                                  return_value={'intensity': 1700, 'changed': True}):
            live.update_live_flashlight_intensity_from_triggers(None, spot, 1600, 1, args)
        spot.SetIntensity.assert_called_once_with(NewIntensity=850)

    def test_runtime_applies_and_verifies_same_ies_as_capture(self):
        args = live.parse_args(['--matched-beacon'])
        spot = mock.Mock()
        spot.get_property_value.side_effect = [88., 89.]
        with mock.patch.object(live.matched_beacon, 'apply', return_value=('profile', 'hash', 'asset')) as apply, \
                mock.patch.object(live.matched_beacon, 'readback', return_value={}) as readback, \
                mock.patch.object(live.matched_beacon, 'require_cones') as cones:
            evidence = live.apply_live_matched_beacon('game', spot, args)
        apply.assert_called_once_with('game', spot, live.matched_beacon.ASSET)
        readback.assert_called_once_with(spot, 'profile', 'hash', 'asset')
        cones.assert_called_once()
        self.assertEqual(evidence['output_candela'], 3400)
        spot.SetIntensity.assert_called_once_with(NewIntensity=3400)

    def test_legacy_output_unchanged(self):
        args = live.parse_args([])
        self.assertEqual(live.live_beacon_intensity(args, 12000), 12000)


if __name__ == '__main__':
    unittest.main()
