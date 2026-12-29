"""Host controls for reading a full guest's doubled QEMU display."""
import unittest

from menu import check_rows, read_pixels


class MenuFrames(unittest.TestCase):
    def test_readback_requires_two_identical_pixels_and_scanlines(self):
        header = b"P6\n1280 800\n255\n"
        pad = bytes(40 * 1280 * 3)
        # Two different adjacent pixels detect a stride or RGB ordering error.
        line = b"abcabcxyzxyz" * 320
        screen = bytearray(header + pad + line * 720 + pad)
        self.assertEqual(read_pixels(screen), b"abcxyz" * (320 * 360))
        for offset in [0, len(header), len(header) + len(pad), -1]:
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                invalid = screen.copy()
                invalid[offset] ^= 1
                read_pixels(invalid)
        with self.assertRaises(ValueError):
            read_pixels(screen[:-3])

    def test_equal_scanlines_with_mismatched_pixel_pairs_are_refused(self):
        pad = bytes(40 * 1280 * 3)
        with self.assertRaises(ValueError):
            read_pixels(b"P6\n1280 800\n255\n" + pad + b"abcxyz" * (640 * 720) + pad)

    def test_highlight_and_text_are_both_required(self):
        count = 640 * 72
        plain = bytes.fromhex("202f40") * (count - 50) + bytes.fromhex("f1f5fc") * 50
        selected = bytes.fromhex("ffecb2") * (count - 50) + bytes.fromhex("18232f") * 50
        image = bytes(count * 3) + plain + selected + plain * 2
        check_rows(image, 1)
        with self.assertRaises(ValueError):
            check_rows(image, 0)
        with self.assertRaises(ValueError):
            check_rows(image[:-150] + bytes.fromhex("202f40") * 50, 1)


if __name__ == "__main__":
    unittest.main()
