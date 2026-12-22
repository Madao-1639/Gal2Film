import unittest

from PIL import Image

from gal2film.film.camera import camera_box, validate_camera
from gal2film.render.video import frames


def key(t=0, x=.5, y=.5, zoom=2, **extra):
    return dict(t=t, x=x, y=y, zoom=zoom, **extra)


class CameraTests(unittest.TestCase):
    def test_validation(self):
        for camera in ([key()], [key(), key(.2), key(1)]):
            self.assertIs(validate_camera(camera), camera)
        for bad in (None, [], (key(),), [1], [{}], [key(foo=1)], [key(ease=[])],
                    [key(ease='fast')], [key(.1)], [key(), key(.9)],
                    [key(), key(.5), key(.5), key(1)], [key(), key(.8), key(.4), key(1)],
                    [key(x=-.1)], [key(y=1.1)], [key(zoom=.9)], [key(zoom=3.1)]):
            with self.subTest(camera=bad), self.assertRaises(ValueError):
                validate_camera(bad)
        for name in key():
            for value in (True, False, None, '1', float('nan'), float('inf')):
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    validate_camera([{**key(), name: value}])

    def test_geometry(self):
        self.assertEqual(camera_box([key()], 1), (320, 180, 960, 540))
        self.assertEqual(camera_box([key(x=1, y=0)], 0), (640, 0, 1280, 360))
        self.assertEqual(camera_box([key(x=0, y=1)], .3), (0, 360, 640, 720))
        self.assertEqual(camera_box([key(x=1, y=0, zoom=1)], 0), (0, 0, 1280, 720))
        self.assertEqual(camera_box([key(zoom=1), key(1, zoom=3)], .5), (320, 180, 960, 540))
        for p in (-.1, 1.1, True, float('nan')):
            with self.assertRaises(ValueError):
                camera_box([key()], p)

    def test_segments(self):
        for ease, u in [('linear', .25), ('smooth', .15625), ('in', .0625), ('out', .4375)]:
            camera = [key(), key(.5, .25, .25, ease=ease), key(1, .75, .75)]
            self.assertEqual(camera_box(camera, .5), (0, 0, 640, 360))
            self.assertEqual(camera_box(camera, .625)[:2], (640 * u, 360 * u))
            self.assertEqual(camera_box(camera, 1), (640, 360, 1280, 720))

    def test_render(self):
        class Assets:
            def image(self, file, indices):
                return Image.new('RGBA', (640, 720), 'white')

        layer = dict(file='left', frames=[], x=0, y=0, opacity=1, scale=(1, 1))
        cut = dict(layers=[layer], zoom=[1, 1])
        pan = [key(x=0), key(1, x=1)]
        shots = [dict(cut=cut, start=0, at=0, end=3, camera=pan),
                 dict(cut=cut, start=3, at=5, end=6, camera=pan[:1]),
                 dict(cut=cut, start=6, at=6, end=7, camera=pan),
                 dict(cut=cut, start=7, at=7, end=8)]
        pixels = [(data[300], data[3000]) for data in frames(shots, Assets())]
        self.assertEqual(pixels, [(255, 255), (255, 0), (0, 0), (127, 127),
                                  (255, 255), (255, 255), (255, 255), (255, 0)])
