import struct
import tempfile
import unittest
from pathlib import Path

from gal2film.engines.advhd import Archives, Game, clean, instructions, plan, scenes


TAIL = b'\xff' + bytes(8)


def dialogue(row):
    return struct.pack('<BI', 0x14, row) + b'\0Sample text\0\0'


def cuts(data, lines=None):
    return scenes(instructions(data + TAIL), lines)


class CleanTests(unittest.TestCase):
    def test_controls_ruby_and_percentages(self):
        self.assertEqual(clean(r' %LC%XS35「{示例:读音}\d1.5\d%K%P%N增长 35%」 '), '示例增长 35%')
        self.assertEqual(clean('100% / 50% / % off / %UNKNOWN'), '100% / 50% / % off / %UNKNOWN')

    def test_line_breaks(self):
        self.assertEqual(clean(r'One\ntwo,\nthree.\nNext!\nAgain'), 'One two, three. Next! Again')
        self.assertEqual(clean(r'左，\n右'), '左，右')

    def test_only_removes_paired_outer_quotes(self):
        for text in ('「左', '右」', '外「内」尾'):
            with self.subTest(text=text):
                self.assertEqual(clean(text), text)
        self.assertEqual(clean('「 「内」 」'), '「内」')


class PlanTests(unittest.TestCase):
    def test_reject_unknown_language_before_reading_archives(self):
        for lang in ('ja', 'zh-cn', 'EN', '', None):
            with self.subTest(lang=lang):
                with self.assertRaisesRegex(ValueError, 'zh-CN.*en'):
                    plan(None, 'sample', lang, 0, None)
                with self.assertRaisesRegex(ValueError, 'zh-CN.*en'):
                    Game(None).plan('sample', lang, 0, None)


