import unittest

from gal2film.film import schedule, skip_monologue, subtitles


def cut(**overrides):
    return dict(dict(row=1, text='', voices=[], dissolve=0, pause=0,
                     music='', music_fade=0, sounds=[]), **overrides)


class ScheduleTests(unittest.TestCase):
    def test_voice_minimum_uses_longest_clip_and_rounds_up(self):
        durations = {'short': 0.5, 'long': 1.26}
        scene = cut(voices=list(durations))
        shots, tracks = schedule(dict(cps=10, cuts=[scene]), durations.__getitem__)
        self.assertEqual(shots[0]['off'], 31)
        self.assertEqual([(t['file'], t['start']) for t in tracks], [('short', 0), ('long', 0)])
        scene.update(row=7, duration=1.25)
        with self.assertRaisesRegex(ValueError, r'7.*1\.260'):
            schedule(dict(cps=10, cuts=[scene]), durations.__getitem__)

    def test_unvoiced_reading_time_and_floor(self):
        shots, tracks = schedule(dict(cps=10, cuts=[cut(text='x' * 21), cut(text='x')]), {}.__getitem__)
        self.assertEqual([s['off'] - s['at'] for s in shots], [51, 27])
        self.assertEqual(tracks, [])

    def test_music_continues_then_switches_and_stops(self):
        cuts = [cut(duration=1, music=name, music_fade=0.25) for name in ('a', 'a', 'b', '')]
        _, tracks = schedule(dict(cps=10, cuts=cuts), {}.__getitem__)
        self.assertEqual(tracks, [
            dict(kind='music', file='a', start=0, stop=48, length=2.25, fade=0.25),
            dict(kind='music', file='b', start=48, stop=72, length=1.25, fade=0.25),
        ])

    def test_se_replacement_and_wildcard_stop_leave_music_alone(self):
        cuts = [cut(duration=1, music='music', sounds=events) for events in (
            [dict(slot='left', file='a'), dict(slot='right', file='b')],
            [dict(slot='left', file='c', stop=0.25)],
            [dict(slot='*', stop=0.5)],
        )]
        _, tracks = schedule(dict(cps=10, cuts=cuts), {}.__getitem__)
        self.assertEqual([(t['kind'], t['file'], t['start'], t['length'], t['fade']) for t in tracks], [
            ('music', 'music', 0, 3, 0.5), ('se', 'a', 0, 1.25, 0.25),
            ('se', 'b', 0, 2.5, 0.5), ('se', 'c', 24, 1.5, 0.5),
        ])

    def test_dissolve_precedes_voice_and_pause_follows_subtitles(self):
        cuts = [cut(text='hello', duration=1, dissolve=0.25, pause=0.5, voices=['v']), cut()]
        shots, tracks = schedule(dict(cps=10, cuts=cuts), {'v': 1}.__getitem__)
        self.assertEqual(tuple(shots[0][key] for key in ('start', 'at', 'off', 'end')), (0, 6, 30, 42))
        self.assertEqual(shots[1]['start'], 42)
        self.assertEqual(tracks[0]['start'], 6)
        srt, _ = subtitles(shots)
        self.assertEqual(srt, '1\n00:00:00,250 --> 00:00:01,250\nhello\n\n')


class SubtitleTests(unittest.TestCase):
    def check_pages(self, project, expected):
        original = repr(project)
        shots, _ = schedule(project, {'v': 1}.__getitem__)
        srt, ass = subtitles(shots)
        self.assertEqual(repr(project), original)
        self.assertEqual([block.split('\n', 2)[2] for block in srt.strip().split('\n\n')], expected)
        self.assertEqual([line.split(',,0,0,0,,')[1].replace(r'\N', '\n')
                          for line in ass.splitlines() if line.startswith('Dialogue:')], expected)

    def test_mixed_and_filtered(self):
        project = dict(cps=10, cuts=[cut(text='旁白'), cut(text='甲', speaker='A'),
                                    cut(text='乙', voices=['v']), cut(), cut(text='  ')])
        self.check_pages(project, ['旁白', '「甲」', '「乙」'])
        self.check_pages(skip_monologue(project), ['甲', '乙'])
        self.check_pages(dict(cps=10, cuts=[cut(text='旁白'), cut(speaker='A')]), ['旁白'])

    def test_manual_classification_and_voice_protection(self):
        project = dict(cps=10, cuts=[cut(text='旁白', speaker='A', monologue=True),
                                    cut(text='念白', voices=['v'], monologue=True),
                                    cut(text='对白', monologue=False)])
        self.check_pages(skip_monologue(project), ['念白', '「对白」'])

    def test_quotes_per_page_and_english_width(self):
        line = '字' * 23
        english = 'a' * 46
        project = dict(cps=10, cuts=[cut(text='旁白'), cut(text='「' + line * 3 + '」', speaker='A'),
                                    cut(text='“已有”', speaker='A'), cut(text=english, speaker='A')])
        self.check_pages(project, ['旁白', f'「{line}\n{line}」', f'「{line}」', '“已有”', f'「{english}」'])

    def test_two_line_pages_and_literal_ass_controls(self):
        first = '字' * 23
        second = '文' * 23
        last = r'{\pos(0,0)}\N'
        shots, _ = schedule(dict(cps=100, cuts=[cut(text=first + second + last, duration=2.5)]), {}.__getitem__)
        srt, ass = subtitles(shots)
        self.assertEqual(srt, f'1\n00:00:00,000 --> 00:00:01,958\n{first}\n{second}\n\n'
                              f'2\n00:00:01,958 --> 00:00:02,500\n{last}\n\n')
        self.assertEqual([line for line in ass.splitlines() if line.startswith('Dialogue:')], [
            f'Dialogue: 0,0:00:00.00,0:00:01.96,Film,,0,0,0,,{first}\\N{second}',
            'Dialogue: 0,0:00:01.96,0:00:02.50,Film,,0,0,0,,｛＼pos(0,0)｝＼N',
        ])


if __name__ == '__main__':
    unittest.main()
