from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

from gal2film.engines.advhd import archives


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg')
class MovieCacheTests(unittest.TestCase):
    def compare(self, path, width, height):
        raw = subprocess.run(
            ['ffmpeg', '-v', 'error', '-i', str(path), '-vf', 'fps=24',
             '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
            stdout=subprocess.PIPE, check=True,
        ).stdout
        stride = width * height * 3
        count, remainder = divmod(len(raw), stride)
        self.assertEqual(remainder, 0)
        self.assertGreater(count, 0)
        source = object.__new__(archives.Archives)
        source.movies = {path.name.lower(): path}
        for i in (0, 1, 8, 9, count - 1, count, count * 5 + 2, -1, count // 2, 0):
            frame = source.video_frame(path.name, i)
            self.assertEqual(frame.mode, 'RGBA')
            pos = i % count * stride
            self.assertTrue(frame.convert('RGB').tobytes() == raw[pos:pos + stride], i)
        self.assertLessEqual(archives._movie_block.cache_info().currsize, 2)

    def test_synthetic(self):
        with tempfile.TemporaryDirectory(dir='.') as folder:
            path = Path(folder) / 'sample.mkv'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=size=64x48:rate=30000/1001:duration=1.1',
                            '-c:v', 'ffv1', str(path)], check=True)
            budget = archives._BLOCK_BYTES
            try:
                archives._BLOCK_BYTES = 64 * 48 * 3 * 3
                self.compare(path, 64, 48)
                # 保留已探测的帧数，模拟后续块读取不足。
                subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                                'color=size=64x48:rate=24:duration=0.08',
                                '-c:v', 'ffv1', str(path)], check=True)
                archives._movie_block.cache_clear()
                with self.assertRaisesRegex(ValueError, '截断'):
                    archives._movie_block(str(path), 0)
            finally:
                archives._BLOCK_BYTES = budget
                archives._movie_block.cache_clear()

    def test_real_movie(self):
        path = Path(os.getenv('GAL2FILM_TEST_GAME', '.')) / 'EFMOVIE_08_04.DAT'
        if not path.is_file():
            self.skipTest('缺少真实影片')
        self.compare(path, 1280, 720)
