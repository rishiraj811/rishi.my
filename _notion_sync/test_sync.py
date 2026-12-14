import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).with_name('sync.py')
spec = importlib.util.spec_from_file_location('sync', path)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


def page(slug='a-test', section='thought'):
    return {'id':'12abcdef-1234-1234-1234-123456abcdef','properties':{
        'Title':{'title':[{'plain_text':'A "test"'}]},
        'Section':{'select':{'name':section}}, 'Date':{'date':{'start':'2026-12-15'}},
        'Slug':{'rich_text':[{'plain_text':slug}]}, 'Project link':{'url':None}}}

def block(kind, text):
    return {'id':'block1','type':kind,'has_children':False,kind:{'rich_text':[{'type':'text','plain_text':text,'annotations':{}}]}}

class PublishingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patch = patch.object(sync, 'ROOT', self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.addCleanup(self.temp.cleanup)
    def test_generate_and_update_with_stable_path(self):
        pending = {}
        with patch.object(sync, 'children', return_value=[block('paragraph','Hello')]):
            sync.build(page(), {}, pending)
        target = self.root / '_thought/2026-12-15-a-test.md'
        self.assertIn(target,pending)
        self.assertIn(b'notion_id:',pending[target])
        self.assertIn(b'Hello',pending[target])
        target.parent.mkdir()
        target.write_bytes(pending[target])
        existing = sync.collect_existing()
        with patch.object(sync, 'children', return_value=[]):
            sync.build(page(), existing, {})
            with self.assertRaisesRegex(ValueError,'changes the URL'):
                sync.build(page(slug='new-slug'), existing, {})
    def test_refuses_overwrite(self):
        p = self.root / '_thought/2026-12-15-a-test.md'
        p.parent.mkdir()
        p.write_text('Original')
        with self.assertRaisesRegex(ValueError, 'refusing to overwrite'):
            sync.build(page(), {}, {})
    def test_rejects_unsupported_blocks(self):
        with self.assertRaisesRegex(ValueError,'Unsupported Notion block'):
            sync.render([block('embed','')], {})
    def test_heading_and_links(self):
        self.assertEqual(sync.render([block('heading_2','Hello')], {}),'## Hello')
        text = {'type':'text','plain_text':'link','href':'https://example.com','annotations':{'bold':True}}
        self.assertEqual(sync.rich([text]),'[**link**](https://example.com)')
    def test_requires_safe_slug(self):
        with self.assertRaisesRegex(ValueError,'lowercase hyphenated slug'):
            sync.build(page('../bad'), {}, {})
    def test_two_pages_cannot_target_same_file(self):
        one = page()
        two = page(); two['id'] = '22abcdef-1234-1234-1234-123456abcdef'
        pending = {}
        with patch.object(sync, 'children', return_value=[]):
            sync.build(one, {}, pending)
            with self.assertRaisesRegex(ValueError, 'same output'):
                sync.build(two, {}, pending)

if __name__ == '__main__': unittest.main()
