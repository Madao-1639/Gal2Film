import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from gal2film import cli, engines


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(engines.ENGINES, {'demo': ('demo.test', 'fake_adapter')}))
        self.demo = Mock(PROFILE='demo.test')
        self.default = Mock(PROFILE='advhd.imhhw-steam')
        modules = {'fake_adapter': self.demo, 'gal2film.engines.advhd': self.default}
        self.load = self.enterContext(patch.object(engines, 'import_module', side_effect=modules.__getitem__))
        self.path = Path(self.enterContext(TemporaryDirectory())) / 'project.json'

    def command(self, *args):
        with patch('sys.argv', ['gal2film', *map(str, args)]), patch('sys.stdout'), patch('builtins.print') as output:
            cli.main()
            return json.loads(output.call_args.args[0])

    def test_second_engine(self):
        session = self.demo.open_game.return_value
        session.list_scripts.return_value = ['story']
        session.audit.return_value = {'ok': True}
        layer = dict(file='art', slot='front', x=4, y=-5, position_source='scene')
        project = dict(profile='demo.test', rows=2, cuts=[dict(row=2, layers=[layer], notes=['note']), dict(row=3)])
        session.plan.return_value = project
        flags = ['--engine', 'demo', '--game', 'root']
        self.assertEqual(self.command(*flags, 'list'), ['story'])
        self.demo.open_game.assert_called_once_with(Path('root'))
        self.assertEqual(self.command(*flags, 'audit'), {'ok': True})
        cuts = self.command(*flags, 'inspect', 'story')
        self.assertEqual(cuts[0]['layers'], [layer])
        self.assertEqual(cuts[0]['notes'], ['note'])
        self.assertEqual(cuts[1]['layers'], [])
        self.command(*flags, 'plan', 'story', '--lang', 'ja', '--start', 2, '--end', 3, '-o', self.path)
        session.plan.assert_called_with('story', 'ja', 2, 3)
        self.assertEqual(json.loads(self.path.read_bytes()), project)
        with patch.object(cli, 'render', return_value={}) as render:
            self.command('render', self.path, '-o', 'film.mp4')
            render.assert_called_once_with(project, session.assets, Path('film.mp4'), False)
        self.default.open_game.assert_not_called()

    def test_default(self):
        session = self.default.open_game.return_value
        session.list_scripts.return_value = ['demo']
        session.audit.return_value = {}
        session.plan.return_value = dict(rows=0, cuts=[], profile=self.default.PROFILE)
        self.assertEqual(self.command('list'), ['demo'])
        self.default.open_game.assert_called_once_with(None)
        self.command('audit')
        self.command('inspect', 'demo')
        self.command('plan', 'demo', '-o', self.path)
        session.plan.assert_called_with('demo', 'zh-CN', 0, None)
        with patch.object(cli, 'render', return_value={}) as render:
            self.command('render', self.path, '-o', 'film.mp4')
            self.assertIs(render.call_args.args[1], session.assets)
        self.demo.open_game.assert_not_called()

    def test_reject_before_import(self):
        for flags, profile in [([], 'unknown'), ([], None), (['--engine', 'advhd'], 'demo.test'),
                               (['--engine', 'os.path'], 'demo.test')]:
            self.path.write_text(json.dumps(dict(profile=profile)), encoding='utf-8')
            with self.subTest(flags=flags, profile=profile), patch('sys.stderr'), self.assertRaises(SystemExit) as error:
                self.command(*flags, 'render', self.path, '-o', 'film.mp4')
            self.assertEqual(error.exception.code, 2)
        self.load.assert_not_called()

    def test_actual_language_and_source(self):
        session = self.demo.open_game.return_value
        for metadata in [{}, dict(lang='en', text_source='ws2'), dict(lang='fr', text_source='custom')]:
            with self.subTest(metadata=metadata):
                session.plan.return_value = dict(rows=2, cuts=[dict(row=0), dict(row=1)], **metadata)
                flags = ['--engine', 'demo']
                cuts = self.command(*flags, 'inspect', 'story')
                self.assertEqual(len(cuts), 2)
                summary = self.command(*flags, 'plan', 'story', '-o', self.path)
                for item in [*cuts, summary]:
                    self.assertEqual({k: item[k] for k in ('lang', 'text_source') if k in item}, metadata)

    def test_help_does_not_load_engine(self):
        for args in [('--help',), ('--engine', 'advhd', 'plan', '--help')]:
            with self.assertRaises(SystemExit) as error:
                self.command(*args)
            self.assertEqual(error.exception.code, 0)
        self.load.assert_not_called()

    def test_missing_engine_dependency(self):
        self.load.side_effect = ModuleNotFoundError(name='demo_dependency')
        with patch('sys.stderr') as stderr, self.assertRaises(SystemExit) as error:
            self.command('--engine', 'demo', 'list')
        self.assertEqual(error.exception.code, 2)
        self.assertIn('无法加载引擎 demo，缺少模块：demo_dependency', stderr.write.call_args.args[0])

    def test_engine_dependency_hint_is_preserved(self):
        hint = '请将 GALREV_ROOT 指向包含 galrev 包的源码目录（当前：missing）'
        self.load.side_effect = ModuleNotFoundError(hint, name='galrev')
        with patch('sys.stderr') as stderr, self.assertRaises(SystemExit) as error:
            self.command('list')
        self.assertEqual(error.exception.code, 2)
        self.assertIn(hint, stderr.write.call_args.args[0])
