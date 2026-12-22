import struct
import unittest

from gal2film.engines.advhd import Game, clean, instructions, plan, scenes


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
