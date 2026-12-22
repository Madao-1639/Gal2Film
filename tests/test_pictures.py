import unittest

from gal2film.film import build_timeline, schedule


CAM = [dict(t=0, x=.5, y=.5, zoom=1)]
PART = dict(at=0, visual_row=9, layers=[], black=False)


class PictureTests(unittest.TestCase):
    def setUp(self):
        self.cut = dict(row=7, text='甲', voices=['v'], music='m', music_fade=0,
                        sounds=[], duration=1, dissolve=.25, pause=.25, layers=[],
                        zoom=[1, 2], camera=CAM)
        self.project = dict(cps=6, director_version=1, cuts=[self.cut])

    def build(self):
        return build_timeline(self.project, lambda _: 1)

    def test_split(self):
        other = [dict(CAM[0], zoom=2)]
        self.cut['shots'] = [PART, dict(PART, at=.5, camera=other, dissolve=.125),
                             dict(PART, at=.9, black=True)]
        result = self.build()
        pictures = result['pictures']
        self.assertEqual([(p['start'], p['at'], p['end']) for p in pictures],
                         [(0, 6, 18), (18, 21, 32), (32, 32, 36)])
        self.assertEqual([p['camera'] for p in pictures], [CAM, other, CAM])
        self.assertEqual(pictures[-1]['cut'], dict(row=7, visual_row=9, layers=[],
                                                    black=True, zoom=[1, 2]))
        self.assertEqual(len(result['shots']), 1)
        self.assertEqual([(p['at'], p['off']) for p in result['captions']], [(6, 30)])
        self.assertEqual([t['start'] for t in result['tracks']], [0, 6])
        shots, tracks = schedule(self.project, lambda _: 1)
        self.assertEqual(shots, result['shots'])
        self.assertNotIn('source', tracks[0])

    def test_camera_and_legacy(self):
        picture, = self.build()['pictures']
        self.assertIs(picture['camera'], CAM)
        self.assertNotIn('camera', picture['cut'])
        del self.project['director_version']
        self.cut.update(camera=[], shots=[])
        result = self.build()
        self.assertIs(result['pictures'], result['shots'])
        self.assertNotIn('camera', result['pictures'][0])

    def test_invalid(self):
        for parts in ([], None, [dict(PART, at=.001)], [dict(PART, dissolve=0)],
                      [PART, dict(PART, at=.1)], [PART, dict(PART, at=.999)],
                      [PART, dict(PART, at=.6), dict(PART, at=.4)],
                      [PART, dict(PART, at=.5), dict(PART, at=.501)],
                      [dict(PART, camera=[])], [dict(PART, visual_row=True)],
                      [dict(PART, layers=None)], [dict(PART, black=0)],
                      *([PART, dict(PART, at=t)] for t in (-1, 1, True)),
                      *([PART, dict(PART, at=.5, dissolve=d)] for d in (-1, 1, False))):
            with self.subTest(parts=parts), self.assertRaisesRegex(ValueError, '行 7'):
                self.cut['shots'] = parts
                self.build()
