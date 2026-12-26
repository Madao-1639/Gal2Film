import io
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import zlib

from PIL import Image, ImageChops

from gal2film import cli, render
from gal2film.engines import krkr
from gal2film.engines.krkr.audit import audit
from gal2film.engines.krkr.archives import KrkrArchives
from gal2film.engines.krkr.config import DEFAULT_GAME, psb, resolve_hxv4_profile, tlg, xp3
from gal2film.engines.krkr.psb_signed import SignedPsbFile, read_root_name
from gal2film.engines.krkr.scene import BranchRequired, clean, linear_scenes, plan


# ---------------------------------------------------------------------- 最小 PSB v3 编码器
def _array(values):
    if not values:
        return bytes([psb.ARRAY_N1, 0, psb.NUMBER_N8])
    width = max(1, max((value.bit_length() + 7) // 8 for value in values))
    count_width = max(1, (len(values).bit_length() + 7) // 8)
    return (bytes([psb.ARRAY_N1 + count_width - 1]) + len(values).to_bytes(count_width, 'little') +
            bytes([psb.NUMBER_N8 + width]) + b''.join(v.to_bytes(width, 'little') for v in values))


def _psb(root):
    strings = []
    string_ids = {}

    def sid(value):
        if value not in string_ids:
            string_ids[value] = len(strings)
            strings.append(value)
        return string_ids[value]

    names = []

    def nid(value):
        if value not in names:
            names.append(value)
        return names.index(value)

    def obj(value):
        if value is None:
            return bytes([psb.NULL])
        if isinstance(value, bool):
            return bytes([psb.TRUE if value else psb.FALSE])
        if isinstance(value, int):
            if value == 0:
                return bytes([psb.NUMBER_N0])
            for width in range(1, 9):
                limit = 1 << (width * 8 - 1)
                if -limit <= value < limit:
                    return bytes([psb.NUMBER_N0 + width]) + value.to_bytes(width, 'little', signed=True)
            raise ValueError(value)
        if isinstance(value, float):
            return bytes([psb.DOUBLE]) + struct.pack('<d', value)
        if isinstance(value, str):
            index = sid(value)
            width = max(1, (index.bit_length() + 7) // 8)
            return bytes([psb.STRING_N1 + width - 1]) + index.to_bytes(width, 'little')
        if isinstance(value, list):
            encoded = [obj(item) for item in value]
            offsets, base = [], 0
            for item in encoded:
                offsets.append(base)
                base += len(item)
            return bytes([psb.LIST]) + _array(offsets) + b''.join(encoded)
        if isinstance(value, dict):
            encoded = [(nid(key), obj(item)) for key, item in value.items()]
            offsets, base = [], 0
            for _key, item in encoded:
                offsets.append(base)
                base += len(item)
            return (bytes([psb.OBJECTS]) + _array([key for key, _ in encoded]) + _array(offsets) +
                    b''.join(item for _key, item in encoded))
        raise TypeError(type(value))

    entry = obj(root)
    charset, trie, indexes = [0], [0], []
    used = {0}
    for name in names:
        raw_bytes = name.encode('utf-8')
        if not raw_bytes:
            root_idx = len(trie)
            charset.append(0)
            trie.append(0)
            used.add(root_idx)
            indexes.append(root_idx)
            continue
        # 首字节节点需满足 (node - charset[0]) & 0xff == raw_bytes[0] 且 trie[node] == 0。
        first = raw_bytes[0]
        node = first if first != 0 else 256
        while node in used:
            node += 256
        if node >= len(trie):
            pad = node + 1 - len(trie)
            charset.extend([0] * pad)
            trie.extend([0] * pad)
        used.add(node)
        prev = node
        for byte in raw_bytes[1:]:
            cur = len(trie)
            while cur in used:
                cur += 1
            if cur >= len(trie):
                pad = cur + 1 - len(trie)
                charset.extend([0] * pad)
                trie.extend([0] * pad)
            trie[cur] = prev
            charset[prev] = (cur - byte) & 0xff
            used.add(cur)
            prev = cur
        root_idx = len(trie)
        charset.append(0)
        trie.append(prev)
        used.add(root_idx)
        indexes.append(root_idx)
    names_blob = _array(charset) + _array(trie) + _array(indexes)
    string_data = b''.join(value.encode('utf-8') + b'\0' for value in strings)
    offsets, pos = [], 0
    for value in strings:
        offsets.append(pos)
        pos += len(value.encode('utf-8')) + 1
    strings_blob = _array(offsets)
    chunks = _array([]) + _array([])
    offset_names = 44
    offset_entries = offset_names + len(names_blob)
    offset_strings = offset_entries + len(entry)
    offset_strings_data = offset_strings + len(strings_blob)
    offset_chunks = offset_strings_data + len(string_data)
    offset_chunk_lengths = offset_chunks + len(_array([]))
    offset_chunk_data = offset_chunk_lengths + len(_array([]))
    header = bytearray(psb.PSB_SIG + struct.pack('<HH9I', 3, 0, 44, offset_names, offset_strings,
                       offset_strings_data, offset_chunks, offset_chunk_lengths, offset_chunk_data,
                       offset_entries, 0))
    body = bytes(header) + names_blob + entry + strings_blob + string_data + chunks
    return psb.MDF_SIG + struct.pack('<I', len(body)) + zlib.compress(body)


def _xp3(path, entries):
    payload = bytearray(xp3.XP3_SIG + bytes(8))
    records = bytearray()
    for name, data in entries.items():
        raw_name = name.encode('utf-16le')
        info = struct.pack('<IqqH', 0, len(data), len(data), len(name)) + raw_name + b'\0\0'
        segm = struct.pack('<IQQQ', 0, len(payload), len(data), len(data))
        adlr = struct.pack('<I', xp3.update_adler32(memoryview(data), 1))
        chunks = [(b'info', info), (b'segm', segm), (b'adlr', adlr)]
        body = b''.join(sig + struct.pack('<Q', len(blob)) + blob for sig, blob in chunks)
        records += b'File' + struct.pack('<Q', len(body)) + body
        payload += data
    struct.pack_into('<Q', payload, len(xp3.XP3_SIG), len(payload))
    payload += b'\0' + struct.pack('<Q', len(records)) + records
    path.write_bytes(payload)


def _object(name, cls, image=None, action=None, visible=True, **extra):
    info = dict(name=name, **({'class': cls} if cls else {}), showmode=3 if visible else 0)
    if action is not None:
        info['action'] = action
    if image is not None:
        info['redraw'] = dict(disp=2, imageFile=dict(file=image))
    info.update(extra)
    return info


def _triple(name, cls, image=None, action=None, visible=True, **extra):
    return [name, cls, _object(name, cls, image, action, visible, **extra)]


def _dialogue(speaker, text, voice, data, pages=None):
    return [speaker, pages or [[speaker, text, 6]], [dict(name=speaker, voice=voice)] if voice else [],
            64, dict(data=data)]


def _main_root(name='main.txt'):
    bg_action = [None, ['zpos', 233.33333333333337]]
    char_action = [['xpos', [{'handler': 'MoveAction', 'time': 500, 'value': -375, 'accel': -1}]],
                   ['ypos', -500], ['order', 7], ['visvalue', 50]]
    final = [
        _triple('bgm', 'bgm', replay=dict(filename='theme.ogg', state=1)),
        _triple('bg', 'stage', 'back.png', bg_action),
        _triple('ch', 'layer2', 'sprite.png', char_action),
        _triple('event', 'event', 'front.tlg', [['zpos', -50]]),
        _triple('face', 'msgwin', action=[['originx', -500]], visible=False),
    ]
    white = [_triple('bg', 'stage', 'white', bg_action)]
    texts = [
        _dialogue('说话人', r'[しろみつがわ,3]白巳津川%205;#00ff00ff;#;\k\n「正文」\p', 'v1', final),
        _dialogue('说话人', '第二句', 'v2', final),
        _dialogue('说话人', '第三句', 'v3', final, pages=[['逐页名', '甲', 6], ['', '乙', 6]]),
    ]
    lines = [
        ['envupdate', 'update', [_object('bg', 'stage', 'white', bg_action)], 'wait', {},
         'trans', dict(method='crossfade', time=100)],
        ['envupdate', 'update', [
            _object('bg', 'stage', 'back.png', bg_action),
            _object('ch', 'layer2', 'sprite.png', char_action),
            _object('event', 'event', 'front.tlg', [['zpos', -50]]),
            _object('bgm', 'bgm', replay=dict(filename='theme.ogg', state=1)),
            _object('se', 'se', replay=dict(filename='effect', state=1)),
            _object('lse', 'loopse', replay=dict(filename='ambient.ogg', state=1)),
        ], 'wait', {}, 'trans', dict(method='crossfade', time=250)],
        ['wait', 'time', '5000'], 1,
        ['envupdate', 'update', [_object('lse', 'loopse', replay=dict(filename=None, state=0),
                                        trans=dict(time=200))]], 2, 3,
    ]
    return dict(name=name, scenes=[dict(label='*start', texts=texts, lines=lines, nexts=None)])


class SyntheticArchives(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.root = Path(self.tmp)
        self.png = Image.new('RGBA', (4, 2), (20, 40, 60, 255))
        self.rgba = bytes([1, 2, 3, 4, 5, 6, 7, 8])
        output = io.BytesIO()
        self.png.save(output, 'PNG')
        self.entries = {
            'Config.tjs': b';scWidth=1920;scHeight=1080;',
            'back.png': output.getvalue(), 'sprite.png': output.getvalue(),
            'front.tlg': tlg.encode(2, 1, self.rgba),
            'theme.ogg': b'OggS', 'effect.ogg': b'OggS', 'ambient.ogg': b'OggS',
            'v1.ogg': b'OggS', 'v2.ogg': b'OggS', 'v3.ogg': b'OggS',
            'main.txt.scn': _psb(_main_root()),
        }
        _xp3(self.root / 'data.xp3', self.entries)
        self.assets = KrkrArchives(self.root)

    def tearDown(self):
        self.assets.close()


class FormatTests(SyntheticArchives):
    def test_signed_numbers_root_name_and_plain_archive(self):
        raw = self.entries['main.txt.scn']
        parsed = SignedPsbFile(raw)
        self.assertEqual(read_root_name(raw), 'main.txt')
        char = parsed.root['scenes'][0]['texts'][0][4]['data'][2][2]['action']
        self.assertEqual(char[0][1][0]['value'], -375)
        self.assertEqual(char[1][1], -500)
        self.assertEqual(self.assets.read('BACK.PNG'), self.entries['back.png'])
        self.assertEqual(self.assets.screen_size(), (1920, 1080))
        self.assertEqual(self.assets.image('back.png').tobytes(), self.png.tobytes())
        self.assertEqual(self.assets.image('front.tlg').tobytes(), self.rgba)

    def test_clean_controls_newlines_and_ruby(self):
        self.assertEqual(clean(r' [しろみつがわ,3]白巳津川%205;%abc;#00ff00ff;#;\k\n 「左」\p '),
                         '白巳津川\n「左」')
        self.assertEqual(clean('100% / % off'), '100% / % off')


class SceneTests(SyntheticArchives):
    def test_layers_animation_audio_stages_and_slice(self):
        project = plan(self.assets, 'main', 'zh-CN', 0, None)
        self.assertEqual((project['profile'], project['script'], project['rows'], project['cps']),
                         ('krkr.mashiro-fhd-steam', 'main.txt', 3, 6))
        first = project['cuts'][0]
        self.assertEqual(first['text'], '白巳津川\n「正文」')
        self.assertEqual(first['voices'], ['v1.ogg'])
        self.assertEqual(first['music'], 'theme.ogg')
        self.assertEqual(first['dissolve'], 0.25)
        self.assertEqual(first['hold'], 5.0)
        self.assertEqual(first['intro'][0]['layers'][0]['file'], '__solid_white__')
        self.assertEqual(first['intro'][0]['dissolve'], 0.1)
        self.assertEqual(first['sounds'], [dict(slot='se', file='effect.ogg'),
                                           dict(slot='lse', file='ambient.ogg')])
        self.assertEqual([layer['slot'] for layer in first['layers']], ['bg', 'ch', 'event'])
        char = first['layers'][1]
        self.assertEqual((char['x'], char['y']), (388.667, 26.0))
        self.assertEqual(char['scale'], [0.666667, 0.666667])
        self.assertEqual(char['opacity'], 0.5)
        self.assertEqual(char['animations'][0]['prop'], 'pos')
        self.assertEqual(char['animations'][0]['to'], [388.667, 26.0])
        self.assertEqual(char['animations'][0]['duration'], 0.5)
        self.assertEqual(char['animations'][0]['ease'], 'out')
        self.assertEqual(project['cuts'][1]['sounds'], [dict(slot='lse', stop=0.2)])
        self.assertEqual(project['cuts'][2]['speaker'], '逐页名')
        self.assertEqual(project['cuts'][2]['text'], '甲\n乙')

        sliced = plan(self.assets, 'main', 'zh-CN', 2, 2)
        cut = sliced['cuts'][0]
        self.assertEqual(cut['layers'], project['cuts'][2]['layers'])
        self.assertEqual(cut['music'], 'theme.ogg')
        self.assertEqual(cut['voices'], ['v3.ogg'])

    def test_missing_image_black_row_and_invalid_range(self):
        root = _main_root('missing.txt')
        row = root['scenes'][0]['texts'][0]
        row[4]['data'] = []
        root['scenes'][0]['lines'] = [1]
        raw = _psb(root)
        _xp3(self.root / 'patch.xp3', {'missing.txt.scn': raw})
        assets = KrkrArchives(self.root)
        self.addCleanup(assets.close)
        cut = plan(assets, 'missing', 'zh-CN', 0, 0)['cuts'][0]
        self.assertTrue(cut['black'])
        self.assertTrue(any('未设置画面' in note for note in cut['notes']))
        for start, end in [(-1, 0), (1, 0), (0, 1)]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                plan(assets, 'missing', 'zh-CN', start, end)
        with self.assertRaises(ValueError):
            plan(assets, 'missing', 'ja', 0, None)

    def test_linear_paths_and_branch_rejections(self):
        base = dict(label='*other', texts=[], lines=[], nexts=None)
        root = dict(name='route.txt', scenes=[
            dict(label='*start', texts=[], lines=[], nexts=[dict(storage='route.txt', target='*next')]),
            dict(label='*next', texts=[], lines=[], nexts=[dict(storage='other.txt', target='*start')]), base])
        self.assertEqual([scene['label'] for scene in linear_scenes(root)], ['*start', '*next'])
        for kind in ('selects', 'multi', 'eval'):
            root = _main_root('branch.txt')
            scene = root['scenes'][0]
            if kind == 'selects':
                scene['selects'] = [dict(text='选择')]
            elif kind == 'multi':
                scene['nexts'] = [dict(target='*a'), dict(target='*b')]
            else:
                scene['nexts'] = [dict(target='*a', eval='sf.flag')]
            with self.subTest(kind=kind), self.assertRaises(BranchRequired):
                linear_scenes(root)


class AuditTests(SyntheticArchives):
    def test_ok_branch_and_missing_resources(self):
        branch = _main_root('branch.txt')
        branch['scenes'][0]['selects'] = [dict(text='选择')]
        missing = _main_root('absent.txt')
        for text in missing['scenes'][0]['texts']:
            for item in text[4]['data']:
                if item[0] == 'bg':
                    item[2]['redraw']['imageFile']['file'] = 'not-found.png'
        _xp3(self.root / 'patch.xp3', {'branch.txt.scn': _psb(branch), 'absent.txt.scn': _psb(missing)})
        assets = KrkrArchives(self.root)
        self.addCleanup(assets.close)
        result = audit(assets)
        self.assertEqual(result['scripts']['main.txt']['status'], 'ok')
        self.assertEqual(result['scripts']['branch.txt']['status'], 'branch')
        self.assertIn('not-found.png', result['scripts']['absent.txt']['missing_resources'])
        self.assertEqual(result['summary']['ok'], 2)
        self.assertEqual(result['summary']['branch'], 1)
        self.assertEqual(result['summary']['missing_resources'], 1)


class CliTests(unittest.TestCase):
    def test_krkr_routing_and_profile_conflict(self):
        adapter = Mock(PROFILE=krkr.PROFILE)
        session = adapter.open_game.return_value
        project = dict(profile=krkr.PROFILE, rows=0, cuts=[])
        session.plan.return_value = project
        with TemporaryDirectory() as tmp, patch('gal2film.engines.import_module', return_value=adapter):
            output = Path(tmp) / 'project.json'
            with patch('sys.argv', ['gal2film', '--engine', 'krkr', 'plan', 'main', '-o', str(output)]), \
                    patch('builtins.print'):
                cli.main()
            with patch('sys.argv', ['gal2film', 'render', str(output), '-o', str(Path(tmp) / 'a.mp4')]), \
                    patch.object(cli, 'render', return_value={}), patch('builtins.print'):
                cli.main()
                self.assertIs(cli.render.call_args.args[1], session.assets)
            with patch('sys.argv', ['gal2film', '--engine', 'advhd', 'render', str(output), '-o', 'x.mp4']), \
                    patch('sys.stderr'), self.assertRaises(SystemExit) as error:
                cli.main()
            self.assertEqual(error.exception.code, 2)


@unittest.skipUnless(DEFAULT_GAME.is_dir() and resolve_hxv4_profile(DEFAULT_GAME) is not None,
                     '缺少本机 MashiroiroSymphonyFHD 或 Hxv4 profile')
class RealGameTests(unittest.TestCase):
    def test_airi_route_cg_and_linear_path(self):
        game = krkr.open_game(None)
        self.addCleanup(game.assets.close)
        project = game.plan('scenario_airi_route01_17.txt', 'zh-CN', 223, 385)
        self.assertEqual((project['text_source'], project['lang'], project['cps']), ('cn/scn', 'zh-CN', 6))
        cuts = {cut['row']: cut for cut in project['cuts']}
        first = cuts[223]
        self.assertEqual(first['music'], 'bgm_20.ogg')
        self.assertEqual(first['voices'], ['ar1646.ogg'])
        self.assertEqual([layer['file'] for layer in first['layers']], ['bg27b.png', 'st_ar_se3up_9.png'])
        frame = render.compose(first['layers'], game.assets.image)
        self.assertEqual((frame.mode, frame.size, frame.getbbox()), ('RGB', (1280, 720), (0, 0, 1280, 720)))
        reveal = cuts[284]
        self.assertEqual(reveal['hold'], 5.0)
        self.assertEqual([layer['file'] for layer in reveal['intro'][0]['layers']], ['white.png'])
        images = []
        for row, filename in [(284, 'event_ar09a.png'), (304, 'event_ar09b.png'),
                              (319, 'event_ar09c.png'), (335, 'event_ar09d.png')]:
            with self.subTest(row=row):
                self.assertEqual(cuts[row]['layers'][0]['file'], filename)
                images.append(render.compose(cuts[row]['layers'], game.assets.image))
        for left, right in zip(images, images[1:]):
            self.assertIsNotNone(ImageChops.difference(left, right).getbbox())
        linear = game.plan('scenario_01.txt', 'zh-CN', 0, None)
        self.assertGreater(linear['rows'], 0)
        with self.assertRaises(BranchRequired):
            game.plan('scenario_06.txt', 'zh-CN', 0, None)


if __name__ == '__main__':
    unittest.main()
