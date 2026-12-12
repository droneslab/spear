# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples'/'flashlight'))
import clid_auto_pilot as pilot


class PilotRuntimeContractTests(unittest.TestCase):
    def test_level_query_leaves_world_context_to_sdk_injection(self):
        library = mock.Mock()
        game = SimpleNamespace(get_unreal_object=mock.Mock(return_value=library))
        environment = SimpleNamespace(map_path='/Game/ASewerage/Maps/Sewerage')
        def reflected_call(function_name,args,**flags):
            # UnrealUtils::callFunction asserts when the world context is
            # supplied both by SDK injection and explicitly in args.
            self.assertNotIn('WorldContextObject',args)
            self.assertEqual(args,{'bRemovePrefixString':True})
            self.assertTrue(flags['as_value'])
            self.assertEqual(function_name,'GetCurrentLevelName')
            return 'Sewerage'
        library.call.side_effect = reflected_call
        outcome = pilot.verify_level(game,environment)
        self.assertTrue(outcome['accepted'])
        self.assertEqual(outcome['observed'],'Sewerage')
        game.get_unreal_object.assert_called_once_with(uclass='UGameplayStatics')

    def test_wrong_loaded_map_is_rejected(self):
        library = mock.Mock()
        library.call.return_value = 'SHOPPING_MALL'
        game = SimpleNamespace(get_unreal_object=mock.Mock(return_value=library))
        with self.assertRaisesRegex(RuntimeError,'map mismatch'):
            pilot.verify_level(game,SimpleNamespace(map_path='/Game/Museum/Maps/Demo'))

    def test_small_benchmark_limits_preserve_all_map_quotas(self):
        quotas = {'sewer':34,'museum':33,'shopping_mall_scene':33}
        self.assertEqual(pilot.limited_targets(quotas,3),{'sewer':1,'museum':1,'shopping_mall_scene':1})
        self.assertEqual(pilot.limited_targets(quotas,100),quotas)
        self.assertEqual(pilot.limited_targets(quotas,1000),quotas)


if __name__ == '__main__':
    unittest.main()
