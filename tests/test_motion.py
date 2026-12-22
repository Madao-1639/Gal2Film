from pathlib import Path
import tempfile
import unittest

from PIL import Image

from gal2film.engines.advhd import scenes
from gal2film.film import SIZE, build_timeline
from gal2film.film.motion import preroll
from gal2film.render import frames, storyboard
from gal2film.render.video import _eval_layers


class Assets:
    def image(self, name, sel):
        return Image.new('RGBA', SIZE, 'white')

    def is_animated(self, name):
        return name == 'movie'

    def video_frame(self, name, index):
        return Image.new('RGBA', (1, 1), (index, 0, 0, 255))


def cut(row, layers):
    return dict(row=row, layers=layers, text='', dissolve=0, pause=0, music_fade=0,
                music='', voices=[], sounds=[])


class MotionTests(unittest.TestCase):
    def test_page_ten_second_fade(self):
        fade = {'id': 'fade', 'from': 0, 'to': 1, 'prop': 'opacity', 'duration': 12}
        layer = dict(file='still', frames=[], scale=[1, 1], x=0, y=0, opacity=1, animations=[fade])
        project = dict(cps=6, cuts=[dict(cut(i, [layer]), duration=1) for i in range(11)])
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / 'sheet.png'
            storyboard(project, Assets(), dest, page=2)
            with Image.open(dest) as sheet:
                self.assertEqual(sheet.getpixel((100, 100)), (212, 212, 212))

    def test_movie_binding_clock_per_layer(self):
        layer = dict(movie_id='m1', file='movie', frames=[], scale=[1, 1], x=0, y=0, opacity=1)
        other = dict(layer, movie_id='m2', x=1)
        shots = [dict(start=8, at=8, end=12, cut=cut(0, [layer])),
                 dict(start=12, at=12, end=14, cut=cut(1, [layer, other])),
                 dict(start=14, at=14, end=15, cut=cut(2, [dict(layer, movie_id='m3'), other]))]
        self.assertEqual([(rgb[0], rgb[3]) for rgb in frames(shots, Assets())],
                         [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 1), (0, 2)])

    def test_preroll_keeps_voice_time_but_not_track(self):
        layer = dict(movie_id='m1', file='movie', frames=[], scale=[1, 1], x=0, y=0, opacity=1)
        cuts = [dict(cut(0, [layer]), voices=['voice.ogg'], pause=.25, dissolve=.5), cut(1, [layer])]
        project = dict(cps=6, cuts=cuts[1:], preroll=preroll(cuts, 1))
        timeline = build_timeline(project, {'voice.ogg': 2}.__getitem__)
        self.assertEqual(timeline['tracks'], [])
        self.assertEqual(next(frames(timeline['pictures'], Assets()))[0], 66)

    def test_sequential_steps_and_parallel_properties(self):
        stream = [(0, 0x33, ['st01', 'still', 1, 1]),
                  (1, 0x47, ['st01', 'effect', 1, 0, 0, 6, 0, 0, 0, .25, 0, 0]),
                  (2, 0x47, ['st01', 'effect', 1, 0, 0, -6, 0, 0, 0, .25, 0, 0]),
                  (3, 0x47, ['st01', 'effect', 3, 0, 0, 0, 0, 360, 0, .5, 0, 0]),
                  (4, 0x48, ['st01', 'effect', 1, 0, 0, '']), (5, 0x14, [0, '', '', 0])]
        layers = scenes(stream)[0]['layers']
        origins = {}
        samples = [_eval_layers(layers, i, origins)[0] for i in (0, 3, 6, 9, 12, 18, 24, 30)]
        self.assertEqual([s['x'] for s in samples], [0, 3, 6, 3, 0, 6, 0, 0])
        self.assertEqual([s['rotation'] for s in samples], [0, 90, 180, 270, 0, 180, 360, 360])

    def test_sine_easing_and_in_out_and_hidden_bind(self):
        stream = [(0, 0x33, ['bg01', 'still', 0, 1]),
                  (1, 0x33, ['st01', 'still', 1, 1]),
                  (2, 0x47, ['st01', 'e', 1, 3, 0, 100, 0, 0, 0, 1.0, 0, 0]),
                  (3, 0x48, ['st01', 'e', 0, 0, 0, '']),
                  (4, 0x14, [0, '', '', 0])]
        layers = scenes(stream)[0]['layers']
        self.assertEqual(layers[0]['opacity'], 0)
        self.assertEqual(layers[1]['animations'][0]['ease'], 'in_out')
        origins = {layers[1]['animations'][0]['id']: 0}
        mid = _eval_layers(layers, 12, origins)[1]['x']
        qtr = _eval_layers(layers, 6, origins)[1]['x']
        self.assertAlmostEqual(mid, 50.0, places=4)
        self.assertAlmostEqual(qtr, 14.6447, places=3)

    def test_multi_stage_intro_hold_and_preroll_consistency(self):
        stream = [
            (0, 0x33, ['bg01', 'still', 1, 1]),
            (1, 0x65, [0, 0, 0.25, 0.0, 2, '']),
            (2, 0x11, ['timer01', 0, 0.25]),
            (3, 0x12, ['timer01', 1, '']),
            (4, 0x35, ['bg01', 'movie', 1, 1, 1]),
            (5, 0x65, [100, 0, 0.5, 0.0, 2, '']),
            (6, 0x1e, ['bgm01', 'theme.ogg']),
            (7, 0x14, [0, '', '第一句', 0]),
            (8, 0x14, [1, '', '第二句', 0]),
        ]
        all_cuts = scenes(stream)
        self.assertEqual(len(all_cuts[0]['intro']), 1)
        self.assertEqual(all_cuts[0]['intro'][0]['hold'], 0.25)
        self.assertEqual(all_cuts[0]['landing']['music'], '')
        full_tl = build_timeline(dict(cps=6, cuts=all_cuts), lambda _: 0)
        part_tl = build_timeline(dict(cps=6, cuts=all_cuts[1:], preroll=preroll(all_cuts, 1)), lambda _: 0)
        # BGM starts after landing dissolve (intro 12f + main dissolve 12f = 24f)
        self.assertEqual(full_tl['tracks'][0]['start'], 24)
        # Second row movie frame index matches between continuous and sliced playback
        full_frames = list(frames(full_tl['pictures'], Assets()))
        part_frames = list(frames(part_tl['pictures'], Assets()))
        row1_start = full_tl['shots'][1]['start']
        self.assertEqual(full_frames[row1_start][0], part_frames[0][0])

    def test_white_occlusion_note_is_diagnostic_only(self):
        stream = [
            (0, 0x33, ['st03', 'BG00_02S.PNG', 1, 1]),
            (1, 0x65, [22, 0, 0.3, 0.0, 2, '']),
            (2, 0x33, ['bg01', 'BG02_01B.PNG', 1, 4]),
            (3, 0x65, [0, 0, 1.0, 0.0, 0, '']),
            (4, 0x14, [0, '', '回忆', 0]),
        ]
        cut0, = scenes(stream)
        self.assertEqual([l['slot'] for l in cut0['layers']], ['bg01', 'st03'])
        self.assertTrue(any('上层白幕 st03' in n for n in cut0['notes']))
