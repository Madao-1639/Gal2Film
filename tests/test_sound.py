import unittest

from gal2film.film.sound import validate_sound
from gal2film.film.timeline import build_timeline


def cut(row, music='A', **kwargs):
    return dict(dict(row=row, music=music, music_fade=0, voices=[], sounds=[], layers=[],
                     text='', duration=1, pause=0, dissolve=0), **kwargs)


def tracks(sound, *cuts):
    project = dict(cps=6, director_version=1, sound=sound, cuts=cuts)
    return build_timeline(project, lambda file: 0.5)['tracks']


class SoundTests(unittest.TestCase):
    def test_invalid(self):
        bed = dict(file='wind', start=0, end=1)
        point = dict(time=0, gain=1)
        for bad in [None, [], {'other': 1}, {'crossfade': False}, {'crossfade': -1},
                    {'ducking': {'gain': 1.1}}, {'ducking': {'hold': float('inf')}},
                    {'ducking': {'other': 0}}, {'envelopes': {'music': []}},
                    {'envelopes': {'music': [point, dict(point, time=0.01)]}},
                    {'envelopes': {'music': [dict(point, gain=float('nan'))]}},
                    {'envelopes': {'other': [point]}}, {'ambience': [{'file': 'a'}]},
                    *[{'ambience': [dict(bed, **change)]} for change in
                      [dict(file=' '), dict(end=0), dict(gain=True), dict(extra=1),
                       dict(fade_in=1, fade_out=0.5), dict(gain=4.1)]]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_sound(bad)

    def test_bounds_and_opt_in(self):
        for sound in [dict(envelopes=dict(se=[dict(time=2, gain=4)])),
                      dict(ambience=[dict(file='a', start=0, end=2)])]:
            self.assertIsNone(validate_sound(sound))
            with self.assertRaises(ValueError):
                tracks(sound, cut(0))
            project = dict(cps=6, sound=sound, cuts=[cut(0)])
            self.assertEqual(build_timeline(project, lambda _: 0)['tracks'], tracks({}, cut(0)))

    def test_ambience(self):
        bed = dict(file='wind', start=0.5, end=2)
        sound = dict(ambience=[bed, dict(bed, gain=0, fade_in=0.25, fade_out=1)],
                     envelopes=dict(ambience=[dict(time=2, gain=4)]))
        music, a, b = tracks(sound, cut(0), cut(1))
        self.assertNotIn('envelope', music)
        self.assertEqual(a, dict(kind='ambience', file='wind', start=12, length=1.5,
                                 source={'ambience': 0}, fade=0, envelope=[[48, 4]]))
        self.assertEqual(b, dict(a, source={'ambience': 1}, gain=0, fade_in=0.25, fade=1))

    def test_crossfade(self):
        a, b, c = tracks(dict(crossfade=2), cut(0), cut(1), cut(2, 'B'), cut(3, ''), cut(4, 'C'))
        self.assertNotIn('fade_in', a)
        self.assertEqual((a['length'], a['fade'], b['fade_in']), (3, 1, 1))
        self.assertNotIn('fade_in', c)

    def test_ducking(self):
        music, *voices = tracks(dict(ducking={}), cut(0, voices=['a']),
                                cut(1, voices=['b'], voice_offset=-0.25), cut(2))
        self.assertEqual(music['ducking'], [[0, 0.5], [36, 0.5], [48, 1]])
        self.assertTrue(all('ducking' not in v for v in voices))

    def test_overlap_and_tail(self):
        music, *_ = tracks(dict(ducking=dict(hold=0)), cut(0, voices=['a'], voice_offset=0.75),
                           cut(1, voices=['b'], voice_offset=0.25 - 1/24))
        self.assertEqual(music['ducking'], [[15, 1], [18, 0.5], [41, 0.5], [48, 0.5 + 7/24]])