class SceneTests(unittest.TestCase):
    def test_variable_frame_counts_and_alignment(self):
        for frames in ([], [4], [0, 2, 4, 6], [1, 2, 3, 4, 256]):
            with self.subTest(frames=frames):
                bind = b'\x33BG1\0sample.pna\0\0\0'
                select = b'\x39BG1\0' + struct.pack(f'<BBB{len(frames)}H', 0, 0, len(frames), *frames)
                cut, = cuts(bind + select + dialogue(0))
                self.assertEqual(cut['layers'][0]['frames'], frames)
                self.assertEqual(cut['offset'], len(bind + select))

    def test_layer_and_music_inheritance_then_clear(self):
        data = b'\x33BG1\0back.png\0\0\0\x34ST1\0front.png\0\0\0'
        data += b'\x1eBGM\0theme.ogg\0' + bytes(17)
        data += dialogue(0) + b'\x37bg\0' + dialogue(1)
        data += b'\x37*\0\x1fBGM\0' + struct.pack('<f', 0.5) + dialogue(2) + dialogue(3)
        first, second, third, fourth = cuts(data)
        self.assertEqual([layer['slot'] for layer in first['layers']], ['bg1', 'st1'])
        self.assertEqual([layer['slot'] for layer in second['layers']], ['st1'])
        self.assertEqual(second['music'], 'theme.ogg')
        self.assertEqual(third['layers'], [])
        self.assertEqual((third['music'], third['music_fade'], fourth['music_fade']), ('', 0.5, 0))

    def test_name_and_voices_are_per_line(self):
        data = b'\x15%LCSpeaker\0\0\x2e\x28slot\0voice1.ogg\0' + bytes(22)
        data += b'\x28char1\0voice2.ogg\0' + bytes(22)
        data += b'\x28effect\0sound.ogg\0' + bytes(22)
        first, second = cuts(data + dialogue(0) + dialogue(1))
        self.assertEqual(first['speaker'], 'Speaker')
        self.assertEqual(first['voices'], ['voice1.ogg', 'voice2.ogg'])
        self.assertEqual(first['sounds'], [{'slot': 'effect', 'file': 'sound.ogg'}])
        self.assertEqual((second['speaker'], second['voices'], second['sounds']), ('', [], []))

    def test_rejects_branch_and_dialogue_after_transfer(self):
        for opcode in (1, 2, 6, 15):
            with self.subTest(opcode=opcode), self.assertRaisesRegex(ValueError, '遇到分支'):
                cuts(bytes([opcode]))
        with self.assertRaisesRegex(ValueError, '脚本转移后仍有对白'):
            cuts(b'\x07next\0' + dialogue(0))

    def test_translation_row_alignment(self):
        cut, = cuts(dialogue(0), ['%LC%XS35「合成」'])
        self.assertEqual(cut['text'], '合成')
        for data, lines in ((dialogue(1), ['合成']), (dialogue(0), [])):
            with self.subTest(data=data, lines=lines), self.assertRaisesRegex(ValueError, '对白槽与行号 0 不对应'):
                cuts(data, lines)
        with self.assertRaisesRegex(ValueError, '官中与 WS2 行数不匹配'):
            cuts(dialogue(0), ['合成', '额外'])

    def test_position_lifetime(self):
        bind = b'\x34ST1\0front.png\0\0\0'
        def transform(x, y, mode=0):
            return b'\x46st1\0' + struct.pack('<HB4f', mode, 0, x, y, 0, 0)

        data = bind + transform(0, 0) + dialogue(0)
        data += transform(-3.25, 0.5) + transform(2, 3, 2) + dialogue(1)
        data += transform(float('nan'), 1) + transform(4, 5, 9) + dialogue(2)
        data += bind + transform(1, float('inf')) + dialogue(3) + dialogue(4)
        data += b'\x37st1\0' + transform(4, 5) + bind + dialogue(5)
        shots = cuts(data)
        self.assertEqual(shots[1]['layers'][0]['scale'], [2, 3])
        for i, shot in enumerate(shots):
            layer, = shot['layers']
            self.assertEqual((layer['x'], layer['y']), (-3.25, 0.5) if i in (1, 2) else (0, 0))
            self.assertEqual(layer['position_source'], 'script' if i < 3 else 'fallback')
            self.assertEqual(any('回退' in n for n in shot['notes']), i >= 3)

    def test_fallback_by_filename_only_warns_for_sprite(self):
        shot, = cuts(b'\x33bg1\0back.png\0\0\0\x33a\0ST_A.pna\0\0\0' + dialogue(0))
        note, = shot['notes']
        self.assertIn('立绘 a', note)

    def test_layer_order_and_movie_layer(self):
        from gal2film.engines.advhd.config import ws2
        from gal2film.engines.advhd.ws2 import layer_order

        raw_order = ws2.encode(b'\x3f\x04ev\0bg01\0st02\0st10\0\x05' + TAIL)
        self.assertEqual(layer_order(raw_order), ('ev', 'bg01', 'st02', 'st10'))

        data = b'\x33ev\0cg.png\0\0\0\x33st10\0top.png\0\0\0\x33st02\0mid.png\0\0\0'
        data += b'\x35bg01\0EFMOVIE_08_04.DAT\0\x01\x01\x01'
        data += b'\x46bg01\0' + struct.pack('<HB4f', 0, 0, 0, 0, 0, 0)
        data += b'\x3abg01\0\x01\x00' + dialogue(0)
        shot, = cuts(data)
        self.assertEqual([l['slot'] for l in shot['layers']], ['ev', 'bg01', 'st02', 'st10'])
        self.assertEqual(shot['layers'][1]['file'], 'EFMOVIE_08_04.DAT')
        self.assertFalse(any('0x35' in n or '0x3a' in n or '未绑定' in n for n in shot['notes']))

    def test_animated_layer_advances_across_frames(self):
        from PIL import Image
        from gal2film.render.video import frames

        class FakeAnimatedAssets:
            def is_animated(self, name):
                return name.endswith('.dat')

            def video_frame(self, name, index):
                return Image.new('RGBA', (1280, 720), (index * 20, 0, 0, 255))

            def image(self, name, sel):
                return Image.new('RGBA', (1280, 720), (0, 0, 0, 0))

        layer = dict(slot='bg01', file='clip.dat', frames=[], x=0, y=0, scale=[1, 1], opacity=1)
        shots = [
            dict(start=0, at=0, end=2, cut=dict(row=0, layers=[layer])),
            dict(start=2, at=2, end=4, cut=dict(row=1, layers=[layer])),
        ]
        rendered = [Image.frombytes('RGB', (1280, 720), raw).getpixel((0, 0))[0]
                    for raw in frames(shots, FakeAnimatedAssets())]
        self.assertEqual(rendered, [0, 20, 40, 60])

    def test_script_tweens_rotation_filters_and_quake(self):
        from PIL import Image
        from gal2film.render.video import compose, frames

        # 0x33 with arg3=4 (sepia) & arg3=6 (add), 0x46 mode=1 (rotation), 0x09/0x45/0x47/0x48 async & sync tweens, 0x67/0x68 quake
        data = b'\x33bg01\0back.png\0\x01\x04'
        data += b'\x46bg01\0' + struct.pack('<HB4f', 0, 0, 0.0, 0.0, 0.0, 0.0)
        data += b'\x46bg01\0' + struct.pack('<HB4f', 1, 0, 0.0, 0.0, 15.0, 0.0)
        # Async pos move: bg01 from (0, 0) to (100, 0) in 1.0s
        data += b'\x09' + struct.pack('<BHf', 0, 5, 100.0)
        data += b'\x09' + struct.pack('<BHf', 0, 6, 0.0)
        data += b'\x45bg01\0' + struct.pack('<H4f', 0, 1.0, 2.0, 3.0, 4.0)
        data += b'\x09' + struct.pack('<BHf', 130, 5, 1.0)
        data += b'\x09' + struct.pack('<BHf', 130, 6, 2.0)
        data += b'\x47bg01\0ef1\0' + struct.pack('<HBB5fHf', 1, 0, 192, 5.0, 6.0, 0.0, 0.0, 1.0, 0, 0.0)
        data += b'\x48bg01\0ef1\0' + struct.pack('<HBB', 0, 0, 0) + b'\0'
        # Sync opacity fade on st01: 0 -> 1 in 0.5s, blend=add
        data += b'\x33st01\0glow.png\0\x01\x06'
        data += b'\x46st01\0' + struct.pack('<HB4f', 6, 0, 1.0, 1.0, 1.0, 0.0)
        data += b'\x09' + struct.pack('<BHf', 0, 5, 1.0)
        data += b'\x45st01\0' + struct.pack('<H4f', 6, 1.0, 2.0, 3.0, 4.0)
        data += b'\x09' + struct.pack('<BHf', 130, 5, 4.0)
        data += b'\x47st01\0ef2\0' + struct.pack('<HBB5fHf', 0, 0, 16, 1.0, 1.0, 1.0, 5.0, 0.5, 0, 0.0)
        data += b'\x48st01\0ef2\0' + struct.pack('<HBB', 0, 2, 0) + b'\0'
        data += b'\x67' + struct.pack('<BBH5fB', 4, 2, 65535, 0.25, 40.0, 40.0, 0.0, 0.0, 0)
        data += dialogue(0)
        data += b'\x68\x00' + dialogue(1)
        first, second = cuts(data)
        bg0, st0 = first['layers']
        self.assertEqual(bg0['filter'], 'sepia')
        self.assertEqual(bg0['rotation'], 15.0)
        self.assertEqual(bg0['animations'][0]['to'], [100.0, 0.0])
        self.assertEqual(st0['blend'], 'add')
        self.assertEqual(st0['opacity'], 1.0)
        self.assertEqual(st0['animations'][0]['from'], 0.0)
        self.assertEqual(st0['animations'][0]['to'], 1.0)
        self.assertIn('quake', first)
        self.assertNotIn('quake', second)
        # Second cut keeps async anim on bg01, drops sync anim on st01 while keeping opacity=1.0
        self.assertEqual(second['layers'][0]['animations'][0]['id'], bg0['animations'][0]['id'])
        self.assertNotIn('animations', second['layers'][1])
        self.assertEqual(second['layers'][1]['opacity'], 1.0)

        # Verify rendering produces valid sepia + additive blend + tween progression
        class FakeAssets:
            def image(self, name, sel):
                color = (100, 120, 140, 255) if name == 'back.png' else (80, 80, 80, 255)
                return Image.new('RGBA', (1280, 720), color)

        out = compose(second['layers'], FakeAssets().image)
        self.assertEqual(out.size, (1280, 720))
        px = out.getpixel((640, 360))
        self.assertGreater(px[0], px[2])  # sepia + add keeps warm red > blue

        # Verify sync opacity anim advances from dark to bright across frames
        shots = [dict(start=0, at=0, end=13, cut=first)]
        pix_seq = [Image.frombytes('RGB', (1280, 720), raw).getpixel((640, 360))[0]
                   for raw in frames(shots, FakeAssets())]
        self.assertLess(pix_seq[0], pix_seq[-1])

        # Verify center-anchored scaling centers a 0.5x layer instead of pinning top-left
        centered = dict(file='back.png', frames=[], x=0, y=0, scale=[0.5, 0.5], opacity=1, anchor='center')
        img = compose([centered], FakeAssets().image)
        self.assertEqual(img.getpixel((0, 0)), (0, 0, 0))
        self.assertEqual(img.getpixel((640, 360)), (100, 120, 140))


