#!/usr/bin/env python3
"""Source-pixel paper cleanup: no generated ink, denoising, or morphology of ink.

Morphology estimates the paper/background only. The retained picture is a
continuous-tone transform of each input pixel, never a thresholded ink mask.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

ALGORITHM = 'source-pixel-paper-v1'


def polygon_mask(size, polygon=None):
    width, height = size
    mask = np.ones((height, width), np.uint8) * 255
    if polygon is not None:
        points = np.asarray(polygon, dtype=np.float64)
        if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3 or not np.isfinite(points).all():
            raise ValueError('Invalid page polygon')
        mask[:] = 0
        cv2.fillPoly(mask, [np.rint(points).astype(np.int32)], 255)
    return mask


def gutter_polygon(size, side, gutter_points, crop):
    """Retain this leaf only, using reviewed native-source binding coordinates."""
    width, height = size
    if side not in ('left', 'right') or not gutter_points:
        return None
    points = sorted([[float(x - crop[0]), float(y - crop[1])] for x, y in gutter_points], key=lambda p: p[1])
    ys = np.array([p[1] for p in points])
    xs = np.array([p[0] for p in points])
    edge = [[float(np.interp(y, ys, xs)), float(y)] for y in [0, *ys[(ys > 0) & (ys < height - 1)], height - 1]]
    if side == 'left':
        return [[0, 0], *edge, [0, height - 1]]
    return [*edge, [width - 1, height - 1], [width - 1, 0]]


def cleanup(image, polygon=None, preserve_regions=None, *, mode='document', remove_finger=True, content_bounds=None):
    """Return same-sized RGB page and an auditable operation description.

    A supplied polygon is the approved content/paper boundary. Optional preserve
    regions are rectangles whose source grayscale contrast must not be clipped.
    Covers retain their source colour; they require an explicit paper polygon.
    """
    rgb = np.asarray(image.convert('RGB'))
    h, w = rgb.shape[:2]
    allowed = polygon_mask((w, h), polygon)
    if content_bounds is not None:
        x0, y0, x1, y1 = map(int, content_bounds)
        if not 0 <= x0 < x1 <= w or not 0 <= y0 < y1 <= h:
            raise ValueError('Content boundary outside image')
        allowed[:y0] = 0; allowed[y1:] = 0
        allowed[:, :x0] = 0; allowed[:, x1:] = 0
    if mode not in ('document', 'cover'):
        raise ValueError('Unknown cleanup mode')
    if mode == 'cover':
        if polygon is None:
            raise ValueError('Cover cleanup requires a reviewed boundary polygon')
        result = rgb.copy()
        result[allowed == 0] = 255
        return Image.fromarray(result), {'algorithm': ALGORITHM, 'mode': mode, 'polygon': polygon,
            'operations': ['Replace only pixels outside reviewed cover polygon with white'], 'ink_generated': False}

    # Luminance retains dark brown print more strongly than a red-channel
    # selection. Printed ink and graphite remain continuous grayscale.
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    seed = ((rgb.max(axis=2) > 135) & (allowed > 0)).astype(np.uint8) * 255
    kernel = max(9, int(min(w, h) * 0.012) | 1)
    seed = cv2.morphologyEx(seed, cv2.MORPH_CLOSE, np.ones((kernel, kernel), np.uint8))
    seed[allowed == 0] = 0
    contours, _ = cv2.findContours(seed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError('No paper surface found')
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < w * h * .25:
        raise ValueError('Paper detection is too small; explicit review required')
    paper = np.zeros_like(gray)
    cv2.drawContours(paper, [contour], -1, 255, cv2.FILLED)
    # Do not dilate into the scanner bed: that would retain a dark outline of
    # the torn paper edge. Interior printed strokes are enclosed by the contour.
    paper[allowed == 0] = 0

    # Estimate slowly varying paper brightness. Closing is applied to the
    # illumination estimate, never to the source notation.
    estimate_input = gray.copy()
    estimate_input[paper == 0] = 255
    bg_kernel = max(25, int(min(w, h) * .035) | 1)
    background = cv2.morphologyEx(estimate_input, cv2.MORPH_CLOSE,
                                  np.ones((bg_kernel, bg_kernel), np.uint8))
    background = cv2.GaussianBlur(background.astype(np.float32), (0, 0), max(3, bg_kernel / 6))
    normalized = np.clip(gray.astype(np.float32) * 255 / np.maximum(background, 80), 0, 255)
    # A soft paper-white endpoint suppresses paper texture, keeping antialiasing
    # and all dark and mid-tone marks. No component of the ink is deleted.
    normalized = np.clip(normalized * (255 / 244), 0, 255)
    for rect in preserve_regions or []:
        x0, y0, x1, y1 = map(int, rect)
        if not 0 <= x0 < x1 <= w or not 0 <= y0 < y1 <= h:
            raise ValueError('Preserved region outside image')
        normalized[y0:y1, x0:x1] = np.clip(gray[y0:y1, x0:x1].astype(np.float32) * 255 /
                                          np.maximum(background[y0:y1, x0:x1], 80), 0, 255)
    finger_pixels = 0
    if remove_finger:
        r, g, b = [rgb[:, :, i].astype(np.float32) for i in range(3)]
        skin = (r > 150) & (r > 1.45 * g) & (b < 140) & (g < 135)
        corner = np.zeros_like(skin)
        corner[int(h * .75):, :int(w * .11)] = True
        corner[int(h * .75):, int(w * .89):] = True
        skin &= corner
        # Dark brown ink must NEVER qualify as a finger. Keep only substantial
        # bright-red components connected to the physical outer image edge.
        n, labels, stats, _ = cv2.connectedComponentsWithStats(skin.astype(np.uint8))
        selected = np.zeros_like(skin)
        for label in range(1, n):
            x, y, cw, ch, area = stats[label]
            if area >= 100 and (x == 0 or x + cw == w or y + ch == h):
                selected |= labels == label
        skin = cv2.dilate(selected.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        finger_pixels = int(skin.sum())
        normalized[skin] = 255
        paper[skin] = 0
    normalized[paper == 0] = 255
    result = np.rint(normalized).astype(np.uint8)
    return Image.fromarray(np.repeat(result[:, :, None], 3, axis=2)), {
        'algorithm': ALGORITHM, 'mode': mode, 'polygon': polygon,
        'content_bounds': content_bounds,
        'background_kernel_pixels': bg_kernel, 'paper_seed_threshold': 135,
        'paper_white_endpoint': 244, 'preserve_regions': preserve_regions or [],
        'outside_paper_pixels_whitened': int((paper == 0).sum()),
        'corner_finger_pixels_whitened': finger_pixels,
        'operations': ['Reviewed binding polygon excludes neighbouring leaf',
                       'Connected paper surface separates scanner background',
                       'Original RGB luminance; local paper illumination normalization',
                       'Continuous grayscale tonal transform; no thresholded or redrawn notation'],
        'ink_generated': False, 'source_size': [w, h],
    }


def trim_white(image, margin=28, threshold=230):
    """Trim an already cleaned image and add a guaranteed white outer margin."""
    rgb = np.asarray(image.convert('RGB'))
    mask = rgb.min(axis=2) < threshold
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return image.copy(), {'crop': [0, 0, image.width, image.height], 'padding': 0}
    box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    cropped = image.crop(box)
    result = Image.new('RGB', (cropped.width + margin * 2, cropped.height + margin * 2), 'white')
    result.paste(cropped, (margin, margin))
    return result, {'crop': box, 'padding': margin, 'threshold_for_bounds_only': threshold}
