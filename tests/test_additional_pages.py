"""Protect recovered music, PDF stream provenance and reviewed catalog links."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image

from test_capture_coverage import source_selection

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / f'metadata/{name}.json').read_text())


@unittest.skipUnless(shutil.which('pdfimages'), 'Poppler pdfimages is required')
class AdditionalCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book, cls.pages = read('book'), read('pages')
        cls.assembly = read('source-assembly')
        cls.recipe = json.loads(gzip.decompress((ROOT / cls.book['restoration']['recipe']).read_bytes()))
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        for label, path in [('assembled', cls.book['original']['file']),
                            ('additional', cls.assembly['additional']['file'])]:
            subprocess.run(['pdfimages', '-j', str(ROOT / path), str(cls.directory / label)],
                           check=True, capture_output=True)

    def test_every_native_jpeg_survives_assembly_in_recorded_order(self):
        images = sorted(self.directory.glob('assembled-*.jpg'))
        self.assertEqual(len(images), 47)
        self.assertEqual([r['pdf_page'] for r in self.assembly['pages']], list(range(1, 48)))
        for image, row, source in zip(images, self.assembly['pages'], self.recipe['sources']):
            with self.subTest(pdf_page=row['pdf_page']):
                checksum = hashlib.sha256(image.read_bytes()).hexdigest()
                self.assertEqual(checksum, row['jpeg_sha256'])
                self.assertEqual(checksum, source['sha256'])
                self.assertEqual(source['asset_id'], f'scan-{row["pdf_page"]:04d}')
                if row['input'] == 'additional':
                    supplied = self.directory / f'additional-{row["input_page"]-1:03d}.jpg'
                    self.assertEqual(image.read_bytes(), supplied.read_bytes())
        self.assertEqual([r['input_page'] for r in self.assembly['pages'] if r['input'] == 'previous'],
                         list(range(1, 44)))
        self.assertEqual([r['pdf_page'] for r in self.assembly['pages'] if r['input'] == 'additional'],
                         [14, 20, 26, 33])

    def test_recovered_headings_verses_and_final_staves_survive_selection(self):
        # Rectangles read independently from the upright native source images.
        # They span the heading through the last bass staff on each leaf,
        # including Consider Him's continuation and the worn No. 64 refrain.
        # The right-hand No. 39 rectangle also includes its permission footer.
        for spread, sequences, staff_counts in [
                (1, (26, 27), (10, 10)), (2, (38, 39), (10, 8)),
                (3, (50, 51), (10, 10)), (4, (64, 65), (10, 8))]:
            with Image.open(self.directory / f'additional-{spread-1:03d}.jpg') as image:
                source = image.convert('RGB').transpose(Image.Transpose.ROTATE_270)
            gray = np.asarray(source.convert('L'))
            for sequence, expected_staffs, box in zip(sequences, staff_counts,
                    [(450, 55, 1240, 1480), (1280, 55, 2090, 1480)]):
                page = self.pages[sequence-1]
                spec = self.recipe['pages'][page['id']]
                with self.subTest(sequence=sequence):
                    self.assertEqual(spec['rotate_clockwise'], 90)
                    self.assertEqual(spec['geometry']['staff_count'], expected_staffs)
                    selected, cleaned = source_selection(source, spec, self.recipe, page['id'])
                    x0, y0, x1, y1 = box
                    ink = gray[y0:y1, x0:x1] < 120
                    self.assertGreater(int(ink.sum()), 30000)
                    self.assertTrue(selected[y0:y1, x0:x1][ink].all(), 'Source print cropped or masked')
                    self.assertTrue((cleaned[y0:y1, x0:x1][ink] < 200).all(), 'Dark source print erased')


class BookIndexTests(unittest.TestCase):
    def test_continuation_and_remaining_gaps(self):
        pages = read('pages')
        entries = {e['id']: e for e in read('entries')}
        self.assertEqual(entries['e-024']['pages'], [p['id'] for p in pages[25:27]])
        self.assertEqual(entries['e-025']['pages'], [pages[26]['id']])
        for number, sequence in [(38, 38), (39, 39), (50, 50), (51, 51), (64, 64), (65, 65)]:
            self.assertEqual(entries[f'e-{number:03d}']['pages'], [pages[sequence-1]['id']])
        self.assertEqual({m['id'] for m in read('missing-content')},
                         {'p-absent-28-29', 'p-absent-89-92', 'p-absent-104-107'})
        self.assertNotIn('e-107', entries)
        self.assertEqual(len(entries), 111)

    def test_manifest_references_follow_preservation_metadata(self):
        pages = {p['id']: p for p in read('pages')}
        manifest, book = read('openpsalm-manifest'), read('book')
        assets = {a['id']: a for a in manifest['assets']}
        self.assertEqual(manifest['entries'], read('entries'))
        self.assertEqual([p['sequence'] for p in manifest['pages']], list(range(1, 96)))
        self.assertEqual([p['id'] for p in manifest['pages'] if p['master']], list(pages))
        self.assertEqual(assets['original-pdf']['sha256'], book['original']['sha256'])
        self.assertEqual(manifest['book']['rights']['original_sha256'], book['original']['sha256'])
        for page in manifest['pages']:
            if not page['master']:
                self.assertTrue(page['missing_reason'])
                self.assertEqual(page['images'], [])
                continue
            original = pages[page['id']]
            self.assertEqual(page['master']['path'], f'masters/{original["sequence"]:04d}.png')
            self.assertEqual(page['master']['rgb_sha256'], original['restored_rgb_sha256'])
            self.assertEqual([s['pdf_page'] for s in page['sources']], original['source_pdf_pages'])
            for asset_id in page['images']:
                asset = assets[asset_id]
                self.assertEqual(asset['source_sha256'], original['restored_rgb_sha256'])
                if asset['path'].startswith('pages/'):
                    self.assertEqual(asset['path'], original['file'])
                    self.assertEqual(asset['sha256'], original['sha256'])
        ids = {p['id'] for p in manifest['pages']}
        for entry in manifest['entries']:
            self.assertTrue(set(entry['pages']) <= ids)

    def test_catalog_review_covers_every_entry_and_does_not_match_title_collisions(self):
        entries = {e['id']: e for e in read('entries')}
        report = read('catalog-review')
        rows = {r['entry_id']: r for r in report['entries']}
        self.assertEqual(len(rows), len(report['entries']))
        self.assertEqual(set(rows), set(entries))
        for entry_id, entry in entries.items():
            row = rows[entry_id]
            self.assertEqual([w['work_id'] for w in entry['works']],
                             [] if row['work_id'] is None else [row['work_id']])
            self.assertTrue(row['evidence'])
            if row['work_id']:
                self.assertEqual(row['corpus_path'], f'{row["work_id"]}/song.toml')
                self.assertIn('/' + report['corpus']['commit'] + '/', row['corpus_url'])
                self.assertRegex(row['corpus_sha256'], r'^[a-f0-9]{64}$')
        for entry_id, target in [('e-002', 2044), ('e-065', 137), ('e-072', 498)]:
            self.assertEqual(rows[entry_id]['work_id'], target)
        for entry_id in ('e-024', 'e-031', 'e-064', 'e-070', 'e-090'):
            self.assertEqual(entries[entry_id]['works'], [])
        self.assertEqual(rows['e-024']['indexing_task'], 2077)
        self.assertEqual(rows['e-064']['indexing_task'], 2072)


if __name__ == '__main__':
    unittest.main()
