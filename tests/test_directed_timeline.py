import unittest

from gal2film.film import build_timeline, schedule


def cut(row, **kwargs):
    return dict(dict(row=row, text='', duration=1, voices=[], music='', music_fade=0,
                     dissolve=0, pause=0, sounds=[]), **kwargs)


def build(*cuts, **options):
    project = dict(dict(cps=10, director_version=1, cuts=cuts), **options)
    return build_timeline(project, {'v': 1.5}.__getitem__)


class DirectedTimelineTests(unittest.TestCase):
    def test_independent_shifts(self):
        result = build(cut(0), cut(1, text='甲', visual_row=7, voices=['v'], dissolve=.25,
                                   voice_offset=-.51, subtitle_offset=.26), cut(2, text='  '))
        self.assertEqual(result['shots'][1]['at'], 30)
        self.assertEqual(result['tracks'][0]['start'], 18)
        self.assertEqual([(s['at'], s['off']) for s in result['captions']], [(36, 60)])

    def test_l_cut_keeps_voice_across_next_picture(self):
        first = cut(0, voices=['v'], text='甲')
        second = cut(1, text='乙')
        with self.assertRaisesRegex(ValueError, '时长不足'):
            schedule(dict(cps=10, cuts=[first, second]), {'v': 1.5}.__getitem__)
        timeline = build(first, second)
        self.assertEqual(timeline['shots'][1]['start'], 24)
        self.assertEqual(timeline['captions'][0]['off'], 24)
        voice, = timeline['tracks']
        self.assertEqual((voice['start'], voice['source']['row']), (0, 0))
        self.assertGreaterEqual(voice['length'], 1.5)

    def test_bounds(self):
        for scene in [cut(1, text='甲', subtitle_offset=x) for x in (-.1, .1)] + [
            cut(1, voices=['v'], voice_offset=x) for x in (-1, 0, 1)] + [
            cut(1, sounds=[dict(slot='*', offset=x)]) for x in (-1, 1)]:
            with self.subTest(scene=scene), self.assertRaises(ValueError):
                build(scene)
        for delta in (.5, 1):
            with self.assertRaises(ValueError):
                build(cut(0, text='甲', subtitle_offset=delta), cut(1, text='乙', subtitle_offset=-delta))

    def test_se_order(self):
        result = build(cut(0, sounds=[dict(slot='x', file='b', offset=1.25, stop=.25)]),
                       cut(1, sounds=[dict(slot='x', file='a', offset=-.5),
                                      dict(slot='*', offset=.25)]))
        self.assertEqual(result['tracks'], [dict(kind='se', file='a', start=12, stop=30,
                                                 fade=.25, length=1, source=dict(row=1, event=0, slot='x'))])
        self.assertEqual(result['diagnostics'], [dict(code='se_zero_length', row=0, event=0,
                                                      file='b', slot='x', frame=30)])

    def test_legacy_and_version(self):
        scene = cut(4, text='甲', subtitle_offset=-1, sounds=[dict(slot='*'),
                    dict(slot='x', file='a', offset=1), dict(slot='x', file='b')])
        project = dict(cps=10, cuts=[scene])
        result = build_timeline(project, {}.__getitem__)
        self.assertEqual(result['diagnostics'][0]['event'], 1)
        self.assertEqual(result['captions'], result['shots'])
        self.assertEqual(schedule(project, {}.__getitem__), (result['shots'], [
            dict(kind='se', file='b', start=0, fade=0, length=1)]))
        for version in (True, None, 2, '1'):
            with self.assertRaisesRegex(ValueError, 'director_version'):
                build(cut(0), director_version=version)
