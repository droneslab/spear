# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import clid_auto_pilot as pilot


class PilotHeadroomTests(unittest.TestCase):
    def check_room(self, ceiling_gap):
        class Probe:
            def __init__(self, *args, **kwargs):
                pass
            def check(self, name, candidate, thresholds):
                if name == 'ceiling_enclosure':
                    return True,{'contract':pilot.capture.INTERIOR_EVIDENCE_CONTRACT,
                                 'ceiling':{'distance_cm':ceiling_gap}}
                else:
                    return True,{}
        with patch.object(pilot.capture,'RecordedPathRuntimeEvidence',Probe):
            return pilot.revalidate_candidate(None,None,{},100)

    def test_service_void_is_rejected_and_full_room_is_accepted(self):
        with self.assertRaisesRegex(ValueError,'room headroom'):
            self.check_room(40)
        gates,interior = self.check_room(150)
        self.assertTrue(gates['room_headroom']['accepted'])
        self.assertEqual(gates['room_headroom']['evidence']['observed_floor_to_ceiling_cm'],250)


if __name__ == '__main__':
    unittest.main()
