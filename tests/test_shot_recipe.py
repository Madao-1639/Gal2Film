from copy import deepcopy
import unittest

from gal2film.director import direct


CAM = [{'t': 0, 'x': .5, 'y': .5, 'zoom': 1, 'ease': 'smooth'}]
PROJECT = {'cuts': [{'row': 1, 'layers': [], 'voices': ['v'], 'text': 'a'},
                    {'row': 2, 'black': True, 'layers': [{'slot': s} for s in 'abc']}]}


class ShotRecipeTest(unittest.TestCase):
    def test_compile(self):
        recipe = {'version': 1, 'order': [1], 'cameras': {'wide': CAM},
                  'rules': [{'match': 'all', 'set': {'zoom': [1, 2]}}],
                  'edits': [{'row': 1, 'visual_row': 2, 'camera': 'wide', 'shots': [
                      {'at': 0, 'slots': ['c', 'a']},
                      {'at': .3, 'visual_row': 1, 'camera': CAM},
                      {'at': .6, 'visual_row': 2, 'camera': 'wide', 'dissolve': .2}]}]}
        before = deepcopy((PROJECT, recipe))
        cut = direct(PROJECT, recipe)['cuts'][0]
        self.assertNotIn('zoom', cut)
        a, b, c = cut['shots']
        self.assertEqual(a, {'at': 0, 'visual_row': 2, 'black': True,
                             'layers': [{'slot': 'a'}, {'slot': 'c'}]})
        self.assertEqual(b, {'at': .3, 'visual_row': 1, 'black': False, 'layers': [], 'camera': CAM})
        self.assertEqual(c['dissolve'], .2)
        c['layers'].clear()
        c['camera'][0]['x'] = 0
        self.assertEqual(cut['camera'], CAM)
        self.assertEqual(b['camera'], CAM)
        self.assertEqual(len(cut['layers']), 3)
        self.assertEqual(before, (PROJECT, recipe))

    def test_precedence(self):
        recipe = {'version': 1, 'rules': [{'match': 'all', 'set': {'camera': CAM}},
                                          {'match': 'voiced', 'set': {'zoom': [1, 2]}}],
                  'edits': [{'row': 2, 'zoom': [2, 1]}]}
        for cut in direct(PROJECT, recipe)['cuts']:
            self.assertNotIn('camera', cut)
            self.assertIn('zoom', cut)

    def test_invalid(self):
        bad = [None, [], [{}], [{'at': .1}], [{'at': 0, 'dissolve': 0}], [{'at': 0, 'zoom': 1}]]
        bad += [[{'at': 0}, {'at': t}] for t in (0, 1, True, float('nan'), -1)]
        bad += [[{'at': 0, 'slots': s}] for s in ([], [''], ['a', 'a'], ['d'], [1])]
        bad += [[{'at': 0}, dict(at=.5, **fields)] for fields in
                ({'camera': 'missing'}, {'visual_row': 3}, {'dissolve': -1}, {'dissolve': float('inf')})]
        cases = [{'edits': [{'row': 2, 'shots': shots}]} for shots in bad]
        conflict = {'camera': CAM, 'zoom': [1, 2]}
        cases += [{'cameras': {' ': CAM}}, {'cameras': {'unused': []}},
                  {'rules': [{'match': 'all', 'set': conflict}]}, {'edits': [dict(row=1, **conflict)]}]
        for fields in cases:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                direct(PROJECT, dict(version=1, **fields))
