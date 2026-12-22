"""逐字节比对 Gallery 的原始图层；不加载浏览器或执行素材脚本。"""
import base64
import hashlib
import inspect
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest
import zlib

from PIL import Image


GALLERY = Path(__file__).resolve().parents[3] / 'KOT_Gallery'
FRAMES = ((53, 9), (53, 29), (0, 9, 53))
RAW_PREFIX = 'window.KOTORI_RAW=window.KOTORI_RAW||{};Object.assign(window.KOTORI_RAW,'
# 锁定人工审阅过的函数体；外部网页改动后必须重新审阅，不能直接执行。
REVIEWED = (
    (r'^  function div255\([^\n]*?\}(?= +//)', '261e0102ede098a81359745f1ff659ab8be546f40024aa31cede696fa8e90054'),
    (r'^  function overInto\(.*?\n  \}', '9f9bc488de4130f05b72d05e501be65a4567fe511ca529d6198add54082d4ba6'),
)
DRIVER = '''
const {width, height, frames, layers} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const dst = new Uint8ClampedArray(width * height * 4);
for (const id of frames.sort((a, b) => b - a)) {
    const {x, y, w, h, rgba} = layers[id];
    overInto(dst, Buffer.from(rgba, 'base64'), width, x, y, w, h);
}
process.stdout.write(Buffer.from(dst));
'''


class GalleryEquivalence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which('node')
        if not cls.node:
            raise unittest.SkipTest('未找到本机 Node.js')
        viewer = GALLERY / 'viewer.html'
        manifest = GALLERY / 'manifest.json'
        for path in (viewer, manifest):
            if not path.is_file():
                raise unittest.SkipTest(f'缺少外部 Gallery 文件：{path}')
        source = viewer.read_text(encoding='utf-8')
        functions = []
        for pattern, digest in REVIEWED:
            matches = re.findall(pattern, source, re.M | re.S)
            if len(matches) != 1 or hashlib.sha256(matches[0].encode()).hexdigest() != digest:
                raise AssertionError(f'Gallery 函数与审阅版本不一致：{pattern}')
            functions.extend(matches)
        cls.script = '\n'.join([*functions, DRIVER])
        bases = json.loads(manifest.read_text(encoding='utf-8'))['bases']
        variant = next(base['variants']['L'] for base in bases if base['base'] == 'A小鳥_02')
        cls.width, cls.height = variant['canvas']
        cls.member = variant['member']
        raw_path = GALLERY / variant['rawsrc']
        if not raw_path.is_file():
            raise unittest.SkipTest(f'缺少外部 Gallery 素材：{raw_path}')
        raw = raw_path.read_text(encoding='utf-8').strip()
        if not raw.startswith(RAW_PREFIX) or not raw.endswith(');'):
            raise AssertionError('Gallery raw 包装格式不匹配')
        records = json.loads(raw[len(RAW_PREFIX):-2])
        cls.layers = {}
        cls.count = max(map(int, variant['layers'])) + 1
        for idx in sorted({idx for frames in FRAMES for idx in frames}):
            meta = variant['layers'][str(idx)]
            w, h, encoded = records[f'{cls.member}#{idx}']
            rgba = zlib.decompress(base64.b64decode(encoded, validate=True))
            x, y = meta['x'], meta['y']
            if (w, h) != (meta['w'], meta['h']) or len(rgba) != w * h * 4:
                raise AssertionError(f'记录 {idx} 的 raw 尺寸不匹配')
            if not (0 <= x <= cls.width - w and 0 <= y <= cls.height - h):
                raise AssertionError(f'记录 {idx} 超出画布，不能直接调用 overInto')
            cls.layers[idx] = (x, y, w, h, rgba)

    def reference(self, frames):
        payload = dict(width=self.width, height=self.height, frames=frames, layers={
            idx: dict(x=x, y=y, w=w, h=h, rgba=base64.b64encode(rgba).decode('ascii'))
            for idx in frames for x, y, w, h, rgba in (self.layers[idx],)
        })
        result = subprocess.run([self.node, '-e', self.script], input=json.dumps(payload).encode(),
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertEqual(len(result.stdout), self.width * self.height * 4)
        return result.stdout

    def test_reference_detects_pillow_difference(self):
        frames = FRAMES[2]
        expected = self.reference(frames)
        self.assertEqual(expected, self.reference(frames[::-1]))
        canvas = Image.new('RGBA', (self.width, self.height))
        for idx in sorted(frames, reverse=True):
            x, y, w, h, rgba = self.layers[idx]
            canvas.alpha_composite(Image.frombytes('RGBA', (w, h), rgba), (x, y))
        self.assertTrue(canvas.tobytes() != expected, '校准用例未检出 Pillow 的舍入差异')

    def test_composite_matches_gallery(self):
        from gal2film.engines.advhd import pna
        from gal2film.engines.advhd.pna_composite import composite_pna

        inspect.signature(composite_pna).bind(None, ())
        inspect.signature(pna.Layer).bind(*([None] * 13))
        inspect.signature(pna.Pna).bind(*([None] * 7))
        layers = []
        for idx in range(self.count):
            x, y, w, h, rgba = self.layers.get(idx, (0, 0, 0, 0, None))
            png = None
            if rgba is not None:
                stream = io.BytesIO()
                Image.frombytes('RGBA', (w, h), rgba).save(stream, format='PNG')
                png = stream.getvalue()
            layers.append(pna.Layer(idx, 0, self.count - 1 - idx, x, y, w, h,
                                    0, 0, 0x3FF00000 if png else 0, len(png or b''), 0, png))
        package = pna.Pna(self.member, self.width, self.height, self.count, layers, 0, False)
        for frames in FRAMES:
            with self.subTest(frames=frames):
                expected = self.reference(frames)
                image = composite_pna(package, iter(frames))
                self.assertEqual((image.mode, image.size), ('RGBA', (self.width, self.height)))
                actual = image.tobytes()
                if actual != expected:
                    pos = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
                    y, x = divmod(pos // 4, self.width)
                    start = pos - pos % 4
                    self.fail(f'首个不同像素 ({x}, {y})：Python={tuple(actual[start:start + 4])}，Gallery={tuple(expected[start:start + 4])}')

    def test_steam_single_layers_match_gallery(self):
        from gal2film.engines import advhd

        if not (advhd.DEFAULT_GAME / 'Rio.arc').is_file():
            self.skipTest('缺少本机 IMHHW Steam 归档')
        archives = advhd.Archives(advhd.DEFAULT_GAME)
        member = 'ST_KOTORI_02L.PNA'
        # 身体记录 53 的素材跨版本不同，只比对已核验一致的单层。
        for idx in (0, 9, 29):
            with self.subTest(member=member, idx=idx):
                image = archives.image(member, (idx,))
                self.assertEqual((image.mode, image.size), ('RGBA', (self.width, self.height)))
                actual = image.tobytes()
                expected = self.reference((idx,))
                self.assertEqual(len(actual), len(expected))
                if actual != expected:
                    pos = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
                    y, x = divmod(pos // 4, self.width)
                    start = pos - pos % 4
                    self.fail(f'首个不同像素 ({x}, {y})：Steam={tuple(actual[start:start + 4])}，Gallery={tuple(expected[start:start + 4])}')
