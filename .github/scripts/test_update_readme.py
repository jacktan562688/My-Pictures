import tempfile
import unittest
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import update_readme as mod


class UpdateReadmeTests(unittest.TestCase):
    def test_collect_images_skips_hidden_and_non_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".github" / "assets").mkdir(parents=True)
            (root / ".github" / "assets" / "header-dark.svg").write_text("<svg/>", encoding="utf-8")
            (root / "Hardware-KB").mkdir()
            (root / "Hardware-KB" / "a test #1.png").write_bytes(b"12345")
            (root / "Hardware-KB" / "diagram.svg").write_text("<svg/>", encoding="utf-8")
            (root / "Hardware-KB" / "notes.txt").write_text("ignore", encoding="utf-8")
            (root / "cover.jpg").write_bytes(b"1234567890")

            collections = mod.collect_images(root)
            self.assertEqual(list(collections.keys()), ["Hardware-KB", "."])
            self.assertEqual([i.name for i in collections["Hardware-KB"]], ["a test #1.png", "diagram.svg"])
            self.assertEqual([i.name for i in collections["."]], ["cover.jpg"])

            rendered = mod.render_block(
                collections=collections,
                owner="jacktan562688",
                repo="My-Pictures",
                branch="main",
                sync_date="2026-12-05",
            )
            self.assertIn("a%20test%20%231.png", rendered)
            self.assertIn("<details>", rendered)
            self.assertIn("Hardware-KB（2 张）", rendered)
            self.assertIn("根目录（1 张）", rendered)
            self.assertNotIn("header-dark.svg", rendered)

    def test_replace_marker_block_is_idempotent(self) -> None:
        template = "top\n<!-- GALLERY:START -->\nold\n<!-- GALLERY:END -->\nbottom\n"
        once = mod.replace_marker_block(template, "NEW")
        twice = mod.replace_marker_block(once, "NEW")
        self.assertEqual(once, twice)
        self.assertIn("<!-- GALLERY:START -->\nNEW\n<!-- GALLERY:END -->", once)

    def test_shorten_name_and_png_thumb_width(self) -> None:
        import struct

        self.assertEqual(mod.shorten_name("short.png"), "short.png")
        long_name = "rc-low-pass-filter-20260917203750780.png"
        shortened = mod.shorten_name(long_name)
        self.assertLessEqual(len(shortened), 28)
        self.assertTrue(shortened.endswith(".png"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def write_png(name: str, w: int, h: int) -> Path:
                p = root / name
                p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", w, h))
                return p

            self.assertEqual(mod.compute_thumb_width(write_png("small.png", 180, 90)), 180)
            self.assertEqual(mod.compute_thumb_width(write_png("wide.png", 1200, 400)), 240)
            self.assertEqual(mod.compute_thumb_width(write_png("tall.png", 376, 653)), 92)


if __name__ == "__main__":
    unittest.main()
