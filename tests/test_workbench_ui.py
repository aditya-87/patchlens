"""Verify the markup and API data the workbench needs, even without Node."""
from collections import Counter
from html.parser import HTMLParser
from unittest import TestCase
from xml.etree import ElementTree

from lens.web import app
from tests.local_client import LocalClient


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.duplicates = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        key = attrs.get('id')
        if key:
            if key in self.ids:
                self.duplicates.add(key)
            self.ids[key] = attrs


class WorkbenchUI(TestCase):
    def setUp(self):
        self.client = LocalClient(app)
        self.data = self.client.get('/api/workbench').json()

    def test_phone_styles_are_scoped(self):
        css = self.client.get('/assets/style.css').text
        self.assertEqual(css.count('{'), css.count('}'))
        self.assertRegex(css, r'@media\s*\(max-width:\s*550px\)\s*\{\s*'
                              r'\.status,small,#position\s*\{display:none')

    def test_tab_icon(self):
        self.assertIn('rel="icon" href="/favicon.ico"', self.client.get('/').text)
        icon = self.client.get('/favicon.ico')
        self.assertEqual(icon.status_code, 200)
        self.assertEqual(icon.headers['content-type'], 'image/svg+xml')
        self.assertEqual(ElementTree.fromstring(icon.content).tag, '{http://www.w3.org/2000/svg}svg')

    def test_controls_and_targets(self):
        controls = Controls()
        controls.feed(self.client.get('/').text)
        self.assertFalse(controls.duplicates)
        for key in ('prev', 'next', 'severity', 'search'):
            self.assertTrue(controls.ids[key]['aria-label'])
        for attrs in controls.ids.values():
            for name in ('aria-controls', 'aria-labelledby'):
                for target in attrs.get(name, '').split():
                    self.assertIn(target, controls.ids)
        self.assertIn('hidden', controls.ids['tools'])
        self.assertIn('disabled', controls.ids['copy'])

    def test_catalog_has_searchable_text_for_each_rule(self):
        for code, row in self.data['rules'].items():
            with self.subTest(code=code):
                for field in ('title', 'reason', 'fix', 'test'):
                    self.assertTrue(row[field].strip())
                self.assertIn(row['severity'], ('style', 'error', 'warning'))

    def test_student_example_matches_filters_and_navigation(self):
        source = self.data['examples']['report']
        result = self.client.post('/api/review', json={'source': source, 'check_names': True}).json()
        rows = result['findings']
        self.assertEqual(Counter(r['severity'] for r in rows), {'error': 3, 'warning': 6, 'style': 1})
        self.assertEqual([r['line'] for r in rows if r['severity'] == 'error'], [28, 39, 48])
        for row in rows:
            self.assertEqual(self.data['rules'][row['code']]['severity'], row['severity'])

    def test_empty_original_matches_full_file(self):
        body = {'source': self.data['examples']['report'], 'check_names': True}
        full = self.client.post('/api/review', json=body).json()
        blank = self.client.post('/api/review', json={**body, 'before': '  \n'}).json()
        for key in ('findings', 'filtered', 'changed'):
            self.assertEqual(blank[key], full[key])
