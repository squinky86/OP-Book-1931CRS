"""Integrity checks around the restoration runner's file boundary."""
from contextlib import redirect_stdout
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import restore


class RunnerIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "repository"
        for name in ("metadata", "original", "restoration"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        self.original = self.root / "original/book.pdf"
        self.original.write_bytes(b"unchanged source fixture")
        fingerprint = "0" * 64
        self.pages = [
            {"sequence": i, "id": f"page-{i}", "file": f"pages/{i:04d}.avif",
             "width": 1, "height": 1, "restored_rgb_sha256": fingerprint,
             "source_pdf_pages": [i], "kind": "music"}
            for i in (1, 2)
        ]
        self.recipe = {
            "schema_version": 1,
            "pages": {p["id"]: {"width": 1, "height": 1,
                      "expected_rgb_sha256": fingerprint, "source_id": f"scan-{p['sequence']:04d}",
                      "crop": [0, 0, 1, 1], "method": "music"} for p in self.pages},
            "sources": [{"asset_id": f"scan-{i:04d}", "sha256": fingerprint,
                         "pdf_page_number": i, "width": 1, "height": 1} for i in (1, 2)],
            "fragment_plan": {"pages": []},
        }
        self.book = {
            "schema_version": 1,
            "original": {"file": "original/book.pdf", "sha256": restore.digest(self.original),
                         "pdf_views": 2},
            "restoration": {"reading_views": 2, "recipe": "restoration/recipe.json.gz"},
        }
        self.write_metadata()

    def write_metadata(self):
        recipe = self.root / self.book["restoration"]["recipe"]
        recipe.write_bytes(gzip.compress(json.dumps(self.recipe).encode(), mtime=0))
        self.book["restoration"]["recipe_sha256"] = restore.digest(recipe)
        for name, value in (("book", self.book), ("pages", self.pages), ("donors", [])):
            (self.root / f"metadata/{name}.json").write_text(json.dumps(value))

    def test_changed_original_is_rejected(self):
        self.original.write_bytes(b"changed source")
        with self.assertRaises(ValueError):
            restore.load(self.root)

    def test_duplicate_page_identity_is_rejected(self):
        self.pages[1]["id"] = self.pages[0]["id"]
        self.recipe["pages"].pop("page-2")
        self.write_metadata()
        with self.assertRaises(ValueError):
            restore.load(self.root)

    def test_checked_input_cannot_escape_repository(self):
        outside = self.root.parent / "outside.bin"
        outside.write_bytes(b"valid bytes outside the repository")
        with self.assertRaises(ValueError):
            restore.checked(self.root, "../outside.bin", restore.digest(outside))

    def test_truncated_avif_boxes_are_rejected(self):
        target = self.root / "truncated.avif"
        for contents in (b"\x00\x00", b"\x00\x00\x00\x20av1C\x81\x00\x10\x00",
                         b"\x00\x00\x00\x01meta\x00\x00"):
            with self.subTest(contents=contents):
                target.write_bytes(contents)
                with self.assertRaises(ValueError):
                    restore.avif_chroma(target)

    def test_working_png_cannot_overwrite_original_through_symlink(self):
        masters = self.root / ".build/masters"
        masters.mkdir(parents=True)
        target = masters / "0001.png"
        target.symlink_to(self.original)
        checksum = restore.digest(self.original)
        with self.assertRaises(ValueError):
            restore.write_png(Image.new("RGB", (1, 1), "white"), target)
        self.assertEqual(restore.digest(self.original), checksum)

    def test_encoder_rejects_symlink_before_reusing_existing_file(self):
        target = self.root / "0001.avif"
        target.symlink_to(self.original)
        checksum = restore.digest(self.original)
        with self.assertRaises(ValueError):
            restore.encode(Image.new("RGB", (1, 1), "white"), self.root / "unused.png",
                           target, self.pages[0], {})
        self.assertEqual(restore.digest(self.original), checksum)

    def test_original_directory_cannot_be_used_for_outputs(self):
        with patch.object(restore, "ROOT", self.root), \
             patch.object(restore, "load", return_value=(self.book, self.pages[:1], self.recipe)), \
             patch.object(restore, "extract"), \
             patch.object(restore, "restore", return_value=Image.new("RGB", (1, 1), "white")), \
             patch.object(sys, "argv", ["restore.py", "--restore-only", "--output",
                                        str(self.root / "original")]), \
             redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                restore.main()
        self.assertFalse((self.root / "original/0001.png").exists())


if __name__ == "__main__":
    unittest.main()
