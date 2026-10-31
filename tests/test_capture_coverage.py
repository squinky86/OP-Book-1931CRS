"""Visible ink in both layers of the supporting capture must survive selection.

These landmarks were read directly from the immutable scan, independently of
the restoration's crop or geometric controls. In particular, partial verses at
the torn seam matter even though they cannot provide complete staff controls.
"""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from restore_cleanup import cleanup, gutter_polygon, polygon_mask


# Native, full-capture coordinates: left/top inclusive, right/bottom exclusive.
# Each rectangle contains source print, not just an expected blank margin.
LANDMARKS = {
    'p-ec0148267a0c': {
        'upper Wonderful Jesus title': [600, 95, 1200, 185],
        'upper opening notes and key': [240, 205, 1100, 320],
        'upper second-system verses': [250, 735, 1250, 870],
        'torn-seam Fear-less verse beginning': [250, 1135, 500, 1185],
        'torn-seam Mak-ing verse beginning': [250, 1182, 420, 1228],
        'torn-seam This verse beginning': [250, 1228, 330, 1273],
        'exposed text immediately below tear': [300, 1250, 440, 1305],
        'lower washed-in-the-blood refrain': [500, 1325, 1250, 1395],
        'lower final bass staff': [480, 2090, 1220, 2170],
        'lower Spiritual Songs permission credit': [300, 2170, 770, 2225],
    },
    'p-9396357ed40c': {
        'upper I Will Trade title': [1500, 45, 2500, 115],
        'upper opening verses': [1450, 300, 2500, 420],
        'upper verse endings above exposed refrain': [1460, 710, 2550, 820],
        'upper closing bass staff at seam': [1450, 840, 2550, 930],
        'lower exposed refrain heading and opening staff': [1520, 955, 2540, 1090],
        'lower satisfied refrain words': [1650, 1150, 2450, 1260],
        'lower final lyric line': [1550, 1850, 2570, 1915],
        'lower final bass staff': [1500, 1940, 2520, 2050],
    },
}


def source_selection(source, spec, recipe, page_id):
    """Return source-coordinate permission and cleaned pixels before geometry."""
    crop_box = spec['crop']
    crop = source.crop(crop_box)
    allowed = np.full((crop.height, crop.width), 255, np.uint8)
    if spec['method'] == 'music':
        boundary = spec['boundary']
        if boundary.get('page_polygon'):
            page_mask = polygon_mask(crop.size, boundary['page_polygon'])
            allowed = np.minimum(allowed, page_mask)
            crop = Image.composite(crop, Image.new('RGB', crop.size, 'white'), Image.fromarray(page_mask))
        polygon = gutter_polygon(crop.size, spec['side'], boundary.get('gutter_points'), crop_box)
        regions = boundary.get('preserve_regions')
        bounds = boundary.get('content_bounds')
        remove_finger = boundary.get('remove_finger', True)
    elif spec['method'] == 'rectify':
        parameters = spec['cleanup']
        polygon, regions, bounds = (parameters.get(key) for key in
                                    ('polygon', 'preserve_regions', 'content_bounds'))
        remove_finger = False
    elif spec['method'] == 'fragment':
        # Recognize the previous data contract so restoring its lower-only mask
        # fails on the missing source ink, not merely on a renamed method.
        old = next(p for p in recipe['fragment_plan']['pages'] if p['page_id'] == page_id)
        crop_box = old['crop']
        crop = source.crop(crop_box)
        allowed = np.full((crop.height, crop.width), 255, np.uint8)
        polygon, regions, bounds = old['polygon_relative'], None, None
        remove_finger = False
    else:
        raise AssertionError('Capture coverage requires an audited music/rectify source selection')
    allowed = np.minimum(allowed, polygon_mask(crop.size, polygon))
    if bounds is not None:
        x0, y0, x1, y1 = bounds
        allowed[:y0] = 0
        allowed[y1:] = 0
        allowed[:, :x0] = 0
        allowed[:, x1:] = 0
    cleaned, _ = cleanup(crop, polygon=polygon, preserve_regions=regions,
                         content_bounds=bounds, remove_finger=remove_finger)
    selection = Image.new('L', source.size, 0)
    selection.paste(Image.fromarray(allowed), tuple(crop_box[:2]))
    pixels = Image.new('RGB', source.size, 'white')
    pixels.paste(cleaned, tuple(crop_box[:2]))
    return np.asarray(selection) > 0, np.asarray(pixels.convert('L'))


class CaptureCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        book = json.loads((ROOT / 'metadata/book.json').read_text())
        cls.recipe = json.loads(gzip.decompress((ROOT / book['restoration']['recipe']).read_bytes()))
        source = next(s for s in book['supporting_sources'] if s['id'] == 'crs-overlapping-leaves')
        path = ROOT / source['file']
        if hashlib.sha256(path.read_bytes()).hexdigest() != source['sha256']:
            raise AssertionError('Supporting source pixels have changed')
        with Image.open(path) as image:
            cls.source = image.convert('RGB')
        cls.source_gray = np.asarray(cls.source.convert('L'))

    def test_upper_lower_and_torn_verse_ink_survives_masks_and_cleanup(self):
        for page_id, landmarks in LANDMARKS.items():
            spec = self.recipe['supporting_views'][page_id]
            self.assertEqual(spec['source_id'], 'crs-overlapping-leaves')
            selection, cleaned = source_selection(self.source, spec, self.recipe, page_id)
            for label, (left, top, right, bottom) in landmarks.items():
                with self.subTest(page=page_id, source_landmark=label):
                    ink = self.source_gray[top:bottom, left:right] < 120
                    self.assertGreater(int(ink.sum()), 20, 'Landmark no longer identifies visible source ink')
                    retained = selection[top:bottom, left:right][ink]
                    self.assertTrue(retained.all(), f'{label}: crop/paper/gutter mask discards visible print')
                    self.assertTrue((cleaned[top:bottom, left:right][ink] < 200).all(),
                                    f'{label}: cleanup erases selected dark source print')


