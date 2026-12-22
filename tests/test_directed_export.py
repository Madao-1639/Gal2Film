from array import array
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from gal2film.director import direct
from gal2film.render import render


def ffmpeg(*args):
    return subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', *args, 'pipe:1'],
                          capture_output=True, check=True, timeout=30).stdout


class SyntheticAssets:
    def image(self, file, frames):
        return Image.new('RGBA', (1280, 720), file)

    def read(self, file):
        hz, seconds = {'se.wav': (440, 2), 'voice.wav': (880, 0.5)}[file]
        return ffmpeg('-f', 'lavfi', '-i', f'sine=f={hz}:r=48000:d={seconds}', '-f', 'wav')


def cut(row, color, duration):
    layer = dict(file=color, frames=[], opacity=1, scale=[1, 1], x=0, y=0)
    return dict(row=row, text='', layers=[layer], voices=[], music='', music_fade=0,
                sounds=[], duration=duration, dissolve=0, pause=0, notes=[])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg 和 ffprobe')
class DirectedExportTests(unittest.TestCase):
    def test_timed_sound_j_cut_and_visual_replacement(self):
        cuts = [cut(10, 'red', 1.5), cut(20, 'green', 0.75), cut(30, 'blue', 0.25)]
        cuts[1].update(text='Hello', voices=['voice.wav'], pause=0.25)
        project = dict(cps=15, cuts=cuts, gain=dict(voice=1, music=1, se=1))
        recipe = dict(version=1, edits=[
            dict(row=10, sounds=[dict(slot='s', file='se.wav', offset=0.25),
                                 dict(slot='s', stop=0, offset=0.75)]),
            dict(row=20, visual_row=30, voice_offset=-0.25, subtitle_offset=0.125),
        ])
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'directed.mp4'
            render(direct(project, recipe), SyntheticAssets(), output, burn=False)
            pcm = array('h', ffmpeg('-i', str(output), '-ac', '1', '-ar', '48000', '-f', 's16le'))
            rgb = ffmpeg('-i', str(output), '-vf', r'select=eq(n\,33)+eq(n\,39),scale=1:1',
                         '-fps_mode', 'passthrough', '-pix_fmt', 'rgb24', '-threads:v', '1', '-f', 'rawvideo')
            srt = output.with_suffix('.srt').read_text(encoding='utf-8')

        # 避开 AAC 边界：两秒长的音效必须提前停止，语音应在 1.25–1.75 秒独立出现。
        for ms, audible in [(100, False), (300, True), (600, True), (800, False),
                            (1100, False), (1325, True), (1600, True), (1800, False)]:
            with self.subTest(ms=ms):
                window = pcm[ms * 48:(ms + 100) * 48]
                self.assertEqual(len(window), 4800)
                level = sum(map(abs, window)) / len(window)
                if audible:
                    self.assertGreater(level, 500)
                else:
                    self.assertLess(level, 50)
        # 第 33 帧已经起声但仍是红色，第 39 帧应为替换后的蓝色而不是绿色。
        self.assertEqual(len(rgb), 6)
        for actual, expected in zip(rgb, (255, 0, 0, 0, 0, 255)):
            self.assertAlmostEqual(actual, expected, delta=12)
        self.assertEqual(srt, '1\n00:00:01,625 --> 00:00:02,375\nHello\n\n')
