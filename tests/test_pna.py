import struct
import unittest
from io import BytesIO

from PIL import Image

from gal2film.engines.advhd import pna
from gal2film.engines.advhd.pna_composite import composite_pna


def _package(*records):
    table, payload = [], []
    for x, y, width, height, color in records:
        buf = BytesIO()
        if color is not None:
            Image.new('RGBA', (width, height), color).save(buf, format='PNG')
        data = buf.getvalue()
        table.append(pna.ENTRY.pack(0, -1, x, y, width, height, 0, 0, 0, len(data)))
        payload.append(data)
    count = len(records)
    header = pna.MAGIC + struct.pack('<iiii', 44 * count + 12, 2, 2, count)
    return pna.parse(header + b''.join(table + payload))


class CompositePnaTests(unittest.TestCase):
    def test_unsorted_generator_and_integer_rounding(self):
        package = _package((0, 0, 1, 1, (12, 200, 55, 128)),
                           (0, 0, 1, 1, (201, 18, 255, 64)))
        self.assertEqual(composite_pna(package, iter([0, 1])).getpixel((0, 0)),
                         (50, 164, 95, 160))

    def test_premultiplied_rounding_and_default_straight(self):
        package = _package((0, 0, 1, 1, (1, 3, 7, 6)),
                           (1, 0, 1, 1, (11, 22, 33, 255)),
                           (0, 1, 1, 1, (99, 88, 77, 0)))
        image = composite_pna(package, [0, 1, 2], premultiplied=True)
        # 42.5 和 127.5 分别向下、向上取偶，超范围通道饱和。
        self.assertEqual(image.getpixel((0, 0)), (42, 128, 255, 6))
        self.assertEqual(image.getpixel((1, 0)), (11, 22, 33, 255))
        self.assertEqual(image.getpixel((0, 1)), (0, 0, 0, 0))
        self.assertEqual(composite_pna(package, [0]).getpixel((0, 0)), (1, 3, 7, 6))

    def test_premultiplied_before_each_blend(self):
        package = _package((0, 0, 1, 1, (128, 0, 0, 128)),
                           (0, 0, 1, 1, (0, 0, 64, 64)))
        image = composite_pna(package, [0, 1], premultiplied=True)
        self.assertEqual(image.getpixel((0, 0)), (204, 0, 51, 160))

    def test_saturation(self):
        package = _package((0, 0, 1, 1, (255, 255, 255, 1)),
                           (0, 0, 1, 1, (255, 255, 255, 128)))
        self.assertEqual(composite_pna(package, [0, 1]).getpixel((0, 0)),
                         (255, 255, 255, 128))

    def test_empty_and_clipped_layers(self):
        package = _package((0, 0, 1, 1, None), (-1, -1, 2, 2, (7, 8, 9, 255)),
                           (1, 1, 2, 2, (1, 2, 3, 255)))
        image = composite_pna(package, [0, 1, 2])
        self.assertEqual(image.getpixel((0, 0)), (7, 8, 9, 255))
        self.assertEqual(image.getpixel((1, 0)), (0, 0, 0, 0))
        self.assertEqual(image.getpixel((0, 1)), (0, 0, 0, 0))
        self.assertEqual(image.getpixel((1, 1)), (1, 2, 3, 255))
        self.assertEqual(composite_pna(package, [0]).getpixel((0, 0)), (0, 0, 0, 0))

    def test_invalid_selection(self):
        package = _package((0, 0, 1, 1, None))
        for frames in ([], [-1], [1]):
            with self.assertRaises(ValueError):
                composite_pna(package, frames)
        package.scanned = True
        with self.assertRaises(ValueError):
            composite_pna(package, [0])
