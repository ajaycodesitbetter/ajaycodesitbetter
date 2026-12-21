from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import update_after_dark as app

SVG = '''<svg xmlns="http://www.w3.org/2000/svg">
<g><text x="0">Contributions</text><text x="23">Past Year</text><text x="34">Total</text></g>
<g><text x="2">Commits</text><text x="23">236</text><text x="34">639</text></g>
<g><text x="2">Pull Requests</text><text x="23">32</text><text x="34">33</text></g>
<g><text x="2">Contributed To</text><text x="23">5</text></g></svg>'''


class StatsTests(unittest.TestCase):
    def read(self, content):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'contribs.svg'
            path.write_text(content)
            return app.read_contributions(path)

    def test_selects_past_year_not_total(self):
        self.assertEqual(self.read(SVG), {'commits':236, 'pull_requests':32, 'repositories_contributed_to':5})

    def test_supports_thousands_and_zero(self):
        self.assertEqual(self.read(SVG.replace('>236<', '>1,236<').replace('>32<', '>0<'))['commits'], 1236)
        self.assertEqual(self.read(SVG.replace('>32<', '>0<'))['pull_requests'], 0)

    def test_missing_ambiguous_and_malformed_counts_fail(self):
        for sample in (SVG.replace('Past Year','Unknown'), SVG.replace('>32<','>N/A<'),
                       SVG.replace('>236<','>23,6<'), SVG.replace('>32<','>0<').replace('>33<','>0<').replace('x="34"', 'x="23"'),
                       '<!DOCTYPE svg>' + SVG):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                self.read(sample)

    def test_rejects_incomplete_and_invalid_search(self):
        self.assertEqual(app.parse_search({'total_count':14,'incomplete_results':False}),14)
        for data in ({'total_count':14,'incomplete_results':True},{'total_count':14},{'total_count':True,'incomplete_results':False}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                app.parse_search(data)

    def test_render_failure_keeps_last_good_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            original=b'last good version'
            for name in app.OUTPUTS:
                (root/name).write_bytes(original)
            with mock.patch.object(app, 'render', side_effect=ValueError('invalid GIF')):
                with self.assertRaisesRegex(ValueError,'invalid GIF'):
                    app.publish({'commits':11},root,force=True)
            for name in app.OUTPUTS:
                self.assertEqual((root/name).read_bytes(),original)

    def test_larger_count_resizes_without_overlap(self):
        size=app.fitted_size('999,999,999',249)
        self.assertLess(size,114)
        self.assertLessEqual(app.bold(size).getlength('999,999,999'),249)


if __name__ == '__main__':
    unittest.main()