class TranslationTests(unittest.TestCase):
    def test_existing_lng_errors_never_fall_back(self):
        from types import SimpleNamespace
        from gal2film.engines.advhd.config import lng, ws2

        good = lng.encode_lng(['中文'], 0x88)
        files = {'sample.ws2': ws2.encode(dialogue(0) + TAIL), 'sample.lng': good}
        game = Game(SimpleNamespace(index=files, read=lambda name: files[name.lower()]))
        project = game.plan('SAMPLE', 'zh-CN', 0, None)
        self.assertEqual(project['cuts'][0]['text'], '中文')
        for payload in (good[:-1], struct.pack('<IH', 1, 1) + b'x', lng.encode_lng(['甲', '乙'], 0x88)):
            files['sample.lng'] = payload
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                game.plan('SAMPLE', 'zh-CN', 0, None)
            self.assertEqual(game.plan('SAMPLE', 'en', 0, None)['cuts'][0]['text'], 'Sample text')
        files.update({'sample.lng': good, 'sample.ws2': ws2.encode(dialogue(1) + TAIL)})
        with self.assertRaisesRegex(ValueError, '对白槽'):
            game.plan('SAMPLE', 'zh-CN', 0, None)

    def test_lng_xor_key_is_inferred_per_game(self):
        from types import SimpleNamespace
        from gal2film.engines.advhd.config import lng, ws2

        good = lng.encode_lng(['中文'], 0xCE)
        files = {'sample.ws2': ws2.encode(dialogue(0) + TAIL), 'sample.lng': good}
        project = Game(SimpleNamespace(index=files, read=lambda name: files[name.lower()])).plan('SAMPLE', 'zh-CN', 0, None)
        self.assertEqual(project['cuts'][0]['text'], '中文')