@unittest.skipUnless(shutil.which('pdfimages'), 'Poppler pdfimages is required')
class SongsFourAndFiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = json.loads((ROOT / 'metadata/book.json').read_text())
        cls.pages = json.loads((ROOT / 'metadata/pages.json').read_text())
        cls.recipe = json.loads(gzip.decompress((ROOT / cls.book['restoration']['recipe']).read_bytes()))
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        prefix = Path(cls.temporary.name) / 'capture'
        subprocess.run(['pdfimages', '-f', '4', '-l', '4', '-j',
                        str(ROOT / cls.book['original']['file']), str(prefix)],
                       check=True, capture_output=True)
        images = sorted(Path(cls.temporary.name).glob('capture-*.jpg'))
        if len(images) != 1:
            raise AssertionError('PDF view 4 must contain one native source image')
        # Independently bind the integrated PDF to the supplied scan stream.
        if hashlib.sha256(images[0].read_bytes()).hexdigest() != '5c698224c0276cb10079c176ad6ea3c09855292ab23060f796d5e72f92f4264f':
            raise AssertionError('PDF view 4 differs from the supplied native scan')
        with Image.open(images[0]) as image:
            cls.source = image.convert('RGB').transpose(Image.Transpose.ROTATE_270)

    def test_all_ten_staves_on_each_leaf_survive_source_selection(self):
        # Full systems in upright native-source coordinates, including the
        # continuation above No. 5, the verse endings and the final bass staves.
        regions = {
            6: [(1635, 140, 2420, 375), (1625, 415, 2415, 660),
                (1615, 700, 2410, 940), (1610, 978, 2405, 1200),
                (1605, 1215, 2400, 1450)],
            7: [(2470, 110, 3280, 345), (2470, 420, 3280, 690),
                (2470, 720, 3280, 980), (2470, 1010, 3280, 1220),
                (2470, 1245, 3280, 1460)],
        }
        gray = np.asarray(self.source.convert('L'))
        for sequence, boxes in regions.items():
            page = self.pages[sequence - 1]
            spec = self.recipe['pages'][page['id']]
            self.assertEqual(spec['rotate_clockwise'], 90)
            self.assertEqual(spec['geometry']['staff_count'], 10)
            selected, cleaned = source_selection(self.source, spec, self.recipe, page['id'])
            for box in boxes:
                with self.subTest(sequence=sequence, region=box):
                    x0, y0, x1, y1 = box
                    ink = gray[y0:y1, x0:x1] < 120
                    self.assertGreater(int(ink.sum()), 1000)
                    self.assertTrue(selected[y0:y1, x0:x1][ink].all())
                    self.assertTrue((cleaned[y0:y1, x0:x1][ink] < 200).all())

    def test_music_membership_includes_song_four_continuation(self):
        entries = {e['id']: e for e in json.loads((ROOT / 'metadata/entries.json').read_text())}
        self.assertEqual(entries['e-002']['pages'], [self.pages[3]['id']])
        self.assertEqual(entries['e-003']['pages'], [self.pages[4]['id']])
        self.assertEqual(entries['e-004']['pages'], [p['id'] for p in self.pages[5:7]])
        self.assertEqual(entries['e-005']['pages'], [self.pages[6]['id']])
        self.assertEqual(self.pages[3]['sha256'], 'a8fea18c3f2bba722fb79843b915a1e48a20219a6865e10f3e965fc2d04145e0')
        self.assertEqual(self.pages[4]['sha256'], '56c5ecad156dc31f5130a4dd2c36b719d78b13eab078ab59f88fd52e324d278f')


class ReviewBindingTests(unittest.TestCase):
    def test_restoration_review_identifies_current_rgb_fingerprints(self):
        pages = json.loads((ROOT / 'metadata/pages.json').read_text())
        review = json.loads((ROOT / 'metadata/review.json').read_text())
        index = [[page['id'], page['restored_rgb_sha256']] for page in pages]
        fingerprint = hashlib.sha256(json.dumps(index, separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(review['restored_rgb_index']['sha256'], fingerprint,
                         'Restoration review still identifies an older set of page pixels')

    def test_encoding_totals_and_visual_checks_identify_current_avifs(self):
        pages = json.loads((ROOT / 'metadata/pages.json').read_text())
        encoding = json.loads((ROOT / 'metadata/encoding.json').read_text())
        by_sequence = {page['sequence']: page for page in pages}
        self.assertEqual(encoding['verification']['files'], len(pages))
        self.assertEqual(encoding['verification']['bytes'], sum(page['bytes'] for page in pages))
        for check in encoding['verification']['native_decode_comparisons']:
            with self.subTest(reviewed_sequence=check['sequence']):
                page = by_sequence[check['sequence']]
                self.assertEqual((check['page_id'], check['file'], check['sha256']),
                                 (page['id'], page['file'], page['sha256']),
                                 'Decode review still identifies an older AVIF')
                for left, top, right, bottom in check['native_regions']:
                    self.assertTrue(0 <= left < right <= page['width']
                                    and 0 <= top < bottom <= page['height'])


if __name__ == '__main__':
    unittest.main()
