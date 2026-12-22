import unittest
from unittest.mock import patch

from PIL import Image

from gal2film.film import SIZE, camera
from gal2film.render.video import compose, frames


RED = bytes((255, 0, 0))
BLACK = bytes(3)


def layer(slot, x=0, y=0, **changes):
    return dict(file=slot, slot=slot, x=x, y=y, frames=[], scale=[1, 1], opacity=1) | changes


def shot(planes, **options):
    scene = dict(camera=[dict(t=0, x=.5, y=.5, zoom=1)]) | options
    return dict(start=0, at=0, end=1, cut=dict(layers=planes), scene=scene)


def pixel(data, x, y):
    i = 3 * (y * SIZE[0] + x)
    return data[i:i + 3]


class SceneTests(unittest.TestCase):
    def image(self, file, records):
        if file == 'edge':
            src = Image.new('RGBA', (2, 1), (0, 255, 0, 0))
            src.alpha_composite(Image.new('RGBA', (1, 1), 'red'))
            return src
        return Image.new('RGBA', (20, 10), file)

    def render(self, picture, pose=(.5, .5, 1)):
        key = dict(zip(('x', 'y', 'zoom'), pose), t=0)
        picture['scene']['camera'] = [key]
        return next(frames([picture], self))

    def test_identity(self):
        layers = [layer('red', -3, -2), layer('blue', 5, 3, opacity=.5)]
        self.assertEqual(self.render(shot(layers)), compose(layers, self.image).tobytes())

    def test_offstage_and_parallax(self):
        picture = shot([layer('red', -300), layer('blue', 0, 20)],
                       layers={'blue': dict(parallax=0)})
        data = self.render(picture, (.25, .5, 1))
        self.assertEqual(pixel(data, 19, 0), BLACK)
        self.assertEqual(pixel(data, 20, 0), RED)
        self.assertEqual(pixel(data, 0, 20), bytes((0, 0, 255)))

    def test_focus_scale_and_zoom(self):
        picture = shot([layer('red', -800, -500, scale=[2, 1])], focus=dict(slot='red', x=.25))
        picture['scene']['layers'] = {'red': dict(scale=2)}
        data = self.render(picture, (.5, .5, 2))
        self.assertEqual(pixel(data, 600, 340), RED)
        self.assertEqual(pixel(data, 759, 379), RED)
        self.assertEqual(pixel(data, 760, 380), BLACK)

    def test_fractional_premultiplied(self):
        picture = shot([layer('edge', .5)])
        data = self.render(picture)
        self.assertIn(pixel(data, 1, 0), [bytes((n, 0, 0)) for n in (127, 128)])

    def test_sample_cross_row_and_dissolve(self):
        keys = [dict(t=0, x=.5, y=.5, zoom=1), dict(t=1, x=.25, y=.5, zoom=1)]
        first = shot([layer('red')], camera=keys)
        first.update(end=3, camera_start=0, camera_end=5)
        second = shot([layer('blue')], camera=keys)
        second.update(start=3, at=5, end=5, camera_start=0, camera_end=5)
        with patch.object(camera, 'camera_pose', wraps=camera.camera_pose) as pose:
            data = list(frames([first, second], self, sample=lambda s: [2] if s is first else [0, 1]))
        self.assertEqual([c.args[1] for c in pose.call_args_list], [.5, .75, 1])
        self.assertEqual(pixel(data[0], 160, 0), RED)
        self.assertEqual(pixel(data[1], 160, 0), bytes((127, 0, 0)))
        self.assertEqual(pixel(data[1], 240, 0), bytes((0, 0, 127)))
        self.assertEqual(pixel(data[2], 320, 0), bytes((0, 0, 255)))

    def test_real_pose(self):
        picture = shot([layer('red', -320)], camera=[dict(t=0, x=.25, y=.5, zoom=1)])
        self.assertEqual(pixel(next(frames([picture], self)), 0, 0), RED)

    def test_filter_override(self):
        picture = shot([layer('red', filter='sepia')], layers={'red': dict(filter='')})
        self.assertEqual(pixel(self.render(picture), 0, 0), RED)
        with self.assertRaises(ValueError):
            camera.validate_scene(dict(camera=[dict(t=0, x=.5, y=.5, zoom=1)],
                                       layers={'red': dict(filter='blur')}))
