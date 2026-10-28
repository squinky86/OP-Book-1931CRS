"""Restore scanned page fragments using explicitly recorded source pixels."""
from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from restore_cleanup import cleanup, trim_white
from restore_geometry import restore_geometry



def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _patch_parameters(patch):
    fields = (
        "region_pixels", "affine_source_to_target", "position", "output_size",
        "erase_before_paste", "bottom_trim", "donor_id", "source_path", "sha256",
        "minimum_target_x", "black_point", "exclude_target_rectangles", "content",
        "match_evidence",
    )
    return {key: patch[key] for key in fields if key in patch}



def _masked(image, polygon):
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).polygon([tuple(p) for p in polygon], fill=255)
    result = Image.new("RGB", image.size, "white")
    result.paste(image, (0, 0), mask)
    return result


def _prepare(image, polygon=None, expected_staffs=None, staff_seeds=None):
    """Normalize existing pixels, then record successful geometry or its failure."""
    cleaned, tonal = cleanup(image, polygon=polygon, remove_finger=False)
    operations = [{"operation": "paper-cleanup", "diagnostics": tonal}]
    try:
        corrected, geometry = restore_geometry(cleaned, staff_seeds=staff_seeds)
        if expected_staffs is not None and geometry["staff_count"] not in expected_staffs:
            raise ValueError(f"Expected staff count {expected_staffs}; detected {geometry['staff_count']}")
        cleaned = corrected
        operations.append({"operation": "staff-geometry", "diagnostics": geometry})
    except ValueError as error:
        operations.append({"operation": "staff-geometry", "status": "not-applied", "reason": str(error)})
    return cleaned, operations


def _trim(image, margin=24):
    result, details = trim_white(image, margin=margin)
    return result, {"operation": "trim-white-canvas", "diagnostics": details}


def _load_source(root, item):
    path = root / item["source_path"]
    actual = digest(path)
    if actual != item["source_sha256"]:
        raise ValueError(f"Source digest mismatch: {path}")
    return Image.open(path).convert("RGB")


