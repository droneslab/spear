from pathlib import Path
import sys
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import matched_beacon as beam


class MatchedBeamTests(unittest.TestCase):
    def valid(self):
        return dict(contract=beam.CONTRACT,asset=beam.ASSET,asset_sha256='a'*64,
            ies_identity_verified=True,use_ies_brightness=False,texture_multiplier=1.,
            imported_brightness=3400.,sensor_response_applied=False)

    def test_original_and_matched_cones_cannot_be_confused(self):
        original=dict(actual_inner_half_angle_degrees=26.,actual_outer_half_angle_degrees=30.)
        beam.require_cones(original)
        with self.assertRaises(ValueError):
            beam.require_cones(dict(original,matched_beacon=self.valid()))
        beam.require_cones(dict(actual_inner_half_angle_degrees=88.,actual_outer_half_angle_degrees=89.,matched_beacon=self.valid()))

    def test_wrong_texture_or_energy_normalization_is_rejected(self):
        for key,value in [('asset','other'),('texture_multiplier',2),('use_ies_brightness',True),
                          ('ies_identity_verified',False),('sensor_response_applied',True),('asset_sha256','bad')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                beam.validate(dict(self.valid(),**{key:value}))

    def test_historical_v1_remains_auditable(self):
        beam.validate(dict(self.valid(),asset='/Game/SpearCalibration/BeaconMatchedCandidate_v1.BeaconMatchedCandidate_v1'))
        self.assertIn('Candidate_v2',beam.ASSET)
        asset='/Game/SpearCalibration/BeaconMatchedCandidate_v1.BeaconMatchedCandidate_v1'
        self.assertEqual(beam.asset_file(asset).name,'BeaconMatchedCandidate_v1.uasset')
        record=dict(self.valid(),asset=asset,asset_sha256=beam.hashlib.sha256(beam.asset_file(asset).read_bytes()).hexdigest())
        beam.verify_recorded_asset(record)

    def test_runtime_pointer_identity_is_checked(self):
        spot=mock.Mock(); profile=mock.Mock(); profile.uobject=123
        spot.get_property_value.side_effect=[456]
        with self.assertRaisesRegex(ValueError,'identity'):
            beam.readback(spot,profile,'a'*64)
        spot.get_property_value.side_effect=[123,False]
        profile.get_property_value.side_effect=[1.,3400.]
        self.assertTrue(beam.readback(spot,profile,'a'*64)['ies_identity_verified'])


if __name__=='__main__': unittest.main()
