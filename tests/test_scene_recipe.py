from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image

from gal2film.director import direct
from gal2film.film import build_timeline
from gal2film.render import analyze, render


CENTER = [dict(t=0, x=.5, y=.5, zoom=1)]
WIDE = [dict(t=0, x=-.5, y=.5, zoom=.75), dict(t=1, x=.5, y=.5, zoom=1)]


def source():
    layer = dict(slot='hero', file='sprite', x=-1280, y=0, opacity=1, scale=[1, 1], frames=[])
    cuts = [dict(row=row, text='', voices=[], music='', music_fade=0, sounds=[],
                 layers=[dict(layer, frames=[row])], duration=1, pause=0, dissolve=0)
            for row in (10, 20)]
    return dict(cuts=cuts, gain=dict(voice=1, music=1, se=1), cps=6)


class SceneRecipeTests(unittest.TestCase):
    def test_named_scene_join_and_override(self):
        project = source()
        scene = dict(camera='wide', layers=dict(hero=dict(x=4, parallax=.8)))
        recipe = dict(version=1, join_camera=True, cameras=dict(wide=WIDE), sound=dict(ducking={}),
                      rules=[dict(match='all', set=dict(scene=scene))])
        before = deepcopy((project, recipe))
        result = direct(project, recipe)
        pictures = build_timeline(result, None)['pictures']
        self.assertEqual([(p['camera_start'], p['camera_end']) for p in pictures], [(0, 48)] * 2)
        self.assertEqual(pictures[0]['scene']['camera'], WIDE)
        result['sound']['ducking']['gain'] = 0
        result['cuts'][0]['scene']['camera'].clear()
        self.assertEqual(result['cuts'][1]['scene']['camera'], WIDE)
        self.assertEqual((project, recipe), before)
        recipe['edits'] = [dict(row=10, camera=CENTER), dict(row=20, zoom=[1, 1])]
        self.assertTrue(all('scene' not in cut for cut in direct(project, recipe)['cuts']))

    def test_borrowed_scene_and_filtered_slots(self):
        project = source()
        project['cuts'][1]['layers'].append(dict(slot='sky'))
        scene = dict(camera=CENTER, focus=dict(slot='sky'))
        parts = [dict(at=0, camera=CENTER), dict(at=.5, visual_row=20, slots=['sky'])]
        recipe = dict(version=1, order=[10], edits=[dict(row=10, scene=scene, shots=parts)])
        a, b = build_timeline(direct(project, recipe), None)['pictures']
        self.assertNotIn('scene', a)
        self.assertEqual(b['scene'], scene)
        self.assertEqual(b['cut']['layers'], [dict(slot='sky')])
        parts[1]['slots'] = ['hero']
        with self.assertRaisesRegex(ValueError, 'sky'):
            direct(project, recipe)

    def test_invalid_config(self):
        for scene in [None, {}, dict(camera='missing'), dict(camera=CENTER, other={}),
                      dict(camera=CENTER, focus={'slot': 'missing'}),
                      dict(camera=CENTER, focus={'slot': 'hero', 'x': True}),
                      dict(camera=[dict(CENTER[0], zoom=.1)]),
                      *[dict(camera=CENTER, layers=dict(hero=opt)) for opt in
                        [dict(scale=0), dict(parallax=4), dict(y=float('nan')), dict(z=1)]]]:
            with self.subTest(scene=scene), self.assertRaises(ValueError):
                direct(source(), dict(version=1, edits=[dict(row=10, scene=scene)]))
        for edit in [dict(scene=dict(camera=CENTER), camera=CENTER), dict(camera='wide'),
                     dict(shots=[dict(at=0, scene=dict(camera=CENTER), camera=CENTER)])]:
            with self.assertRaises(ValueError):
                direct(source(), dict(version=1, cameras=dict(wide=WIDE), edits=[dict(row=10, **edit)]))
        with self.assertRaises(ValueError):
            direct(source(), dict(version=1, sound=dict(ducking=dict(gain=2))))
        compiled = direct(source(), dict(version=1))
        compiled['cuts'][0]['scene'] = dict(camera=CENTER, layers=dict(missing={}))
        with self.assertRaisesRegex(ValueError, 'missing'):
            build_timeline(compiled, None)

    def test_portable_recipe(self):
        recipe = json.loads((Path(__file__).resolve().parents[1] / 'recipes/scene-dialogue.json').read_bytes())
        project = source()
        project['cuts'][1].update(voices=['voice.wav'], music='song.wav')
        timeline = build_timeline(direct(project, recipe), lambda _: .5)
        self.assertIn('scene', timeline['pictures'][0])
        self.assertIn('ducking', timeline['tracks'][0])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg 和 ffprobe')
    def test_mp4_offscreen_insert_and_looping_ambience(self):
        class Assets:
            def image(self, name, frames):
                return Image.new('RGBA', (1280, 720), 'red')

            def read(self, name):
                return subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                                       'sine=f=600:r=48000:d=0.125', '-f', 'wav', '-'],
                                      capture_output=True, check=True).stdout

        project = source()
        project['cuts'][0].update(voices=['voice.wav'], text='Hello')
        scene = dict(camera=CENTER, focus=dict(slot='hero'))
        sound = dict(ambience=[dict(file='wind.wav', start=.25, end=1.75)],
                     envelopes=dict(voice=[dict(time=0, gain=.8)]))
        recipe = dict(version=1, sound=sound, edits=[dict(row=10, shots=[dict(at=0), dict(at=.5, scene=scene)])])
        result = direct(project, recipe)
        report = analyze(result, Assets())
        self.assertEqual(report['pictures'][1]['scene'], scene)
        self.assertEqual(report['tracks'][-1]['end'], 42)
        self.assertEqual(report['frames'], 48)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'scene.mp4'
            render(result, Assets(), path)

            def decoded(*args):
                return subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), *args, '-'],
                                      capture_output=True, check=True).stdout

            rgb = decoded('-vf', 'scale=2:2', '-pix_fmt', 'rgb24', '-f', 'rawvideo')
            self.assertEqual(len(rgb), 48 * 12)
            for i in range(48):
                self.assertAlmostEqual(rgb[i * 12], 255 if 12 <= i < 24 else 0, delta=10)
            pcm = np.frombuffer(decoded('-ac', '1', '-ar', '48000', '-f', 'f32le'), dtype='<f4')
            for frame in [1, 9, 21, 25, 40]:
                self.assertGreater(np.std(pcm[frame*2000:(frame+1)*2000]), .02)
            self.assertLess(np.std(pcm[88000:95000]), .001)
            self.assertEqual(path.with_suffix('.srt').read_text(encoding='utf8').count('-->'), 1)
