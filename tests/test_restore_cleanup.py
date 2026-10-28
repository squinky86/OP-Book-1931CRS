import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from restore_cleanup import cleanup, gutter_polygon, trim_white


class CleanupTests(unittest.TestCase):
    def test_brown_notation_in_bottom_corners_is_not_mistaken_for_finger(self):
        im = Image.new('RGB', (400, 600), (240, 215, 165))
        d = ImageDraw.Draw(im)
        for x in (20, 365):
            d.rectangle((x, 520, x + 12, 535), fill=(105, 62, 36))
        out, info = cleanup(im)
        self.assertLess(out.getpixel((25, 525))[0], 120)
        self.assertLess(out.getpixel((370, 525))[0], 120)
        self.assertEqual(info['corner_finger_pixels_whitened'], 0)

    def test_black_surroundings_removed_without_closing_open_notehead(self):
        im = Image.new('RGB', (400, 600), 'black')
        d = ImageDraw.Draw(im)
        d.rectangle((20, 30, 380, 570), fill=(240, 222, 173))
        d.polygon([(180, 280), (200, 270), (220, 280), (200, 290)], outline='black', width=3)
        out, info = cleanup(im)
        a = np.asarray(out)
        self.assertTrue((a[:20] == 255).all())
        self.assertTrue((a[-20:] == 255).all())
        self.assertTrue((a[280, 200] > 240).all())
        self.assertTrue((a[270, 200] < 40).all())
        self.assertFalse(info['ink_generated'])

    def test_reviewed_polygon_excludes_adjacent_leaf(self):
        im = Image.new('RGB', (400, 600), (245, 230, 190))
        d = ImageDraw.Draw(im); d.rectangle((370, 40, 390, 500), fill='black')
        poly = gutter_polygon(im.size, 'left', [[350, 0], [360, 599]], [0, 0, 400, 600])
        out, _ = cleanup(im, polygon=poly)
        self.assertTrue((np.asarray(out)[:, 370:] == 255).all())

    def test_cover_keeps_color_and_binding_inside_polygon(self):
        im = Image.new('RGB', (200, 300), (90, 60, 30))
        d = ImageDraw.Draw(im); d.rectangle((15, 15, 30, 285), fill='black')
        out, _ = cleanup(im, polygon=[[10, 10], [190, 10], [190, 290], [10, 290]], mode='cover')
        self.assertEqual(out.getpixel((20, 40)), (0, 0, 0))
        self.assertEqual(out.getpixel((100, 100)), (90, 60, 30))
        self.assertEqual(out.getpixel((0, 0)), (255, 255, 255))

    def test_trim_retains_all_dark_pixels_and_adds_white_border(self):
        im = Image.new('RGB', (80, 90), 'white'); im.putpixel((3, 70), (0, 0, 0))
        out, diag = trim_white(im, margin=20)
        self.assertEqual(out.size, (41, 41))
        self.assertEqual(out.getpixel((20, 20)), (0, 0, 0))
        self.assertTrue((np.asarray(out)[:20] == 255).all())


if __name__ == '__main__':
    unittest.main()