def _source_only_join(source, plan):
    """Place only the explicitly selected upper and lower ink-bearing surfaces."""
    upper = _masked(source, plan["upper_polygon"])
    lower = _masked(source, plan["lower_polygon"])
    matrix = np.asarray(plan["lower_affine"], dtype=np.float64)
    mask = Image.new("L", source.size, 0)
    ImageDraw.Draw(mask).polygon([tuple(p) for p in plan["lower_polygon"]], fill=255)
    moved = cv2.warpAffine(np.asarray(lower), matrix, source.size, flags=cv2.INTER_CUBIC,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
    moved_mask = cv2.warpAffine(np.asarray(mask), matrix, source.size, flags=cv2.INTER_NEAREST,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    composite = np.asarray(upper).copy()
    # Where surfaces overlap, keep the darker existing source pixel. This is
    # recorded explicitly without creating new musical ink.
    take = moved_mask > 0
    composite[take] = np.minimum(composite[take], moved[take])
    image = Image.fromarray(composite).crop(plan["output_crop"])
    image, tonal = cleanup(image, remove_finger=False)
    image, trimming = _trim(image)
    return image, [
        {"operation": "upper-source-surface-mask", "polygon": plan["upper_polygon"]},
        {"operation": "lower-source-surface-mask", "polygon": plan["lower_polygon"]},
        {"operation": "affine-lower-fragment-placement", "matrix_source_to_canvas": plan["lower_affine"],
         "resampling": "OpenCV cubic", "overlap": "minimum existing RGB value per channel"},
        {"operation": "crop-composite", "region_pixels": plan["output_crop"]},
        {"operation": "paper-cleanup", "diagnostics": tonal}, trimming,
    ]


def apply_same_source_patches(source, plan):
    """Return a same-sized source composite for the normal geometry pipeline.

    All patch pixels come from recorded regions of this same immutable scan.
    White masks identify reviewed paper-only folds; they never generate ink.
    """
    result = source.convert("RGB").copy()
    operations = []
    for polygon in plan.get("paper_fold_masks", []):
        ImageDraw.Draw(result).polygon([tuple(p) for p in polygon], fill="white")
        operations.append({"operation": "mask-reviewed-paper-fold", "polygon": polygon,
                           "replacement": "white", "hidden_ink_reconstructed": False})
    for patch in plan["same_source_patches"]:
        region = patch["region_pixels"]
        mask = Image.new("L", source.size, 0)
        ImageDraw.Draw(mask).rectangle((region[0], region[1], region[2]-1, region[3]-1), fill=255)
        matrix = np.asarray(patch["affine_source_to_target"], dtype=np.float64)
        moved = cv2.warpAffine(np.asarray(source.convert("RGB")), matrix, source.size,
                               flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                               borderValue=(255, 255, 255))
        selected = cv2.warpAffine(np.asarray(mask), matrix, source.size,
                                  flags=cv2.INTER_NEAREST, borderValue=0)
        result.paste(Image.fromarray(moved), (0, 0), Image.fromarray(selected))
        operations.append({"operation": "same-source-pixel-patch", **_patch_parameters(patch),
                           "resampling": "OpenCV cubic; nearest-neighbor selection mask"})
    return result, operations


def _donor_band_assembly(root, source, plan):
    """Retain CRS upper/lower systems and use a disclosed matching shaped band."""
    donor = plan["donor_band"]
    donor_path = root / donor["source_path"]
    if digest(donor_path) != donor["sha256"]:
        raise ValueError("Donor digest mismatch")
    raw_donor = Image.open(donor_path).convert("RGB")
    strips = []
    operations = []
    source = source.copy()
    for patch in plan.get("source_text_patches", []):
        band, tonal = cleanup(raw_donor.crop(patch["region_pixels"]), remove_finger=False)
        band = band.resize(tuple(patch["output_size"]), Image.Resampling.LANCZOS)
        if "erase_before_paste" in patch:
            ImageDraw.Draw(source).rectangle(tuple(patch["erase_before_paste"]), fill="white")
        source.paste(band, tuple(patch["position"]))
        operations.append({"operation":"verified-cross-edition-text-only-patch",
                           "donor_id":donor["donor_id"],**_patch_parameters(patch),"paper_cleanup":tonal,
                           "resampling":"Pillow Lanczos"})
    for role, region, expected in [
        ("CRS-heading-and-first-two-systems", plan["top_strip"], [4]),
        ("CRS-third-bass-and-final-two-systems", plan["bottom_strip"], [5]),
    ]:
        polygon = plan.get("top_strip_polygon_relative" if role.startswith("CRS-heading") else "bottom_strip_polygon_relative")
        part, processing = _prepare(source.crop(region), polygon=polygon, expected_staffs=expected)
        if role.startswith("CRS-heading"):
            for patch in plan.get("upper_strip_donor_patches", []):
                crop, patch_tonal = cleanup(raw_donor.crop(patch["region_pixels"]), remove_finger=False)
                crop = crop.resize(tuple(patch["output_size"]), Image.Resampling.LANCZOS)
                canvas = Image.new("RGB", (max(part.width, patch["position"][0]+crop.width), part.height), "white")
                canvas.paste(part, (0, 0))
                ImageDraw.Draw(canvas).rectangle(tuple(patch["erase_before_paste"]), fill="white")
                canvas.paste(crop, tuple(patch["position"]))
                part = canvas.crop((0, 0, canvas.width, patch["bottom_trim"]))
                processing.append({"operation": "verified-cross-edition-measure-patch",
                                   "donor_id": donor["donor_id"], **_patch_parameters(patch),
                                   "processing": patch_tonal,
                                   "resampling": "Pillow Lanczos"})
        part, trimming = _trim(part, margin=12)
        strips.append(part)
        operations.append({"operation": "prepare-source-strip", "role": role,
                           "region_pixels": region, "processing": [*processing, trimming]})
    band = raw_donor.crop(donor["region_pixels"])
    band, tonal = cleanup(band, remove_finger=False)
    # Fine is an instruction in the donor's D.S. layout, absent in CRS. Its
    # reviewed rectangle contains that label and blank paper, no notes/staves.
    for box in donor["exclude_rectangles_relative"]:
        ImageDraw.Draw(band).rectangle(tuple(box), fill="white")
    band, trimming = _trim(band, margin=12)
    operations.append({"operation": "verified-cross-edition-treble-and-lyrics-band",
                       "donor_id": donor["donor_id"], "region_pixels": donor["region_pixels"],
                       "excluded_rectangles_relative": donor["exclude_rectangles_relative"],
                       "exclusion_reason": "Donor-only Fine instruction; no musical glyph is excluded",
                       "processing": [{"operation": "paper-cleanup", "diagnostics": tonal}, trimming],
                       "match_review": donor.get("match_review", "")})
    ordered = [strips[0], band, strips[1]]
    width = plan["assembled_width"]
    gap = plan["strip_gap"]
    resized = []
    for part in ordered:
        height = round(part.height * width / part.width)
        resized.append(part.resize((width, height), Image.Resampling.LANCZOS))
        operations.append({"operation": "uniform-strip-rescale", "input_size": list(part.size),
                           "output_size": [width, height], "resampling": "Pillow Lanczos"})
    result = Image.new("RGB", (width + 48, sum(im.height for im in resized) + 48 + 2 * gap), "white")
    y = 24
    positions = []
    for part in resized:
        result.paste(part, (24, y))
        positions.append([24, y, 24 + part.width, y + part.height])
        y += part.height + gap
    operations.append({"operation": "stack-existing-pixel-bands", "positions": positions,
                       "canvas_background": "white", "musical_ink_generated": False})
    return result, operations


def repair_page(root, page_id, config, donor_seam=True):
    """Return an RGB image and its operations/limitations from a supplied plan.

    ``config["pages"]`` contains page records; input paths resolve under root.
    The function reads inputs and returns pixels without writing artifacts.
    """
    root = Path(root)
    item = next(p for p in config["pages"] if p["page_id"] == page_id)
    source = _load_source(root, item)
    if item["method"] == "two-surface-join":
        if donor_seam:
            result, operations = _donor_band_assembly(root, source, item)
        else:
            result, operations = _source_only_join(source, item)
    elif item["method"] == "same-source-clef-key":
        patched, patch_operations = apply_same_source_patches(source, item)
        for patch in item.get("external_source_patches", []):
            path = root / patch["source_path"]
            if digest(path) != patch["sha256"]:
                raise ValueError("External patch digest mismatch")
            donor_image = Image.open(path).convert("RGB")
            region = patch["region_pixels"]
            donor_crop, tonal = cleanup(donor_image.crop(region), remove_finger=False)
            black = patch.get("black_point", 0)
            pixels = np.asarray(donor_crop).astype(float)
            pixels = np.clip((pixels-black)*255/(255-black), 0, 255).astype(np.uint8)
            matrix = np.asarray(patch["affine_source_to_target"], dtype=float)
            local = matrix.copy()
            local[:, 2] += matrix[:, :2] @ np.asarray(region[:2])
            warped = cv2.warpAffine(pixels, local, source.size, flags=cv2.INTER_CUBIC,
                                    borderValue=(255, 255, 255))
            selected = cv2.warpAffine(np.full(pixels.shape[:2],255,np.uint8), local, source.size,
                                       flags=cv2.INTER_NEAREST, borderValue=0)
            hidden = Image.new("L", source.size, 0)
            for polygon in item["paper_fold_masks"]:
                ImageDraw.Draw(hidden).polygon([tuple(p) for p in polygon], fill=255)
            selected = np.minimum(selected, np.asarray(hidden))
            selected[:, :patch["minimum_target_x"]] = 0
            for left, top, right, bottom in patch.get("exclude_target_rectangles", []):
                selected[top:bottom, left:right] = 0
            patched.paste(Image.fromarray(warped), (0, 0), Image.fromarray(selected))
            patch_operations.append({"operation": "external-source-patch-only-within-fold-mask",
                                     **_patch_parameters(patch), "paper_cleanup": tonal,
                                     "levels": {"black_point":black,"white_point":255},
                                     "resampling":"OpenCV cubic; nearest-neighbor selection mask"})
        result, operations = _prepare(patched.crop(item["crop"]), polygon=item["polygon_relative"],
                                      expected_staffs=item["expected_staffs"], staff_seeds=item["staff_seeds"])
        result, trimming = _trim(result)
        operations = patch_operations + operations + [trimming]
    else:
        cropped = source.crop(item["crop"])
        result, operations = _prepare(cropped, polygon=item["polygon_relative"],
                                      expected_staffs=item.get("expected_staffs"), staff_seeds=item.get("staff_seeds"))
        result, trimming = _trim(result)
        operations.insert(0, {"operation": "select-source-fragment", "region_pixels": item["crop"],
                              "polygon_relative": item["polygon_relative"]})
        operations.append(trimming)
    return result, {"operations": operations, "limitations": item.get("limitations", [])}
