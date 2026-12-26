"""M2 MDF 线性剧情到共用镜头表的转换。"""
from copy import deepcopy
import re
from typing import TYPE_CHECKING

from ...film.motion import preroll
from .config import PROFILE
from .psb_signed import SignedPsbFile

if TYPE_CHECKING:
    from gal2film.film.project import Project


class BranchRequired(ValueError):
    pass


_UI_CLASSES = {'msgwin', 'cdowncls', 'syslayer', 'cinesco'}
_VISUAL_CLASSES = {'stage', 'event', 'layer2', 'layer3', 'character', 'effect', 'base', 'clayer'}
_IMAGE_EXTS = ('.png', '.tlg', '.pimg', '.bmp', '.jpg')
_AUDIO_EXTS = ('.ogg', '.opus', '.wav')
_EASE = {-1: 'out', 1: 'in', 'acdec': 'out', 'acacc': 'in'}
_RUBY = re.compile(r'\[[^,\]]+,(\d+)\]')


def _s(value) -> str:
    """PSB 字符串的 repr 含槽号，必须取其 value。"""
    return value.value if hasattr(value, 'value') else ('' if value is None else str(value))


def clean(text: str) -> str:
    """清除 MDF 行内控制符，ruby 标记去掉读音后自然保留紧随其后的基字。"""
    text = _s(text).replace(r'\n', '\n')
    text = re.sub(r'%(?:\d+|[^%;]*);', '', text)
    text = re.sub(r'#[0-9A-Fa-f]{6,8};|#;', '', text)
    text = text.replace(r'\k', '').replace(r'\p', '')
    text = _RUBY.sub('', text)
    return '\n'.join(line.strip() for line in text.split('\n'))


def linear_scenes(root: dict) -> list[dict]:
    """只串联本脚本内无条件、无选项的确定性路径。"""
    scenes = root.get('scenes') or []
    if not scenes:
        return []
    by_label = {_s(scene.get('label')): scene for scene in scenes}
    current = by_label.get('*start', scenes[0])
    root_name = _s(root.get('name')).lower()
    result = []
    visited = set()
    while current is not None:
        label = _s(current.get('label'))
        if label in visited:
            break
        visited.add(label)
        if current.get('selects'):
            raise BranchRequired(f'脚本存在选项分支：{label}')
        result.append(current)
        nexts = current.get('nexts')
        if not nexts:
            break
        if isinstance(nexts, dict):
            nexts = [nexts]
        if len(nexts) > 1:
            raise BranchRequired(f'脚本存在多路条件跳转：{label}')
        nxt = nexts[0]
        if _s(nxt.get('eval')).strip():
            raise BranchRequired(f'脚本存在条件跳转：{label}')
        storage = _s(nxt.get('storage'))
        target = _s(nxt.get('target'))
        if storage and storage.lower() != root_name:
            break
        current = by_label.get(target)
        if current is None:
            break
    return result


def _number(value, default=0.0) -> float:
    try:
        return float(_s(value))
    except (TypeError, ValueError):
        return float(default)


def _fade(trans) -> float:
    return round(_number((trans or {}).get('time'), 0) / 1000.0, 4)


def _pairs(line):
    args = line[1:]
    return {_s(args[i]): args[i + 1] for i in range(0, len(args) - 1, 2)}


def _command(line) -> str:
    return _s(line[0]) if isinstance(line, list) and line and isinstance(line[0], (str,)) or (
        isinstance(line, list) and line and hasattr(line[0], 'value')) else ''


def _move(value):
    if isinstance(value, list) and value and isinstance(value[0], dict):
        item = value[0]
        if _s(item.get('handler')) == 'MoveAction':
            return item
    if isinstance(value, dict) and _s(value.get('handler')) == 'MoveAction':
        return value
    return None


