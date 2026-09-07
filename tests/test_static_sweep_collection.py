from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import static_sweep_collection as collection


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def scene(self, name, status='complete', audit=True, viewer=True):
        path = self.root/name
        path.mkdir()
        doc = dict(contract=collection.CONTRACT, status=status)
        if audit:
            doc['audit'] = dict(verdict='pass', raw_images=110)
        (path/'manifest.json').write_text(json.dumps(doc))
        if viewer:
            (path/'index.html').write_text('existing scene viewer')
        return path

    def test_only_complete_recorded_audits_with_viewers_are_selectable(self):
        complete = self.scene('scene_01')
        self.scene('scene_02', status='in_progress')
        self.scene('scene_03', status='failed')
        self.scene('scene_04', audit=False)
        self.scene('scene_05', viewer=False)
        before = (complete/'manifest.json').read_bytes()
        page = collection.write_collection(self.root).read_text()
        self.assertEqual(page.count('<option '), 1)
        self.assertIn('scene_01/index.html', page)
        self.assertIn('4 unavailable captures', page)
        self.assertEqual(before, (complete/'manifest.json').read_bytes())
        self.assertEqual((complete/'index.html').read_text(), 'existing scene viewer')

    def test_rebuild_and_empty_collection(self):
        self.assertIn('No completed scene viewers', collection.write_collection(self.root).read_text())
        self.scene('scene_01')
        self.assertIn('<option ', collection.write_collection(self.root).read_text())

    def test_unrelated_index_is_preserved(self):
        target = self.root/'index.html'
        target.write_text('user page')
        with self.assertRaisesRegex(ValueError, 'unrelated'):
            collection.write_collection(self.root)
        self.assertEqual(target.read_text(), 'user page')

    def test_individual_capture_is_not_a_collection(self):
        scene = self.scene('scene_01')
        with self.assertRaisesRegex(ValueError, 'collection parent'):
            collection.write_collection(scene)

    def test_nas_and_symlinked_nas_are_rejected(self):
        for destination in (Path('/mnt/share/nas'), Path('/mnt/share/nas/example')):
            with self.assertRaisesRegex(ValueError, 'NAS is read-only'):
                collection.write_collection(destination)
        alias = self.root/'nas_alias'
        alias.symlink_to('/mnt/share/nas')
        with self.assertRaisesRegex(ValueError, 'NAS is read-only'):
            collection.write_collection(alias)

    def test_symlink_viewer_and_collection_target_are_not_followed(self):
        scene = self.scene('scene_01', viewer=False)
        (scene/'index.html').symlink_to('/mnt/share/nas/anything.html')
        self.assertNotIn('<option ', collection.write_collection(self.root).read_text())
        (self.root/'index.html').unlink()
        (self.root/'index.html').symlink_to('/mnt/share/nas/anything.html')
        with self.assertRaisesRegex(ValueError, 'unrelated'):
            collection.write_collection(self.root)

    def test_untrusted_names_are_escaped_and_bad_manifests_reported(self):
        self.scene('scene_<img onerror="x">')
        malformed = self.root/'scene_bad'
        malformed.mkdir()
        (malformed/'manifest.json').write_text('{')
        page = collection.write_collection(self.root).read_text()
        self.assertNotIn('<img onerror=', page)
        self.assertIn('&lt;img', page)
        self.assertIn('%3Cimg', page)
        self.assertIn('unreadable manifest', page)


if __name__ == '__main__':
    unittest.main()
