from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

from gal2film.film import SIZE
from gal2film.render import compose, render


CG_A = (208, 48, 48)
CG_B = (48, 48, 208)
BODY = (48, 208, 48)
FACES = ((232, 216, 48), (232, 48, 216))


class SyntheticAssets:
    def image(self, file, frames):
        if (file, frames) in (('cg-a', ()), ('cg-b', ())):
            return Image.new('RGBA', SIZE, (*(CG_A if file == 'cg-a' else CG_B), 255))
        if file == 'sprite' and frames in ((0,), (1,)):
            sprite = Image.new('RGBA', (256, 320))
            sprite.paste((*BODY, 255), (32, 32, 224, 288))
            sprite.paste((*FACES[frames[0]], 255), (96, 64, 160, 128))
            return sprite
        raise KeyError((file, frames))


def layer(file, frames=(), x=0, y=0):
    return dict(file=file, frames=list(frames), x=x, y=y, scale=[1, 1], opacity=1)


class PlacementTests(unittest.TestCase):
    def test_fractional_negative_position_ignores_metadata(self):
        sprite = layer('sprite', (0,), -31.6, -30.6)
        sprite['position_source'] = 'auto'
        frame = compose([sprite], SyntheticAssets().image)
        self.assertEqual(frame.getbbox(), (0, 1, 192, 257))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), '需要 FFmpeg 和 ffprobe')
class VisualExportTests(unittest.TestCase):
    def test_mp4_shows_sprite_expression_and_cg_transition(self):
        cuts = []
        for row, (cg, face, dissolve) in enumerate((('cg-a', 0, 0), ('cg-a', 1, 0), ('cg-b', 1, 0.25))):
            cuts.append(dict(row=row, text='', layers=[layer(cg), layer('sprite', (face,), 320, 160)],
                             notes=[], voices=[], music='', music_fade=0, sounds=[],
                             duration=0.25, dissolve=dissolve, pause=0))
        project = dict(cps=10, cuts=cuts, gain=dict(voice=1, music=1, se=1))
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'visual.mp4'
            render(project, SyntheticAssets(), output, burn=False)
            rgb = subprocess.run([
                'ffmpeg', '-v', 'error', '-nostdin', '-i', str(output), '-map', '0:v:0',
                '-pix_fmt', 'rgb24', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1',
            ], check=True, capture_output=True, timeout=30).stdout

        width, height = SIZE
        stride = width * height * 3
        self.assertEqual(len(rgb), 24 * stride)
        # 24 fps：两段各 6 帧，第三段含 6 帧溶接和 6 帧稳定画面。
        for index, background, face in (
            (3, CG_A, FACES[0]), (9, CG_A, FACES[1]),
            (14, (128, 48, 128), FACES[1]), (21, CG_B, FACES[1]),
        ):
            for region, x, y, expected in (
                ('背景', 128, 128, background), ('立绘透明处', 336, 176, background),
                ('立绘身体', 448, 352, BODY), ('表情', 448, 256, face),
            ):
                with self.subTest(frame=index, region=region):
                    # 只取色块内部，避开有损编码和色度抽样影响最大的边缘。
                    for dy in (-4, 0, 4):
                        for dx in (-4, 0, 4):
                            offset = index * stride + ((y + dy) * width + x + dx) * 3
                            actual = tuple(rgb[offset:offset + 3])
                            self.assertLessEqual(max(abs(a - b) for a, b in zip(actual, expected)), 16,
                                                 f'像素 ({x + dx}, {y + dy})：{actual}，预期 {expected}')

    def test_wav_voice_is_audible(self):
        with tempfile.TemporaryDirectory() as temp:
            tone = Path(temp) / 'tone.WaV'
            subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                            'sine=frequency=440:duration=0.125', str(tone)], check=True, timeout=15)

            class Assets(SyntheticAssets):
                def read(self, name):
                    if name != tone.name:
                        raise KeyError(name)
                    return tone.read_bytes()

            output = Path(temp) / 'voice.mp4'
            cut = dict(row=0, text='', layers=[layer('cg-a')], voices=[tone.name],
                       music='', sounds=[], duration=0.25, dissolve=0, pause=0)
            result = render(dict(cps=10, cuts=[cut], gain=dict(voice=1)), Assets(), output)
            self.assertEqual(result['notes'], 0)
            pcm = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(output),
                                  '-map', '0:a:0', '-f', 'u8', 'pipe:1'],
                                 check=True, capture_output=True, timeout=15).stdout
            self.assertGreater(max(pcm) - min(pcm), 10)

    def test_reject_unsafe_audio_names_before_read(self):
        with tempfile.TemporaryDirectory() as temp:
            for name in ('image.png', 'voice.wav.exe', 'https://example.org/a.wav', 'file:a.ogg',
                         '../tone.wav', r'..\tone.wav', 'audio/../tone.mp3', r'audio\..\tone.flac'):
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, '不支持的音频素材'):
                    cut = dict(dissolve=0, voices=[name])
                    render(dict(cps=10, cuts=[cut]), SyntheticAssets(), Path(temp) / 'bad.mp4')
