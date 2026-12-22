import unittest

from gal2film.director import direct
from gal2film.film.pictures import build_pictures


def split(cut):
    pictures = build_pictures([dict(start=0, at=0, end=90, cut=cut)])
    return [p['cut'].get('quake') for p in pictures]


class QuakeSplitTests(unittest.TestCase):
    def test_replace_and_split(self):
        a = dict(ax=1, ay=2, period=.2, count=3)
        b = dict(a, id=7, ax=4)
        project = dict(cuts=[dict(row=1, layers=[], quake=a), dict(row=2, layers=[], quake=b),
                             dict(row=3, layers=[])])
        shots = [dict(at=0), dict(at=.3, visual_row=1), dict(at=.6, visual_row=3)]
        edits = [dict(row=1, visual_row=2, shots=shots), dict(row=2, visual_row=3)]
        first, second, _ = direct(project, dict(version=1, edits=edits))['cuts']
        self.assertEqual(first['quake'], b)
        self.assertNotIn('quake', second)
        self.assertEqual(split(first), [b, a, None])
        self.assertEqual(project['cuts'][0]['quake'], a)

    def test_legacy_source_row(self):
        quake = dict(ax=1, ay=2, period=.2, count=3, id=9)
        parts = [dict(at=0, visual_row=1, layers=[], black=False),
                 dict(at=.5, visual_row=2, layers=[], black=False)]
        cut = dict(row=1, shots=parts, quake=quake)
        self.assertEqual(split(cut), [quake, None])
        self.assertEqual(split(dict(cut, visual_row=2)), [None, quake])