class ReadSkipGateTests(unittest.TestCase):
    @staticmethod
    def _gate_stream(var_id=777):
        skip = b'\x1cGetMsgSkip\0\0' + struct.pack('<HB', var_id, 1)

        def stop(fade):
            return b'\x1f' + b'bgm\0' + struct.pack('<f', fade)
        cond_at = len(skip)
        jump_at = cond_at + 16 + 9
        alt_at = jump_at + 5
        tail_at = alt_at + 9
        cond = b'\x01' + struct.pack('<BHfII', 2, var_id, 1.0, alt_at, tail_at)
        jump = b'\x02' + struct.pack('<I', tail_at)
        return skip + cond + stop(0.0) + jump + stop(0.5) + dialogue(0) + TAIL

    def test_read_skip_gate_uses_non_skip_path(self):
        from gal2film.engines.advhd.config import ws2
        from gal2film.engines.advhd.ws2 import decode_script

        cut, = scenes(decode_script(ws2.encode(self._gate_stream())))
        self.assertEqual(cut['music_fade'], 0.5)

    def test_condition_without_getmsgskip_still_branches(self):
        from gal2film.engines.advhd.config import ws2
        from gal2film.engines.advhd.ws2 import decode_script

        skip = b'\x1cGetMsgSkip\0\0' + struct.pack('<HB', 777, 1)
        with self.assertRaisesRegex(ValueError, '遇到分支'):
            list(decode_script(ws2.encode(self._gate_stream()[len(skip):])))

    def test_gate_requires_matching_getmsgskip_variable(self):
        from gal2film.engines.advhd.config import ws2
        from gal2film.engines.advhd.ws2 import decode_script

        stream = bytearray(self._gate_stream())
        stream[len(b'\x1cGetMsgSkip\0\0') + 5:len(b'\x1cGetMsgSkip\0\0') + 7] = struct.pack('<H', 778)
        with self.assertRaisesRegex(ValueError, '遇到分支'):
            list(decode_script(ws2.encode(bytes(stream))))

    def test_opcode_before_file_end_does_not_swallow_tail(self):
        for opcode in (0x05, 0x13):
            with self.subTest(opcode=opcode):
                items = list(instructions(bytes([opcode]) + b'\xff' + bytes(8)))
                self.assertEqual([(op, args) for _, op, args in items], [(opcode, [])])


class ArchivesTests(unittest.TestCase):
    @staticmethod
    def _write_arc(path, entries):
        table = bytearray()
        payload = bytearray()
        for name, data in entries:
            table += struct.pack('<II', len(data), len(payload))
            table += name.encode('utf-16le') + b'\0\0'
            payload += data
        path.write_bytes(struct.pack('<II', len(entries), len(table)) + table + payload)

    def test_duplicate_member_allowed_only_when_identical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_arc(root / 'Rio.arc', [])
            self._write_arc(root / 'CHIP6.arc', [('dup.png', b'same-bytes')])
            self._write_arc(root / 'PCHIP.arc', [('dup.png', b'same-bytes')])
            self.assertEqual(Archives(root).read('dup.png'), b'same-bytes')

            self._write_arc(root / 'PCHIP.arc', [('dup.png', b'diff-bytes')])
            with self.assertRaisesRegex(ValueError, '同名资源 dup.png'):
                Archives(root)

            self._write_arc(root / 'PCHIP.arc', [('dup.png', b'short')])
            with self.assertRaisesRegex(ValueError, '同名资源 dup.png'):
                Archives(root)

    def test_patch_slot_archives_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_arc(root / 'Rio.arc', [('art.png', b'base')])
            self._write_arc(root / 'Chip2.arc', [('art.png', b'base')])
            self._write_arc(root / 'patch.arc', [('art.png', b'plugin'), ('extra.png', b'plugin')])
            self._write_arc(root / 'patch2.arc', [('art.png', b'plugin2')])
            archives = Archives(root)
            self.assertEqual(archives.read('art.png'), b'base')
            self.assertNotIn('extra.png', archives.index)
