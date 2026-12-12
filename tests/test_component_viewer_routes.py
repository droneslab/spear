# Copyright (c) 2025 The SPEAR Development Team
# Copyright (c) 2022 Intel
import pathlib
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'examples/flashlight'))
import clid_component_reconstruction as comparison
import clid_pilot_viewer as viewer


class ViewerRoutesTests(unittest.TestCase):
    def test_nested_dashboard_images_and_traversal(self):
        class Base:
            def reply(self, value, content_type=None, status=200):
                self.response = (value,content_type,status)
        handlers = []
        class Server:
            def __init__(self,address,handler):
                handlers.append(handler)
            def serve_forever(self):
                pass
        with tempfile.TemporaryDirectory() as temporary:
            root = pathlib.Path(temporary)/'reports'
            folder = root/'jobs/example'
            folder.mkdir(parents=True)
            (folder/'index.html').write_text('dashboard')
            (folder/'left-reference.jpg').write_bytes(b'jpeg')
            (root.parent/'private.json').write_text('private')
            args = SimpleNamespace(output=root,dataset_root=root,bind='127.0.0.1',port=0)
            with mock.patch.object(viewer,'PilotStore'), mock.patch.object(viewer,'handler_for',return_value=Base), mock.patch.object(comparison,'ThreadingHTTPServer',Server):
                comparison.serve(args)
            handler = handlers[0].__new__(handlers[0])
            for path,data,mime in [('/comparison/jobs/example/',b'dashboard','text/html; charset=utf-8'),('/comparison/jobs/example/left-reference.jpg?i=2',b'jpeg','image/jpeg')]:
                handler.path = path
                handler.do_GET()
                self.assertEqual(handler.response,(data,mime,200))
            for path in ('/comparison/../private.json','/comparison/%2e%2e/private.json'):
                handler.path = path
                handler.do_GET()
                self.assertEqual(handler.response[2],404)


if __name__ == '__main__':
    unittest.main()
