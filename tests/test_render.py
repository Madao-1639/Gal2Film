import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

from gal2film.render import render


class SyntheticAssets:
    def __init__(self, tone):
        self.tone = tone

    def image(self, file, frames):
        if (file, frames) != ('rectangle', ()):
            raise KeyError((file, frames))
        return Image.new('RGBA', (320, 180), (220, 50, 30, 255))

    def read(self, file):
        if file != 'tone.ogg':
            raise KeyError(file)
        return self.tone.read_bytes()


class RenderTests(unittest.TestCase):
    def assert_export_dacl_inheritance(self, output):
        output.with_name('acl-reference.txt').touch(exist_ok=False)
        shell = shutil.which('pwsh.exe') or shutil.which('powershell.exe')
        self.assertIsNotNone(shell, 'Windows ACL check requires PowerShell')
        probe = subprocess.run([
            shell, '-NoProfile', '-NonInteractive', '-Command',
            "$ErrorActionPreference = 'Stop'; "
            "$result = foreach ($name in 'acl-reference.txt', 'film.mp4', 'film.srt') { "
            "$acl = Get-Acl -LiteralPath $name; "
            "@{Name = $name; Protected = $acl.AreAccessRulesProtected; "
            "Dacl = $acl.GetSecurityDescriptorSddlForm('Access')} }; "
            "ConvertTo-Json -Compress -InputObject @($result)",
        ], cwd=output.parent, capture_output=True, timeout=15)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        reference, *exports = json.loads(probe.stdout)
        self.assertFalse(reference['Protected'], reference)
        for acl in exports:
            with self.subTest(file=acl['Name']):
                self.assertEqual(acl['Protected'], reference['Protected'])
                self.assertEqual(acl['Dacl'], reference['Dacl'])

    def test_burn_rejects_existing_sidecar_before_encoding(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'film.mp4'
            sidecar = output.with_suffix('.srt')
            output.write_bytes(b'original video')
            sidecar.write_bytes(b'original subtitles')
            with self.assertRaisesRegex(ValueError, r'film\.srt.*更换输出文件名'):
                render({}, None, output, burn=True)
            self.assertEqual(output.read_bytes(), b'original video')
            self.assertEqual(sidecar.read_bytes(), b'original subtitles')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg 和 ffprobe')
    def test_external_and_burned_subtitles_with_audio(self):
        with tempfile.TemporaryDirectory() as temp:
            tone = Path(temp) / 'tone.ogg'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                'sine=frequency=440:sample_rate=48000:duration=0.125', '-c:a', 'libvorbis', str(tone),
            ], check=True, timeout=15)
            output = Path(temp) / 'film.mp4'
            layer = dict(file='rectangle', frames=[], opacity=1, scale=[1, 1], x=120, y=90)
            scene = dict(row=1, text='Synthetic test', layers=[layer], notes=[],
                         voices=['tone.ogg'], music='', music_fade=0, sounds=[],
                         duration=0.25, dissolve=0.125, pause=0.125)
            project = dict(cps=10, cuts=[scene], gain=dict(voice=1, music=1, se=1))
            result = render(project, SyntheticAssets(tone), output)
            self.assertEqual(result, dict(output=str(output), seconds=0.5, frames=12, tracks=1, notes=0))
            probe = subprocess.run([
                'ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-show_format',
                '-of', 'json', str(output),
            ], check=True, capture_output=True, timeout=15)
            metadata = json.loads(probe.stdout)
            self.assertCountEqual([s['codec_type'] for s in metadata['streams']], ['video', 'audio'])
            streams = {s['codec_type']: s for s in metadata['streams']}
            video, audio = streams['video'], streams['audio']
            self.assertEqual((video['codec_name'], video['pix_fmt'], video['avg_frame_rate']),
                             ('h264', 'yuv420p', '24/1'))
            self.assertEqual((video['width'], video['height'], int(video['nb_read_frames'])), (1280, 720, 12))
            self.assertEqual((audio['codec_name'], audio['sample_rate'], audio['channels']), ('aac', '48000', 2))
            self.assertAlmostEqual(float(video['duration']), 0.5, places=6)
            self.assertAlmostEqual(float(audio['duration']), 0.5, delta=1024 / 48000)
            self.assertAlmostEqual(float(metadata['format']['duration']), 0.5, delta=1024 / 48000)
            self.assertEqual(output.with_suffix('.srt').read_text(encoding='utf-8'),
                             '1\n00:00:00,125 --> 00:00:00,375\nSynthetic test\n\n')
            if sys.platform == "win32":
                self.assert_export_dacl_inheritance(output)

            burned = Path(temp) / 'burned.mp4'
            render(project, SyntheticAssets(tone), burned, burn=True)
            self.assertFalse(burned.with_suffix('.srt').exists())

            # 合成矩形位于上半屏，下方只有烧录字幕能产生亮像素。
            def bright_pixels(path, timestamp):
                frame = subprocess.run([
                    'ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-ss', timestamp,
                    '-frames:v', '1', '-vf', 'crop=1280:360:0:360', '-pix_fmt', 'gray',
                    '-f', 'rawvideo', 'pipe:1',
                ], check=True, capture_output=True, timeout=15).stdout
                self.assertEqual(len(frame), 1280 * 360)
                return sum(value > 160 for value in frame)

            self.assertEqual(bright_pixels(output, '0.25'), 0)
            self.assertGreater(bright_pixels(burned, '0.25'), 100)
            self.assertEqual(bright_pixels(burned, '0.42'), 0)


if __name__ == '__main__':
    unittest.main()
