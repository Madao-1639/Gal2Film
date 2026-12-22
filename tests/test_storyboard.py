import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from gal2film.director import direct
from gal2film.film import SIZE, build_timeline
from gal2film.render import frames, storyboard


class Assets:
    def image(self, name, records):
        image = Image.new('RGBA', SIZE, 'red')
        if name == 'pan':
            image.paste('blue', (640, 0, 1280, 720))
            image.paste('white', (240, 100, 276, 580))
        return image


def cut(row, name='pan'):
    layer = dict(file=name, frames=[row], x=0, y=0, scale=[1, 1], opacity=1)
    return dict(row=row, layers=[layer], text='', duration=.25, dissolve=0, pause=0,
                voices=[], music='', sounds=[], music_fade=0)


class StoryboardTests(unittest.TestCase):
    def test_join_camera_and_sampling(self):
        path = Path(__file__).resolve().parents[1] / 'recipes' / 'slow-push.json'
        recipe = json.loads(path.read_bytes())
        project = dict(cps=6, cuts=[cut(0), cut(1), cut(2, 'other'), cut(3, 'other')])
        project['cuts'][3]['dissolve'] = .125
        with self.assertRaises(ValueError):
            direct(project, dict(recipe, join_camera=1))
        edited = direct(project, recipe)
        pictures = build_timeline(edited, {}.__getitem__)['pictures']
        for picture in pictures[:2]:
            self.assertEqual((picture['camera_start'], picture['camera_end']), (0, 12))
        for picture in pictures[2:]:
            self.assertNotIn('camera_start', picture)
        # 两行共享同一个运动区间，采样图像必须与合成一个连续长镜的相同帧一致。
        joined = frames(pictures[:2], Assets(), sample=lambda _: [0, 2, 5])
        long_take = dict(pictures[0], end=12)
        del long_take['camera_start'], long_take['camera_end']
        reference = frames([long_take], Assets(), sample=lambda _: [0, 2, 5, 6, 8, 11])
        first = next(reference)
        self.assertTrue(next(joined) == first)
        for a, b in zip(joined, reference, strict=True):
            self.assertTrue(a == b)
            self.assertTrue(b != first)

    def test_page_boundary_uses_previous_end_frame(self):
        project = dict(cps=6, cuts=[cut(i) for i in range(10)] + [cut(10, 'red')])
        project['cuts'][-1]['dissolve'] = .125
        pan = [dict(t=0, x=0, y=.5, zoom=2), dict(t=1, x=1, y=.5, zoom=2)]
        edited = direct(project, dict(version=1, edits=[dict(row=9, camera=pan)]))
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'sheet.png'
            for page in (0, 3):
                with self.assertRaises(ValueError):
                    storyboard(edited, Assets(), output, page)
            report = storyboard(edited, Assets(), output, 2)
            self.assertEqual(report['pages'], 2)
            self.assertEqual(report['pictures'], [dict(row=10, visual_row=10, frames=[60, 64, 68])])
            with Image.open(output) as sheet:
                self.assertEqual(sheet.getpixel((100, 100)), (85, 0, 170))
                self.assertEqual(sheet.getpixel((400, 100)), (255, 0, 0))
