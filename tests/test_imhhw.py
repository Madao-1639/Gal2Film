import unittest

from PIL import ImageChops

from gal2film import render
from gal2film.director import direct
from gal2film.engines import advhd
from gal2film.film import build_timeline


class ImhhwIntegrationTests(unittest.TestCase):
    @unittest.skipUnless((advhd.DEFAULT_GAME / 'Rio.arc').is_file(), '缺少本机 IMHHW Steam 归档')
    def test_se_play_replace_and_same_frame_stop(self):
        game = advhd.open_game(None)
        source = game.plan('CO1_001', 'zh-CN', 48, 49)
        timeline = build_timeline(source, {}.__getitem__)
        se = [t for t in timeline['tracks'] if t['kind'] == 'se']
        self.assertEqual([t['file'] for t in se], ['TRSE_052.OGG', 'T_OTSE_002.OGG'])
        self.assertEqual(se[0]['stop'], se[1]['start'])
        self.assertEqual(timeline, build_timeline(direct(source, {'version': 1}), {}.__getitem__))

        source = game.plan('CO1_001', 'zh-CN', 130, 130)
        events = source['cuts'][0]['sounds']
        self.assertEqual(events, [dict(slot='se01', file='SE43A.OGG'), dict(slot='se01', stop=0)])
        timeline = build_timeline(source, {}.__getitem__)
        self.assertEqual(timeline['diagnostics'], [dict(code='se_zero_length', row=130, event=0,
                                                       frame=0, **events[0])])
        recipe = dict(version=1, edits=[dict(row=130, sounds=[events[0], dict(events[1], offset=.5)])])
        edited = build_timeline(direct(source, recipe), {}.__getitem__)
        self.assertEqual(edited['diagnostics'], [])
        effect, = [t for t in edited['tracks'] if t['kind'] == 'se']
        self.assertEqual((effect['file'], effect['start'], effect['stop']), ('SE43A.OGG', 0, 12))

    @unittest.skipUnless((advhd.DEFAULT_GAME / 'Rio.arc').is_file(), '缺少本机 IMHHW Steam 归档')
    def test_co1_001_static_frames(self):
        archives = advhd.Archives(advhd.DEFAULT_GAME)
        project = advhd.plan(archives, 'CO1_001', 'en', 80, 132)
        self.assertEqual(project['rows'], 519)
        cuts = {cut['row']: cut for cut in project['cuts']}
        expected_voices = {80: 'KOT_0001.OGG', 122: 'KOT_0008.OGG',
                           128: 'KOT_0010.OGG', 131: 'KOT_0011.OGG'}
        frames = {}
        for row, voice in expected_voices.items():
            with self.subTest(row=row):
                cut = cuts[row]
                self.assertEqual((cut['music'], cut['voices']), ('BGM01.OGG', [voice]))
                self.assertIn(voice.lower(), archives.index)
                frame = render.compose(cut['layers'], archives.image)
                self.assertEqual((frame.mode, frame.size, frame.getbbox()),
                                 ('RGB', (1280, 720), (0, 0, 1280, 720)))
                frames[row] = frame
        self.assertIn('bgm01.ogg', archives.index)
        if len(frames) != len(expected_voices):
            return  # 上面的子测试已报告失败。

        cg = cuts[80]['layers']
        self.assertEqual([(layer['file'], layer['frames']) for layer in cg], [('KOT_00_002S.PNG', [])])

        for row, inherited in ((122, 127), (128, 130), (131, 132)):
            with self.subTest(inherited=inherited):
                self.assertEqual((cuts[inherited]['layers'], cuts[inherited]['music'], cuts[inherited]['voices']),
                                 (cuts[row]['layers'], cuts[row]['music'], []))

        background, sprite = cuts[122]['layers']
        self.assertEqual((background['file'], background['x'], background['y']), ('BG16_01S.PNG', 0, -550))
        self.assertEqual(sprite['file'], 'ST_KOTORI_02L.PNA')
        self.assertEqual((sprite['x'], sprite['y'], sprite['scale']), (550, -100, [1, 1]))
        package = advhd.pna.parse(archives.read(sprite['file']))
        for row, selection, changed in ((122, [53, 9], ()), (128, [53, 29], (9, 29)), (131, [53, 9, 0], (0,))):
            with self.subTest(selection_row=row):
                self.assertEqual(cuts[row]['layers'], [background, dict(sprite, frames=selection)])
                if not changed:
                    continue
                records = [package.layers[index] for index in changed]
                # 9 与 29 的记录框重叠，交换表情的差分可落在任一框内。
                x, y = sprite['x'], sprite['y']
                left = max(0, x + min(record.x for record in records))
                top = max(0, y + min(record.y for record in records))
                right = min(1280, x + max(record.x + record.width for record in records))
                bottom = min(720, y + max(record.y + record.height for record in records))
                diff = ImageChops.difference(frames[122], frames[row]).getbbox()
                self.assertIsNotNone(diff)
                self.assertTrue(left <= diff[0] < diff[2] <= right and top <= diff[1] < diff[3] <= bottom,
                                f'差分框 {diff} 超出表情绘制框 {(left, top, right, bottom)}')

    @unittest.skipUnless((advhd.DEFAULT_GAME / 'Rio.arc').is_file(), '缺少本机 IMHHW Steam 归档')
    def test_position_at_entry(self):
        game = advhd.open_game(None)
        shot, = game.plan('CO1_001', 'en', 122, 122)['cuts']
        sprite, = [l for l in shot['layers'] if l['slot'] == 'st01']
        self.assertEqual((sprite['position_source'], sprite['x'], sprite['y']), ('script', 550, -100))
        for shot in game.plan('CO2_004', 'en', 58, 60)['cuts']:
            sprite, = [l for l in shot['layers'] if l['slot'] == 'st04']
            self.assertEqual((sprite['position_source'], sprite['x'], sprite['y']), ('fallback', 0, 0))
            self.assertTrue(any('st04' in n and '回退' in n for n in shot['notes']))

    @unittest.skipUnless((advhd.DEFAULT_GAME / 'Rio.arc').is_file(), '缺少本机 IMHHW Steam 归档')
    def test_missing_lng_uses_embedded_english(self):
        from copy import copy

        game = advhd.open_game(None)
        english = game.plan('CO1_001', 'en', 122, 128)
        self.assertEqual((english['lang'], english['text_source'], english['cps']), ('en', 'ws2', 15))
        fallback = game
        if 'co1_001.lng' in game.assets.index:
            chinese = game.plan('CO1_001', 'zh-CN', 122, 128)
            self.assertEqual((chinese['lang'], chinese['text_source'], chinese['cps']), ('zh-CN', 'lng', 6))
            assets = copy(game.assets)
            assets.index = game.assets.index.copy()
            del assets.index['co1_001.lng']
            fallback = advhd.Game(assets)
            self.assertIn('co1_001.lng', game.assets.index)
        self.assertEqual(fallback.plan('CO1_001', 'zh-CN', 122, 128), english)
        self.assertIn('CO1_001', fallback.list_scripts())
