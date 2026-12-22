import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from gal2film import cli
from gal2film.film import schedule, skip_monologue, subtitles


def cut(row, **overrides):
    return dict(dict(row=row, text='', speaker='', voices=[], layers=[],
                     music='', music_fade=0, dissolve=0, pause=0, sounds=[]), **overrides)


class SkipMonologueTests(unittest.TestCase):
    def test_classification_and_overrides(self):
        project = dict(cuts=[
            cut(10, text='独白'),
            cut(12, text='对白', speaker='甲'),
            cut(14, text='无名有声', voices=['voice']),
            cut(16),
            cut(18, text='强制跳过', speaker='甲', monologue=True),
            cut(20, text='强制保留', monologue=False),
            cut(22, text='有声不可跳过', voices=['voice'], monologue=True),
        ])
        original = deepcopy(project)
        result = skip_monologue(project)
        self.assertEqual(result['skipped_rows'], [10, 18])
        self.assertEqual([c['row'] for c in result['cuts']], [12, 14, 16, 20, 22])
        self.assertEqual(project, original)
        self.assertEqual(skip_monologue(result), result)

    def test_all_skipped_raises(self):
        with self.assertRaises(ValueError):
            skip_monologue(dict(cuts=[cut(10, text='独白')]))

    def test_carries_events_and_transitions_without_overwriting_scene_state(self):
        sounds = [dict(slot='se', file='first'), dict(slot='se', stop=0.25),
                  dict(slot='se', file='last')]
        for dissolve, fade, expected in ((0, 0.75, (0.5, 0.75)), (1, 0, (1, 0.25))):
            with self.subTest(dissolve=dissolve, music_fade=fade):
                project = dict(cuts=[
                    cut(10, text='独白甲', sounds=sounds[:1], dissolve=0.5, music_fade=0.25,
                        layers=['old'], music='old'),
                    cut(12, text='独白乙', sounds=sounds[1:2]),
                    cut(14, sounds=sounds[2:], dissolve=dissolve, music_fade=fade,
                        layers=['current'], music='current'),
                ])
                original = deepcopy(project)
                kept, = skip_monologue(project)['cuts']
                self.assertEqual(kept['sounds'], sounds)
                self.assertEqual((kept['dissolve'], kept['music_fade']), expected)
                self.assertEqual((kept['layers'], kept['music']), (['current'], 'current'))
                self.assertEqual(project, original)

    def test_schedule_removes_reading_time_pause_and_subtitles(self):
        text = '独白' * 10
        project = dict(cps=10, cuts=[cut(10, text=text, pause=0.5, dissolve=0.25),
                                     cut(12, text='保留对白', speaker='甲')])
        before, _ = schedule(project, {}.__getitem__)
        after, _ = schedule(skip_monologue(project), {}.__getitem__)
        self.assertEqual(before[-1]['end'] - after[-1]['end'], 60)
        self.assertEqual(after[0]['at'], 6)
        for old, new in zip(subtitles(before), subtitles(after)):
            self.assertIn(text, old)
            self.assertNotIn(text, new)
            self.assertIn('保留对白', new)


class SkipMonologueCliTests(unittest.TestCase):
    def run_cli(self, *args):
        with patch('sys.argv', ['gal2film', *args]), patch('sys.stdout'), \
                patch('builtins.print') as output:
            cli.main()
            return json.loads(output.call_args.args[0])

    def test_cli_subtitle_modes(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.json'
            source.write_text(json.dumps(dict(profile='advhd.imhhw-steam')), encoding='utf-8')
            for flags, burn in [([], False), (['--no-burn'], False), (['--burn'], True)]:
                with self.subTest(flags=flags), patch('gal2film.cli.open_game'), patch('gal2film.cli.render', return_value={}) as render:
                    self.run_cli('render', str(source), '-o', str(Path(tmp) / 'film.mp4'), *flags)
                    self.assertIs(render.call_args.args[3], burn)

    def test_commands_keep_by_default_and_filter_on_request(self):
        project = dict(profile='advhd.imhhw-steam', rows=2, cuts=[
            cut(0, text='独白', notes=[]), cut(1, text='对白', speaker='甲', notes=[]),
        ])
        original = json.dumps(project).encode('utf-8')
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source.json'
            source.write_bytes(original)
            for flags, rows, skipped in [([], [0, 1], None), (['--skip-monologue'], [1], [0])]:
                with self.subTest(flags=flags), patch('gal2film.cli.open_game') as opener:
                    opener.return_value.plan.return_value = deepcopy(project)
                    inspected = self.run_cli('inspect', 'demo', *flags)
                    self.assertEqual([c['row'] for c in inspected], rows)

                    target = Path(tmp) / 'plan.json'
                    summary = self.run_cli('plan', 'demo', '-o', str(target), *flags)
                    saved = json.loads(target.read_bytes())
                    self.assertEqual([c['row'] for c in saved['cuts']], rows)
                    self.assertEqual(saved.get('skipped_rows'), skipped)
                    self.assertEqual(summary.get('skipped_rows'), skipped)
                    self.assertEqual(summary['cuts'], len(rows))

                with self.subTest(flags=flags), patch('gal2film.cli.open_game'), patch('gal2film.cli.render', return_value={}) as render:
                    summary = self.run_cli('render', str(source), '-o', str(Path(tmp) / 'film.mp4'), *flags)
                    rendered = render.call_args.args[0]
                    self.assertEqual([c['row'] for c in rendered['cuts']], rows)
                    self.assertEqual(summary.get('skipped_rows'), skipped)
                    self.assertEqual(source.read_bytes(), original)
