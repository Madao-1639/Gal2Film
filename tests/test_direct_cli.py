import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gal2film import cli


class DirectCLI(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = root / 'source.json'
        self.recipe = root / 'recipe.json'
        self.output = root / 'out' / 'film.json'
        self.game = self.enterContext(patch.object(cli, 'open_game'))
        cut = dict(row=1, text='旁白', voices=[], layers=[dict(file='a.png')],
                   dissolve=0, pause=1, music='', music_fade=0, sounds=[dict(slot='a', file='x')])
        self.data = dict(profile='advhd.imhhw-steam', cps=6, cuts=[cut], gain=dict(se=1))
        self.source.write_text(json.dumps(self.data), encoding='utf-8')
        self.recipe.write_text(json.dumps(dict(version=1, edits=[dict(row=1, subtitle_offset=0.5)])),
                               encoding='utf-8')

    def command(self, *args):
        with patch('sys.argv', ['gal2film', *map(str, args)]), patch('sys.stdout'), patch('builtins.print') as out:
            cli.main()
            return json.loads(out.call_args.args[0])

    def direct(self, output):
        return self.command('direct', self.source, '--recipe', self.recipe, '-o', output)

    def test_direct_and_analyze(self):
        self.assertEqual(self.direct(self.output)['cuts'], 1)
        self.game.assert_not_called()
        self.assertEqual(json.loads(self.output.read_bytes())['director_version'], 1)
        with patch('gal2film.render.prepare.audio_files', return_value=(None, {'x': .4}.__getitem__)), \
                patch('subprocess.Popen', side_effect=AssertionError('不应编码')):
            for path, mode in [(self.source, 'faithful'), (self.output, 'directed')]:
                result = self.command('analyze', path)
                self.game.assert_called_with('advhd', None)
                self.assertEqual(result['mode'], mode)
                shot = result['shots'][0]
                self.assertEqual(shot['subtitle']['at'], result['fps'] // 2 if mode == 'directed' else 0)
                self.assertEqual(shot['end'], result['frames'])
                self.assertEqual(shot['layers'], ['a.png'])
                self.assertEqual(shot['sounds'], cli.inspect_cut(self.data['cuts'][0])['sounds'])
                self.assertEqual(result['tracks'][0]['file'], 'x')
                self.assertEqual(result['tracks'][0]['end'], 10)
                self.assertEqual(result['tracks'][0]['source'], dict(row=1, event=0, slot='a'))
                self.assertIn('diagnostics', result)

    def test_reject_outputs_and_skip(self):
        with patch('sys.stderr'):
            for path in (self.source, self.recipe, self.output.with_suffix('.mp4')):
                with self.subTest(path=path), self.assertRaises(SystemExit):
                    self.direct(path)
            self.direct(self.output)
            with self.assertRaises(SystemExit):
                self.command('render', self.output, '-o', 'unused.mp4', '--skip-monologue')
        self.game.assert_not_called()

    def test_validate_subtitles(self):
        self.data['cuts'][0].update(text='字' * 500, duration=0.05)
        self.source.write_text(json.dumps(self.data), encoding='utf-8')
        with patch('sys.stderr') as err, self.assertRaises(SystemExit):
            self.command('analyze', self.source)
        self.assertIn('字幕过长', str(err.write.call_args))
