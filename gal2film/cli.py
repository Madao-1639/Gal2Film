"""python -m gal2film --help"""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys

from .director import direct
from .engines import DEFAULT_ENGINE, ENGINES, engine_for_profile, open_game
from .film import skip_monologue
from .render import analyze, render, storyboard


def inspect_cut(cut):
    result = {k: cut.get(k) for k in ('row', 'speaker', 'text', 'voices', 'music')}
    result['sounds'] = cut.get('sounds', [])
    result['notes'] = cut.get('notes', [])
    fields = ('file', 'slot', 'x', 'y', 'position_source')
    result['layers'] = [{k: layer.get(k) for k in fields} for layer in cut.get('layers') or []]
    return result


def direct_json(source, recipe, output):
    if output.suffix.lower() != '.json':
        raise ValueError('镜头表输出必须是 .json 文件')
    for path in (source, recipe):
        if output.resolve() == path.resolve() or (output.exists() and output.samefile(path)):
            raise ValueError('输出不能覆盖输入镜头表或配方')
    data = direct(json.loads(source.read_text(encoding='utf-8-sig')),
                  json.loads(recipe.read_text(encoding='utf-8-sig')))
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(payload, encoding='utf-8')
    return dict(output=str(output), cuts=len(data['cuts']))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(prog='gal2film', description='视觉小说离线影片制作')
    parser.add_argument('--engine', choices=ENGINES, help='游戏引擎，渲染时默认按镜头表选择')
    parser.add_argument('--game', type=Path, help='游戏目录')
    subs = parser.add_subparsers(dest='action', required=True)
    subs.add_parser('list', help='列出候选脚本')
    subs.add_parser('audit', help='只读检查脚本可解析性和素材引用')
    for name, help_text in [('inspect', '查看对白、语音与行号'), ('plan', '导出可编辑镜头表')]:
        sub = subs.add_parser(name, help=help_text)
        sub.add_argument('script', help='脚本名')
        sub.add_argument('--lang', default='zh-CN')
        sub.add_argument('--start', type=int, default=0, help='首行，从 0 开始')
        sub.add_argument('--end', type=int, help='含末行，默认至脚本末尾')
        if name == 'plan':
            sub.add_argument('-o', '--output', type=Path, required=True)
    sub = subs.add_parser('direct', help='按配方生成导演镜头表（无需游戏）')
    sub.add_argument('source', type=Path)
    sub.add_argument('--recipe', type=Path, required=True)
    sub.add_argument('-o', '--output', type=Path, required=True)
    sub = subs.add_parser('analyze', help='预览排程并校验字幕，不编码')
    sub.add_argument('project', type=Path)
    sub = subs.add_parser('storyboard', help='抽取每个分镜的首、中、末帧，生成 PNG 联系表')
    sub.add_argument('project', type=Path)
    sub.add_argument('--page', type=int, default=1, help='从 1 开始，每页 10 个分镜')
    sub.add_argument('-o', '--output', type=Path, required=True)
    sub = subs.add_parser('render', help='将镜头表渲染为 MP4（默认附同名 SRT）')
    sub.add_argument('project', type=Path)
    sub.add_argument('-o', '--output', type=Path, required=True)
    mode = sub.add_mutually_exclusive_group()
    mode.add_argument('--burn', action='store_true', help='仅输出烧录字幕的 MP4，同名 SRT 已存在时请换输出名')
    mode.add_argument('--no-burn', dest='burn', action='store_false', help='输出干净 MP4 和同名 SRT（默认）')
    sub.set_defaults(burn=False)
    for name in ('inspect', 'plan', 'render'):
        help_text = '跳过无语音的独白（默认保留；有文本且无说话人时视为独白）'
        if name == 'render':
            help_text += '，仅对本次渲染生效，不修改原镜头表'
        subs.choices[name].add_argument('--skip-monologue', action='store_true', help=help_text)
    args = parser.parse_args()
    try:
        if args.action == 'direct':
            print(json.dumps(direct_json(args.source, args.recipe, args.output), ensure_ascii=False))
            return
        if args.action in ('analyze', 'storyboard', 'render'):
            data = json.loads(args.project.read_text(encoding='utf-8-sig'))
            engine = engine_for_profile(data.get('profile') if isinstance(data, dict) else None)
            if args.action == 'render' and args.skip_monologue and 'director_version' in data:
                raise ValueError('导演镜头表不能使用 --skip-monologue')
            if args.engine and args.engine != engine:
                raise ValueError(f'指定引擎 {args.engine} 与镜头表 profile 不匹配，应使用 {engine}')
        else:
            engine = args.engine or DEFAULT_ENGINE
        try:
            session = open_game(engine, args.game)
        except ModuleNotFoundError as exc:
            detail = str(exc) or f'缺少模块：{exc.name}'
            parser.error(f'无法加载引擎 {engine}，{detail}')
        if args.action == 'list':
            result = session.list_scripts()
        elif args.action == 'audit':
            result = session.audit()
        elif args.action == 'analyze':
            result = analyze(data, session.assets)
        elif args.action == 'storyboard':
            result = storyboard(data, session.assets, args.output, args.page)
        elif args.action == 'render':
            if args.skip_monologue:
                data = skip_monologue(data)
            result = render(data, session.assets, args.output, args.burn)
            if 'skipped_rows' in data:
                result['skipped_rows'] = data['skipped_rows']
        else:
            data = session.plan(args.script, args.lang, args.start, args.end)
            rows = data['rows']
            metadata = {k: data[k] for k in ('lang', 'text_source') if k in data}
            if args.skip_monologue:
                data = skip_monologue(data)
            if args.action == 'inspect':
                result = [inspect_cut(c) | metadata for c in data['cuts']]
            else:
                if args.output.suffix.lower() != '.json':
                    raise ValueError('镜头表输出必须是 .json 文件')
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
                result = dict(output=str(args.output), cuts=len(data['cuts']), rows=rows, **metadata,
                              notes={c['row']: c['notes'] for c in data['cuts'] if c.get('notes')})
                if 'skipped_rows' in data:
                    result['skipped_rows'] = data['skipped_rows']
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, IndexError, struct.error, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