class _SceneParser:
    def __init__(self, assets):
        self.assets = assets
        self.sc_w, self.sc_h = assets.screen_size()
        self.sx = 1280.0 / self.sc_w
        self.sy = 720.0 / self.sc_h
        self.anim_seq = 0

    def _resolve(self, name, exts, notes):
        name = _s(name)
        resolved = self.assets.resolve_asset(name, exts)
        if resolved is None:
            notes.append(f'缺少素材 {name}')
            return name
        return resolved

    @staticmethod
    def _file(info):
        redraw = info.get('redraw') or {}
        image = redraw.get('imageFile') or {}
        value = image.get('file')
        if isinstance(value, dict):
            return _s(value.get('storage'))
        return _s(value)

    def _new_state(self, data):
        objects = {}
        for item in data or ():
            if not isinstance(item, list) or len(item) < 3 or not isinstance(item[2], dict):
                continue
            info = deepcopy(item[2])
            info.setdefault('name', item[0])
            info.setdefault('class', item[1])
            objects[_s(item[0])] = info
        return objects

    @staticmethod
    def _merge_action(old, new):
        """envupdate 的 action 是增量，未出现的属性要继承。"""
        result = list(old or ())
        positions = {}
        for i, entry in enumerate(result):
            if isinstance(entry, list) and entry:
                positions[_s(entry[0])] = i
        for entry in new or ():
            if not isinstance(entry, list) or not entry:
                continue
            key = _s(entry[0])
            if key in positions:
                result[positions[key]] = entry
            else:
                positions[key] = len(result)
                result.append(entry)
        return result

    def _apply_visual(self, objects, item):
        if isinstance(item, list) and item:
            op = _s(item[0])
            if op == 'new' and len(item) >= 3:
                name = _s(item[1])
                objects[name] = {'name': item[1], 'class': item[2], 'showmode': 0}
                return
            if op in ('del', 'delete') and len(item) >= 2:
                objects.pop(_s(item[1]), None)
                return
        if not isinstance(item, dict):
            return
        name = _s(item.get('name'))
        if not name:
            return
        old = objects.get(name, {'name': name})
        merged = dict(old)
        for key, value in item.items():
            if key == 'action':
                merged[key] = self._merge_action(old.get(key), value)
            else:
                merged[key] = deepcopy(value)
        objects[name] = merged

    def _audio(self, item, sounds, notes):
        if not isinstance(item, dict):
            return None
        cls = _s(item.get('class'))
        name = _s(item.get('name'))
        replay = item.get('replay')
        if not isinstance(replay, dict):
            return None
        state = replay.get('state')
        filename = replay.get('filename')
        fade = _fade(item.get('trans'))
        if cls in ('bgm', 'nbgm'):
            if state == 1 and filename:
                return self._resolve(filename, _AUDIO_EXTS, notes), 0.0
            if state == 0 or filename is None:
                return '', fade
            return None
        if cls in ('se', 'hse', 'bgv'):
            if filename and state != 0:
                sounds.append(dict(slot=name, file=self._resolve(filename, _AUDIO_EXTS, notes)))
            elif state == 0 or (filename is None and state is not None):
                sounds.append(dict(slot=name, stop=fade))
            return None
        if cls in ('loopse', 'hloopse'):
            if state == 1 and filename:
                sounds.append(dict(slot=name, file=self._resolve(filename, _AUDIO_EXTS, notes)))
            elif state == 0 or (filename is None and state is not None):
                sounds.append(dict(slot=name, stop=fade))
        return None

    def _visual(self, name, info, notes):
        cls = _s(info.get('class'))
        if cls in _UI_CLASSES or name == 'face' or cls not in _VISUAL_CLASSES:
            return None
        redraw = info.get('redraw') or {}
        if redraw.get('disp') != 2 or int(_number(info.get('showmode'), 0)) in (0, 2):
            return None
        image = redraw.get('imageFile') or {}
        source = image.get('file')
        if source is None:
            return None
        if isinstance(source, dict):
            storage = _s(source.get('storage'))
            notes.append(f'未模拟动画素材 {storage}')
            return None
        source = _s(source)
        if source.lower().endswith('.amv'):
            notes.append(f'未模拟 AMV 动画 {source}')
            return None
        resolved = self.assets.resolve_asset(source, _IMAGE_EXTS)
        if resolved is not None:
            w, h = self.assets.image_size(resolved)
        elif source.lower() in ('black', 'white'):
            resolved = '__solid_black__' if source.lower() == 'black' else '__solid_white__'
            w, h = self.sc_w, self.sc_h
        else:
            notes.append(f'缺少素材 {source}')
            resolved = source
            w, h = self.sc_w, self.sc_h

        props = dict(xpos=0.0, ypos=0.0, zoomx=100.0, zoomy=100.0,
                     opacity=255.0, visvalue=100.0, rotate=0.0, order=0.0,
                     zpos=233.33333333333337 if cls == 'stage' else (-50.0 if cls == 'event' else 0.0))
        moves = []
        # 两遍扫描：先汇总静态属性，再按完整静态坐标计算 MoveAction 起止值。
        for entry in info.get('action') or ():
            if not isinstance(entry, list) or len(entry) < 2:
                continue
            key, value = _s(entry[0]), entry[1]
            move = _move(value)
            if move is not None:
                if key == 'zoom':
                    start_val = _number(move.get('start'), props['zoomx']) if move.get('start') is not None else props['zoomx']
                    target = _number(move.get('value'), 100)
                    moves.append(('zoom', start_val, target, move))
                    props['zoomx'] = props['zoomy'] = target
                elif key in props:
                    start_val = _number(move.get('start'), props[key]) if move.get('start') is not None else props[key]
                    target = _number(move.get('value'), props[key])
                    moves.append((key, start_val, target, move))
                    props[key] = target
                continue
            if isinstance(value, bool) or (not isinstance(value, (int, float, str)) and not hasattr(value, 'value')):
                continue
            if key == 'zoom':
                props['zoomx'] = props['zoomy'] = _number(value, 100)
            elif key in props:
                props[key] = _number(value, props[key])

        perspective = 100.0 / (props['zpos'] + 100.0) if (
            cls == 'character' and props['zpos'] != 0 and props['zpos'] > -100) else 1.0

        def geometry(values):
            zx = values['zoomx'] / 100.0 * self.sx * perspective
            zy = values['zoomy'] / 100.0 * self.sy * perspective
            x = round((self.sc_w / 2.0 + values['xpos']) * self.sx - w * zx / 2.0, 3)
            y = round((self.sc_h / 2.0 + values['ypos']) * self.sy - h * zy / 2.0, 3)
            return x, y, zx, zy

        def opacity(values):
            return max(0.0, min(1.0, values['opacity'] / 255.0 * values['visvalue'] / 100.0))

        x, y, zx, zy = geometry(props)
        layer = dict(slot=name, file=resolved, frames=[], x=x, y=y,
                     scale=[round(zx, 6), round(zy, 6)], opacity=round(opacity(props), 4),
                     position_source='script', anchor='topleft')
        if props['rotate']:
            layer['rotation'] = round(props['rotate'], 3)
        animations = []
        for key, start_val, target, move in moves:
            before = dict(props)
            current = dict(props)
            if key == 'zoom':
                before['zoomx'] = before['zoomy'] = start_val
                current['zoomx'] = current['zoomy'] = target
            else:
                before[key] = start_val
                current[key] = target
            self.anim_seq += 1
            accel = move.get('accel')
            try:
                accel = int(accel)
            except (TypeError, ValueError):
                accel = _s(accel)
            anim = dict(id=f'm{self.anim_seq}', duration=round(_number(move.get('time'), 0) / 1000.0, 4),
                        ease=_EASE.get(accel, 'linear'))
            if key in ('xpos', 'ypos'):
                x0, y0, _zx0, _zy0 = geometry(before)
                x1, y1, _zx1, _zy1 = geometry(current)
                anim.update(prop='pos', **{'from': [x0, y0]}, to=[x1, y1])
            elif key in ('zoom', 'zoomx', 'zoomy'):
                _x0, _y0, zx0, zy0 = geometry(before)
                _x1, _y1, zx1, zy1 = geometry(current)
                anim.update(prop='scale', **{'from': [round(zx0, 6), round(zy0, 6)]},
                            to=[round(zx1, 6), round(zy1, 6)])
            elif key in ('opacity', 'visvalue'):
                anim.update(prop='opacity', **{'from': round(opacity(before), 4)}, to=round(opacity(current), 4))
            else:
                self.anim_seq -= 1
                continue
            animations.append(anim)
        if animations:
            layer['animations'] = animations
        return layer

    def _snapshot(self, objects, music_fade=0.0):
        layers, notes = [], []
        music = ''
        for name, info in objects.items():
            cls = _s(info.get('class'))
            if cls in ('bgm', 'nbgm'):
                replay = info.get('replay') or {}
                if replay.get('state') == 1 and replay.get('filename'):
                    music = self._resolve(replay['filename'], _AUDIO_EXTS, notes)
                continue
            layer = self._visual(name, info, notes)
            if layer is not None:
                layers.append(layer)

        def zpos(layer):
            info = objects[layer['slot']]
            cls = _s(info.get('class'))
            value = 233.33333333333337 if cls == 'stage' else (-50.0 if cls == 'event' else 0.0)
            order = 0.0
            for entry in info.get('action') or ():
                if not isinstance(entry, list) or len(entry) < 2:
                    continue
                key, raw = _s(entry[0]), entry[1]
                move = _move(raw)
                raw = move.get('value') if move else raw
                if key == 'zpos':
                    value = _number(raw, value)
                elif key == 'order':
                    order = _number(raw, 0)
            return value, order

        layers.sort(key=lambda layer: (-zpos(layer)[0], zpos(layer)[1], layer['slot']))
        return layers, music, music_fade, notes

    @staticmethod
    def _dialogue(row, assets, notes):
        speaker = _s(row[0]) if row else ''
        pages = row[1] if len(row) > 1 and isinstance(row[1], list) else []
        texts, voices = [], []
        for page in pages:
            if not isinstance(page, list):
                continue
            if page and _s(page[0]):
                speaker = _s(page[0])
            if len(page) > 1:
                texts.append(clean(page[1]))
            for attr in page[3:]:
                if isinstance(attr, dict) and attr.get('voice'):
                    voices.append(attr['voice'])
        attrs = row[2] if len(row) > 2 and isinstance(row[2], list) else []
        for attr in attrs:
            if isinstance(attr, dict) and attr.get('voice'):
                voices.append(attr['voice'])
        resolved = [assets.resolve_asset(_s(voice), _AUDIO_EXTS) or _s(voice) for voice in voices]
        for original, actual in zip(voices, resolved):
            if actual == _s(original):
                notes.append(f'缺少素材 {_s(original)}')
        return speaker, '\n'.join(texts), resolved

    def parse(self, scenes):
        cuts = []
        objects = {}
        for scene in scenes:
            texts = scene.get('texts') or []
            lines = scene.get('lines') or []
            starts = [i for i, line in enumerate(lines) if isinstance(line, int) and not isinstance(line, bool)]
            for pos, begin in enumerate(starts):
                k = lines[begin]
                if not 1 <= k <= len(texts):
                    raise ValueError(f'对白索引 {k} 越界：{_s(scene.get("label"))}')
                # 独立整数结束当前对白；envupdate 位于该整数之前。
                command_begin = starts[pos - 1] + 1 if pos else 0
                text_row = texts[k - 1]
                if not isinstance(text_row, list) or len(text_row) < 3:
                    raise ValueError(f'不支持的对白布局：{_s(scene.get("label"))} 第 {k - 1} 行')
                notes, sounds, stages = [], [], []
                music_fade = 0.0
                for line in lines[command_begin:begin]:
                    cmd = _command(line)
                    if cmd == 'envupdate':
                        args = _pairs(line)
                        old_bg = self._file(objects.get('bg', {}))
                        updates = args.get('update') or []
                        for item in updates:
                            audio_item = item
                            if isinstance(item, dict) and item.get('name') is not None:
                                # 增量更新通常省略 class，从现有对象补齐音频类型。
                                audio_item = dict(objects.get(_s(item['name']), {}), **item)
                            audio = self._audio(audio_item, sounds, notes)
                            if audio is not None:
                                _music, music_fade = audio
                            self._apply_visual(objects, item)
                        trans = args.get('trans')
                        if not isinstance(trans, dict):
                            for item in updates:
                                if isinstance(item, dict) and isinstance(item.get('trans'), dict):
                                    cls_i = _s(item.get('class') or objects.get(_s(item.get('name')), {}).get('class'))
                                    if cls_i not in ('bgm', 'nbgm', 'se', 'hse', 'bgv', 'loopse', 'hloopse', 'msgwin'):
                                        trans = item['trans']
                                        break
                        if isinstance(trans, dict):
                            method = _s(trans.get('method'))
                            if method not in ('', 'crossfade', 'universal'):
                                notes.append(f'未模拟转场方式 {method}')
                        waited = 'wait' in args
                        dissolve = _fade(trans)
                        if waited and trans is None and old_bg != self._file(objects.get('bg', {})):
                            dissolve = 0.5
                        if waited:
                            layers, music, stage_fade, stage_notes = self._snapshot(objects, music_fade)
                            stages.append(dict(layers=layers, dissolve=dissolve, hold=0.0, music=music,
                                               music_fade=stage_fade, sound_count=len(sounds)))
                            notes.extend(stage_notes)
                    elif cmd == 'wait':
                        args = _pairs(line)
                        seconds = _number(args.get('time'), 0) / 1000.0
                        if stages and 0 < seconds <= 600:
                            stages[-1]['hold'] = round(stages[-1]['hold'] + seconds, 4)
                cmd_data = text_row[4].get('data') if len(text_row) > 4 and isinstance(text_row[4], dict) else None
                if cmd_data:
                    objects = self._new_state(cmd_data)
                layers, music, music_fade, final_notes = self._snapshot(objects, music_fade)
                notes.extend(final_notes)
                speaker, text, voices = self._dialogue(text_row, self.assets, notes)
                cut = dict(row=len(cuts), speaker=speaker, text=text, voices=voices, music=music,
                           music_fade=music_fade, sounds=sounds, layers=layers, dissolve=0.0, pause=0.32)
                if stages:
                    last = stages[-1]
                    cut['dissolve'] = last['dissolve']
                    if last['hold']:
                        cut['hold'] = last['hold']
                    cut['landing'] = {key: last[key] for key in ('music', 'music_fade', 'sound_count')}
                    if len(stages) > 1:
                        cut['intro'] = stages[:-1]
                if not layers:
                    cut['black'] = True
                    notes.append('本脚本内未设置画面，可能需要前一场景的入场状态')
                cut['notes'] = sorted(set(notes))
                cuts.append(cut)
        return cuts


def plan(assets, script, lang, start, end) -> 'Project':
    if lang not in ('zh-CN', 'zh-TW', 'en'):
        raise ValueError(f'KiriKiri 不支持语言 {lang!r}，仅支持 zh-CN、zh-TW 和 en')
    raw, actual_lang, text_source = assets.read_script(script, lang)
    root = SignedPsbFile(raw).root
    cuts = _SceneParser(assets).parse(linear_scenes(root))
    if end is None:
        end = len(cuts) - 1
    if not 0 <= start <= end < len(cuts):
        raise ValueError(f'选段越界：{script} 共 {len(cuts)} 行，从 0 编号')
    history = preroll(cuts, start)
    return dict(profile=PROFILE, script=_s(root['name']), lang=actual_lang, text_source=text_source,
                rows=len(cuts), cps=6 if actual_lang in ('zh-CN', 'zh-TW') else 15,
                gain=dict(voice=1, music=0.22, se=0.45), cuts=cuts[start:end + 1],
                **({'preroll': history} if history else {}))
