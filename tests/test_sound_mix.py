from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import numpy as np

from gal2film.render.mix import audio


@unittest.skipUnless(shutil.which('ffmpeg'), '需要 FFmpeg')
class SoundMix(unittest.TestCase):
    def render(self, tracks):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)

            def run(*args):
                return subprocess.run(['ffmpeg', '-v', 'error', *args], cwd=work,
                                      stdout=subprocess.PIPE, check=True).stdout

            for name, signal in [('a.wav', '0.25|-0.125'), ('b.wav', '0|0.25')]:
                run('-f', 'lavfi', '-i', f'aevalsrc={signal}:s=48000:d=0.125',
                    '-c:a', 'pcm_f32le', name)
            args, graph = audio(tracks, {'music': 0.5, 'se': 0}, 2, lambda name: work / name)
            run('-f', 'lavfi', '-i', 'color=s=16x16:d=2', *args, '-filter_complex', graph,
                '-map', '[mix]', '-c:a', 'pcm_f32le', 'mix.wav')
            data = run('-i', 'mix.wav', '-f', 'f32le', '-')
            samples = np.frombuffer(data, dtype='<f4')
            self.assertEqual(len(samples), 96000 * 2)
            return samples[::2], samples[1::2]

    def test_absolute_curves(self):
        left, right = self.render([dict(kind='ambience', file='a.wav', start=6, length=1.5,
                                       fade=0.25, fade_in=0.25, gain=0.8,
                                       envelope=[[12, 0.5], [36, 1]],
                                       ducking=[[0, 1], [24, 0.5], [48, 1]])])
        t = np.arange(96000) / 48000
        envelope = np.clip(0.25 + t / 2, 0.5, 1)
        duck = 0.5 + abs(t - 1) / 2
        fade = np.clip((0.75 - abs(t - 1)) * 4, 0, 1)
        expected = 0.2 * envelope * duck * fade
        np.testing.assert_allclose(left, expected, atol=1e-6)
        np.testing.assert_allclose(right, -expected / 2, atol=1e-6)

    def test_crossfade(self):
        left, right = self.render([
            dict(kind='music', file='a.wav', start=0, length=1.5, fade=1, envelope=[[0, 1]]),
            dict(kind='music', file='b.wav', start=12, length=1.5, fade=0, fade_in=1, gain=2)])
        incoming = np.clip(np.arange(96000) / 48000 - 0.5, 0, 1)
        np.testing.assert_allclose(left, 0.125 * (1 - incoming), atol=1e-6)
        np.testing.assert_allclose(right, 0.25 * incoming - left / 2, atol=1e-6)

    def test_legacy_graph(self):
        track = dict(kind='music', file='a.wav', start=6, length=1.5, fade=0.5)
        args, graph = audio([track], {'music': 0.5}, 2, Path)
        self.assertEqual(args, ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=2',
                                '-stream_loop', '-1', '-i', 'a.wav'])
        self.assertEqual(graph, '[2:a]aresample=48000,atrim=duration=1.5,asetpts=PTS-STARTPTS,'
                         'volume=0.5,afade=t=out:st=1.0:d=0.5,adelay=12000S:all=1[a2];\n'
                         '[1:a][a2]amix=inputs=2:duration=first:normalize=0,'
                         'alimiter=limit=0.94:level=false:latency=true[mix]')
