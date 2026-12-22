import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from gal2film.director import direct
from gal2film.film import SIZE
from gal2film.render import analyze, render


RED, GREEN, BLUE = (210, 30, 30), (30, 210, 30), (30, 30, 210)


def ffmpeg(*args):
    return subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', *args, 'pipe:1'],
                          capture_output=True, check=True, timeout=30).stdout


class Assets:
    def image(self, file, frames):
        if file == 'insert':
            return Image.new('RGBA', SIZE, (*BLUE, 255))
        if file != 'main':
            raise KeyError(file)
        image = Image.new('RGBA', SIZE, (*RED, 255))
        image.paste((*GREEN, 255), (640, 0, 1280, 720))
        return image

    def read(self, name):
        if name != 'pulse.wav':
            raise KeyError(name)
        return self.pulse


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg 和 ffprobe')
class CameraExportTests(unittest.TestCase):
    def test_pan_insert_and_return_keep_one_caption_and_voice(self):
        assets = Assets()
        pan = [dict(t=0, x=0, y=0.5, zoom=2, ease='smooth'), dict(t=1, x=1, y=0.5, zoom=2)]
        cuts = []
        for row, file, text in [(10, 'main', '横移'), (20, 'insert', '插图')]:
            layer = dict(file=file, frames=[], x=0, y=0, scale=[1, 1], opacity=1)
            cuts.append(dict(row=row, layers=[layer], text=text, voices=['pulse.wav'],
                             music='', music_fade=0, sounds=[], notes=[],
                             dissolve=0.25, duration=1.5, pause=0.25))
        recipe = dict(version=1, order=[10], cameras=dict(pan=pan), edits=[dict(row=10, shots=[
            dict(at=0, camera='pan'), dict(at=0.5, visual_row=20, dissolve=0.125), dict(at=0.75)])])
        project = direct(dict(cps=10, gain=dict(voice=1, music=1, se=1), cuts=cuts), recipe)
        with tempfile.TemporaryDirectory() as temp:
            tone = Path(temp) / 'pulse.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                            'sine=frequency=440:duration=0.125', str(tone)], check=True, timeout=15)
            assets.pulse = tone.read_bytes()
            output = Path(temp) / 'camera.mp4'
            render(project, assets, output, burn=False)
            srt = output.with_suffix('.srt').read_text(encoding='utf-8-sig')
            rgb = ffmpeg('-i', str(output), '-map', '0:v:0', '-vf', 'crop=1280:2:0:360',
                         '-pix_fmt', 'rgb24', '-threads:v', '1', '-f', 'rawvideo')
            pcm = ffmpeg('-i', str(output), '-map', '0:a:0', '-ac', '1', '-ar', '24000', '-f', 'u8')

        self.assertEqual(len(rgb), 48 * 1280 * 2 * 3)
        # 同一对采样点依次看到左半、跨中线、右半；返回首帧即恢复全景。
        for frame, left, right in [(2, (105, 15, 15), (105, 15, 15)), (6, RED, RED),
                                   (12, RED, GREEN), (23, GREEN, GREEN),
                                   (24, (30, 150, 90), (30, 150, 90)),
                                   (26, BLUE, BLUE), (35, BLUE, BLUE),
                                   (36, RED, GREEN), (47, RED, GREEN)]:
            for x, expected in [(320, left), (960, right)]:
                with self.subTest(frame=frame, x=x):
                    offset = (frame * 2560 + x) * 3
                    actual = tuple(rgb[offset:offset + 3])
                    self.assertLessEqual(max(abs(a - b) for a, b in zip(actual, expected)), 16,
                                         f'{actual} != {expected}')
        self.assertEqual(srt.count('-->'), 1)
        self.assertIn('00:00:00,250 --> 00:00:01,750', srt)
        self.assertEqual(srt.count('横移'), 1)
        self.assertNotIn('插图', srt)
        # 每帧 1000 个采样点，给 AAC 边缘留一帧余量。
        self.assertGreaterEqual(len(pcm), 47000)
        self.assertGreater(max(pcm[6000:9000]) - min(pcm[6000:9000]), 10)
        self.assertLess(max(abs(v - 128) for v in pcm[:5000] + pcm[10000:]), 5)

        report = analyze(project, assets)
        self.assertEqual(len(report['shots']), 1)
        self.assertEqual([(t['kind'], t['start']) for t in report['tracks']], [('voice', 6)])
        pictures = report['pictures']
        self.assertEqual([(p['row'], p['visual_row'], p['start'], p['at'], p['end']) for p in pictures],
                         [(10, 10, 0, 6, 24), (10, 20, 24, 27, 36), (10, 10, 36, 36, 48)])
        self.assertEqual(pictures[0]['camera'], pan)
        self.assertFalse(pictures[2]['camera'])
