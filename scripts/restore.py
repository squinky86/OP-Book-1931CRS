#!/usr/bin/env python3
"""Rebuild and verify this book's source-derived AVIF reading pages."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageChops

from restore_cleanup import cleanup, gutter_polygon, polygon_mask, trim_white
from restore_horizontal import compose_maps
from repair_fragments import repair_page

ROOT = Path(__file__).resolve().parents[1]
cv2.setNumThreads(1)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def checked(root, relative, expected):
    path = (root / relative).resolve()
    require(path.is_relative_to(root.resolve()), f'Path escapes repository: {relative}')
    require(path.is_file() and digest(path) == expected, f'File missing or changed: {relative}')
    return path


def load(root):
    book = json.loads((root / 'metadata/book.json').read_text())
    pages = json.loads((root / 'metadata/pages.json').read_text())
    path = checked(root, book['restoration']['recipe'], book['restoration']['recipe_sha256'])
    recipe = json.loads(gzip.decompress(path.read_bytes()))
    require(book['schema_version'] == recipe['schema_version'] == 1, 'Unsupported schema')
    require(len(pages) == book['restoration']['reading_views']
            and [p['sequence'] for p in pages] == list(range(1, len(pages) + 1)), 'Incomplete page sequence')
    require(len({p['id'] for p in pages}) == len(pages) == len(recipe['pages'])
            and {p['id'] for p in pages} == set(recipe['pages']), 'Duplicate or mismatched page identity')
    original = book['original']
    checked(root, original['file'], original['sha256'])
    for source in book.get('supporting_sources', []):
        checked(root, source['file'], source['sha256'])
    for donor in json.loads((root / 'metadata/donors.json').read_text()):
        if 'file' in donor:
            checked(root, donor['file'], donor['source_sha256'])
    for page in pages:
        spec = recipe['pages'][page['id']]
        require([page['width'], page['height']] == [spec['width'], spec['height']]
                and page['restored_rgb_sha256'] == spec['expected_rgb_sha256'], 'Restoration fingerprint mismatch')
        require(page['file'] == f'pages/{page["sequence"]:04d}.avif', 'Unexpected page path')
    return book, pages, recipe


def extract(root, book, recipe):
    """Extract unchanged embedded JPEG streams; all cache entries are hash checked."""
    destination = root / '.build/extracted'
    destination.mkdir(parents=True, exist_ok=True)
    expected = {row['asset_id'] + '.jpg': row['sha256'] for row in recipe['sources']}
    if all((destination / name).is_file() and digest(destination / name) == sha for name, sha in expected.items()):
        return
    with tempfile.TemporaryDirectory(dir=root / '.build') as temporary:
        prefix = Path(temporary) / 'scan'
        subprocess.run(['pdfimages', '-j', str(root / book['original']['file']), str(prefix)], check=True)
        images = sorted(Path(temporary).glob('scan-*.jpg'))
        require(len(images) == book['original']['pdf_views'] == len(expected), 'Unexpected PDF image count')
        for i, image in enumerate(images, 1):
            name = f'scan-{i:04d}.jpg'
            require(digest(image) == expected[name], f'Embedded JPEG differs: {name}')
        for i, image in enumerate(images, 1):
            os.replace(image, destination / f'scan-{i:04d}.jpg')


def expanded_transform(image, matrix):
    w, h = image.size
    corners = np.array([[[0., 0.], [w - 1., 0.], [w - 1., h - 1.], [0., h - 1.]]])
    mapped = cv2.perspectiveTransform(corners, matrix)[0]
    low, high = np.floor(mapped.min(axis=0)), np.ceil(mapped.max(axis=0))
    translate = np.array([[1., 0., -low[0]], [0., 1., -low[1]], [0., 0., 1.]])
    pixels = cv2.warpPerspective(np.asarray(image), translate @ matrix,
                                tuple(map(int, high - low + 1)), flags=cv2.INTER_CUBIC,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
    return Image.fromarray(pixels)


def restore(root, page, recipe):
    spec = recipe['pages'][page['id']]
    source = root / '.build/extracted' / (spec['source_id'] + '.jpg')
    with Image.open(source) as image:
        image = image.convert('RGB')
        rotation = spec.get('rotate_clockwise', 0)
        require(rotation in (0, 90, 180, 270), 'Expected a quarter-turn source rotation')
        if rotation:
            image = image.transpose({90: Image.Transpose.ROTATE_270,
                                     180: Image.Transpose.ROTATE_180,
                                     270: Image.Transpose.ROTATE_90}[rotation])
        crop = image.crop(spec['crop'])
    if spec['method'] == 'fragment':
        result, _ = repair_page(root, page['id'], recipe['fragment_plan'])
    elif spec['method'] == 'cover':
        result, _ = cleanup(crop, polygon=spec['polygon'], mode='cover')
        result, _ = trim_white(result, margin=spec['trim']['padding'], threshold=spec['trim']['threshold_for_bounds_only'])
    elif spec['method'] == 'rectify':
        c = spec['cleanup']
        clean, _ = cleanup(crop, polygon=c['polygon'], preserve_regions=c['preserve_regions'],
                           content_bounds=c['content_bounds'], remove_finger=False)
        if 'frame' in spec:
            matrix = cv2.getPerspectiveTransform(np.float32(spec['frame']['source_points']),
                                                 np.float32(spec['frame']['target_points']))
        else:
            matrix = np.array(spec['matrix'])
        result = expanded_transform(clean, matrix)
        result, _ = trim_white(result, margin=spec['trim']['padding'], threshold=spec['trim']['threshold_for_bounds_only'])
    elif spec['method'] == 'music':
        boundary = spec['boundary']
        if boundary.get('page_polygon'):
            mask = Image.fromarray(polygon_mask(crop.size, boundary['page_polygon']))
            crop = Image.composite(crop, Image.new('RGB', crop.size, 'white'), mask)
        polygon = gutter_polygon(crop.size, spec['side'], boundary.get('gutter_points'), spec['crop'])
        clean, _ = cleanup(crop, polygon, boundary.get('preserve_regions'),
                           content_bounds=boundary.get('content_bounds'),
                           remove_finger=boundary.get('remove_finger', True))
        mx, my, _ = compose_maps(spec['geometry'], spec['horizontal'])
        result = Image.fromarray(cv2.remap(np.asarray(clean), mx, my, cv2.INTER_CUBIC,
                                          borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)))
        result, _ = trim_white(result, margin=28, threshold=250)
    else:
        raise ValueError(f'Unknown restoration method: {spec["method"]}')
    result = result.convert('RGB')
    require(result.size == (page['width'], page['height']) and
            hashlib.sha256(result.tobytes()).hexdigest() == page['restored_rgb_sha256'],
            f'{page["sequence"]}: regenerated pixels differ from reviewed restoration; check dependency versions')
    return result


def avif_chroma(path):
    """Validate eight-bit AV1 configuration and return actual chroma sampling."""
    data, configs = path.read_bytes(), []
    def visit(start, end):
        while start < end:
            require(start + 8 <= end, 'Truncated AVIF header')
            size, kind, header = int.from_bytes(data[start:start + 4], 'big'), data[start + 4:start + 8], 8
            if size == 1:
                require(start + 16 <= end, 'Truncated extended AVIF box')
                size, header = int.from_bytes(data[start + 8:start + 16], 'big'), 16
            elif size == 0:
                size = end - start
            require(size >= header and start + size <= end, 'Invalid AVIF box')
            payload = start + header
            if kind == b'av1C':
                require(size >= header + 4 and data[payload] == 0x81, 'Unsupported AV1 configuration')
                configs.append(data[payload + 2])
            elif kind in (b'meta', b'iprp', b'ipco'):
                visit(payload + (4 if kind == b'meta' else 0), start + size)
            start += size
    visit(0, len(data))
    require(len(configs) == 1 and configs[0] & 0x60 == 0, 'Expected one eight-bit AV1 image')
    if configs[0] & 0x10:
        return '400'
    require(configs[0] & 0x0c in (0, 8, 12), 'Invalid chroma sampling')
    return {0: '444', 8: '422', 12: '420'}[configs[0] & 0x0c]


def check_avif(path, page, chroma):
    require(avif_chroma(path) == chroma, f'{path}: wrong AV1 chroma')
    value = subprocess.run(['magick', str(path), '-format', '%m %w %h %z', 'info:'],
                           check=True, capture_output=True, text=True).stdout.split()
    require(value == ['AVIF', str(page['width']), str(page['height']), '8'], f'{path}: invalid AVIF geometry/depth')


def write_png(image, path):
    """Install a working PNG atomically without following an existing symlink."""
    require(not path.is_symlink(), f'Refusing symlink output: {path}')
    with tempfile.TemporaryDirectory(dir=path.parent) as temporary:
        staged = Path(temporary) / 'page.png'
        image.save(staged, format='PNG', compress_level=9)
        os.replace(staged, path)


def encode(image, png, target, page, settings):
    require(not target.is_symlink(), f'Refusing symlink output: {target}')
    red, green, blue = image.split()
    mono = ImageChops.difference(red, green).getbbox() is None and ImageChops.difference(red, blue).getbbox() is None
    chroma = '400' if mono else settings['color_chroma']
    if target.exists():
        require(page.get('sha256') and digest(target) == page['sha256'], f'Refusing to replace differing {target}')
        check_avif(target, page, chroma)
        return
    quality = settings['detail_quality'] if set(page['source_pdf_pages']) & set(settings['detail_pdf_pages']) else settings['quality']
    with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
        staged = Path(temporary) / 'page.avif'
        args = ['magick', str(png), '-colorspace', 'sRGB']
        if mono:
            args += ['-type', 'Grayscale']
        args += ['-resize', f'{image.width}x', '-depth', '8', '-strip', '-define',
                 f'heic:chroma={settings["color_chroma"]}', '-define', f'heic:speed={settings["speed"]}',
                 '-quality', str(quality), str(staged)]
        subprocess.run(args, check=True, env=dict(os.environ, MAGICK_THREAD_LIMIT='1', OMP_NUM_THREADS='1'))
        check_avif(staged, page, chroma)
        require(not page.get('sha256') or digest(staged) == page['sha256'],
                f'{page["sequence"]}: AVIF differs from published bytes; use recorded ImageMagick/libheif versions')
        os.replace(staged, target)


def verify(root, book, pages):
    for page in pages:
        path = checked(root, page['file'], page['sha256'])
        require(path.stat().st_size == page['bytes'], f'Wrong file size: {path}')
        require(page['chroma'] in ('400', book['encoding']['color_chroma']), 'Unexpected chroma policy')
        check_avif(path, page, page['chroma'])
    print(f'Verified original PDF, restoration sources/configuration and {len(pages)} native AVIF pages.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true', help='Verify committed files without rebuilding')
    parser.add_argument('--restore-only', action='store_true', help='Regenerate lossless working PNGs, checking every RGB fingerprint')
    parser.add_argument('--only', type=int, nargs='+', help='Reading-view sequence numbers to regenerate')
    parser.add_argument('--output', type=Path, help='Output directory; defaults to .build/pages or .build/masters')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    require(args.workers > 0, 'Worker count must be positive')
    book, pages, recipe = load(ROOT)
    if args.verify:
        verify(ROOT, book, pages)
        return
    if args.only:
        require(set(args.only) <= {p['sequence'] for p in pages}, 'Unknown reading-view sequence')
        pages = [p for p in pages if p['sequence'] in args.only]
    extract(ROOT, book, recipe)
    output = args.output or ROOT / '.build' / ('masters' if args.restore_only else 'pages')
    output = output.resolve()
    for name in ('original', 'restoration', 'metadata', 'scripts', 'tests', 'checksums'):
        require(not output.is_relative_to((ROOT / name).resolve()), f'Protected output directory: {output}')
    output.mkdir(parents=True, exist_ok=True)
    masters = output if args.restore_only else ROOT / '.build/masters'
    masters.mkdir(parents=True, exist_ok=True)
    def process(page):
        image = restore(ROOT, page, recipe)
        png = masters / f'{page["sequence"]:04d}.png'
        write_png(image, png)
        if not args.restore_only:
            encode(image, png, output / f'{page["sequence"]:04d}.avif', page, book['encoding'])
        return page['sequence']
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for number in pool.map(process, pages):
            print(f'Verified restoration {number:04d}', flush=True)


if __name__ == '__main__':
    main()
