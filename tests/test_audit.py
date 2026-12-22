import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gal2film.engines.advhd import Game, instructions
from gal2film.engines.advhd.config import ws2
from gal2film.engines.advhd.audit import audit


class AuditTests(unittest.TestCase):
    def test_pairs_counts_and_index_only_resources(self):
        assets = SimpleNamespace(index=dict.fromkeys([
            'z.lng', 'z.ws2', 'b.lng', 'b.ws2', 'a.lng', 'a.ws2',
            'unpaired.lng', 'unpaired-other.ws2', 'present.png',
        ]), read={'unpaired-other.ws2': ws2.encode(b'\xff' + bytes(8))}.__getitem__)
        cuts = [
            dict(text='PRIVATE', notes=['PRIVATE', 'PRIVATE'], layers=[{'file': 'PRESENT.PNG'}],
                 music='music.ogg', voices=['Voice.OGG', '', 'voice.ogg'],
                 sounds=[{'stop': 0}, {'file': 'sound.ogg'}]),
            dict(notes=[], layers=[], music='', voices=[], sounds=[]),
            dict(notes=[], layers=[{'file': 'layer.png'}], music='', voices=[], sounds=[]),
        ]

        def make_plan(archives, script, lang, start, end):
            self.assertIs(archives, assets)
            self.assertEqual((lang, start, end), ('zh-CN', 0, None))
            if script == 'b':
                next(instructions(b'\x01'))
            if script == 'z':
                raise ValueError('PRIVATE')
            return dict(text_source='lng', rows=3, cuts=cuts)

        with patch('gal2film.engines.advhd.audit.plan', side_effect=make_plan):
            result = audit(assets)
        self.assertEqual(list(result['scripts']), ['a', 'b', 'z'])
        self.assertEqual(result['summary'], dict(pairs=3, ws2_only=0, ok=1, branch=1, failed=1,
                                                rows=3, notes_rows=1, no_layers_rows=1,
                                                missing_resources=4))
        self.assertEqual(result['scripts']['a'], dict(
            status='ok', text_source='lng', rows=3, notes_rows=1, no_layers_rows=1,
            missing_resources=['layer.png', 'music.ogg', 'sound.ogg', 'voice.ogg'],
        ))
        self.assertEqual(result['scripts']['b']['status'], 'branch')
        self.assertTrue(result['scripts']['b']['error'])
        self.assertEqual(result['scripts']['z'], dict(status='failed', text_source='lng', error='ValueError'))
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_ws2_only_candidates(self):
        tail = b'\xff' + bytes(8)
        dialogue = b'\x14' + bytes(5) + b'Hello\0\0'
        files = {name: ws2.encode(data) for name, data in {
            'talk.ws2': dialogue + tail, 'helper.ws2': tail,
            'branch.ws2': b'\x01', 'unknown.ws2': b'\xfe',
            'later.ws2': dialogue + b'\x01',
        }.items()}
        game = Game(SimpleNamespace(index=files, read=lambda name: files[name.lower()]))
        self.assertEqual(game.list_scripts(), ['LATER', 'TALK'])
        result = game.audit()
        self.assertEqual(list(result['scripts']), ['later', 'talk'])
        self.assertEqual(result['scripts']['talk']['text_source'], 'ws2')
        self.assertEqual(result['scripts']['later']['status'], 'branch')
        counts = result['summary']
        self.assertEqual((counts['pairs'], counts['ws2_only'], counts['ok'], counts['branch']), (0, 2, 1, 1))
        for script in ('branch', 'unknown'):
            with self.assertRaises(ValueError):
                game.plan(script, 'zh-CN', 0, None)
