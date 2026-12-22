import json
from pathlib import Path
import unittest
from copy import deepcopy

from gal2film.director import direct


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.project = {'rows': 99, 'gain': {'voice': 1, 'music': 1, 'se': 1}, 'cuts': [
            {'row': 0, 'text': '旁白', 'layers': [], 'black': True},
            {'row': 7, 'text': '对白', 'speaker': '甲', 'layers': [{'file': 'a'}]},
            {'row': 9, 'text': '有声', 'monologue': True, 'voices': ['v'], 'layers': [],
             'sounds': [{'slot': 'old', 'stop': 0}]},
        ]}

    def test_compile(self):
        events = [{'slot': 'a', 'file': 'x', 'stop': 0, 'offset': -1}, {'slot': '*', 'stop': .2}]
        recipe = {'version': 1, 'order': [9, 0], 'gain': {'se': 0}, 'rules': [
            {'match': 'all', 'set': {'zoom': [1, 3], 'pause': 1}},
            {'match': 'monologue', 'set': {'pause': 2, 'duration': 3}},
            {'match': 'voiced', 'set': {'pause': 3, 'voice_offset': -.1}},
        ], 'edits': [{'row': 9, 'sounds': events, 'visual_row': 0, 'music': '', 'pause': 4},
                     {'row': 0, 'visual_row': 7, 'text': '', 'subtitle_offset': .1}]}
        before = deepcopy((self.project, recipe))
        result = direct(self.project, recipe)
        a, b = result['cuts']
        self.assertEqual(result['director_version'], 1)
        self.assertEqual(result['rows'], 99)
        self.assertEqual(result['gain'], {'voice': 1, 'music': 1, 'se': 0})
        self.assertEqual(a, {**self.project['cuts'][2], **recipe['edits'][0], 'black': True,
                             'zoom': [1, 3], 'duration': 3, 'voice_offset': -.1})
        self.assertEqual(b, {**recipe['edits'][1], 'layers': [{'file': 'a'}], 'pause': 2,
                             'duration': 3, 'zoom': [1, 3]})
        self.assertRaises(ValueError, direct, result, {'version': 1})
        a['zoom'][0] = 2
        a['sounds'].clear()
        b['layers'].clear()
        self.assertEqual(b['zoom'], [1, 3])
        self.assertEqual((self.project, recipe), before)

    def test_default_order(self):
        self.project['cuts'].append({'row': 11, 'text': '  ', 'voices': []})
        rules = [{'match': 'dialogue', 'set': {'pause': 1}}]
        cuts = direct(self.project, {'version': 1, 'rules': rules})['cuts']
        self.assertEqual([c.get('pause') for c in cuts], [None, 1, None, None])

    def test_dialogue_recipe_is_independent_of_row_numbers(self):
        path = Path(__file__).resolve().parents[1] / 'recipes' / 'dialogue.json'
        recipe = json.loads(path.read_bytes())
        for start in (0, 100):
            project = deepcopy(self.project)
            for cut in project['cuts']:
                cut['row'] += start
            result = direct(project, recipe)
            self.assertEqual([c['pause'] for c in result['cuts']], [.5, .25, .25])
            self.assertEqual([c.get('subtitle_offset', 0) for c in result['cuts']], [0, 0, .125])

    def test_invalid(self):
        cases = [{'version': True}, {'unknown': 1}, {'gain': {'se': 5}}, {'gain': {'x': 1}},
                 {'rules': [{'match': 'bad', 'set': {}}]}, {'rules': None},
                 {'edits': [{'row': 0}] * 2}, {'order': [7], 'edits': [{'row': 0}]}]
        cases += [{'order': x} for x in ([], [0, 0], [3], [False], [0.0], '0')]
        cases += [{'rules': [{'match': 'all', 'set': x}]} for x in (
            {'text': ''}, {'pause': True}, {'duration': 0}, {'zoom': [1]}, {'zoom': [1, 4]},
            {'dissolve': -1}, {'music_fade': float('nan')}, {'voice_offset': float('inf')})]
        cases += [{'edits': [{'row': 0, **x}]} for x in (
            {'visual_row': 1}, {'music': None}, {'text': 1}, {'extra': 1})]
        cases += [{'edits': [{'row': 0, 'sounds': [x]}]} for x in (
            {'file': 'a'}, {'slot': 'x'}, {'slot': '*', 'file': 'a'}, {'slot': 'x', 'stop': -1},
            {'slot': 'x', 'file': ''}, {'slot': 'x', 'stop': 1, 'offset': False})]
        for case in cases:
            with self.subTest(case=case):
                self.assertRaises(ValueError, direct, self.project, {'version': 1, **case})
        self.assertRaises(ValueError, direct, self.project, {})
        self.project['cuts'].append(self.project['cuts'][0])
        self.assertRaises(ValueError, direct, self.project, {'version': 1, 'order': [7]})
