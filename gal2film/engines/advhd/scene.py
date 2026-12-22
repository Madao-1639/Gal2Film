from copy import deepcopy
from math import isfinite
from typing import TYPE_CHECKING

from ...film.motion import preroll
from .config import PROFILE
from .ws2 import clean, decode_script, layer_order, translations

if TYPE_CHECKING:
    from gal2film.film.project import Project

DEFAULT_LAYER_ORDER = (
    'ev', 'bg01', 'bg02', *(f'st{i:02d}' for i in range(1, 13)),
    'movie', 'text01', 'text02', 'text03',
)
_EASE = {0: 'linear', 1: 'in', 2: 'out', 3: 'in_out'}


def _resolve_mask(mask, values, fvars):
    bits = (0x80, 0x40, 0x20, 0x10, 0x08, 0x04)
    out = []
    for bit, value in zip(bits, values):
        if mask & bit:
            idx = int(value) if isfinite(value) else -1
            out.append(fvars.get(idx, 1.0 if idx in (10, 11, 12, 13) else 0.0))
        else:
            out.append(value)
    return out


def _clamp01(value):
    return max(0.0, min(1.0, value))


def _set_anim(anims, entry):
    anims[:] = [item for item in anims if item['prop'] != entry['prop']]
    anims.append(entry)


def _animation(layer, prop, steps, count, aid):
    key = ('opacity', 'pos', 'scale', 'rotation')[prop]
    value = ([layer['x'], layer['y']] if key == 'pos' else layer.get(key, 0))
    segments = []
    for ease, vals, duration, delay, rep in steps:
        start = value
        if key == 'pos':
            value = [start[i] + vals[i] for i in (0, 1)]
        elif key == 'scale':
            value = [max(.001, start[i] + vals[i]) for i in (0, 1)]
        elif key == 'opacity':
            value = _clamp01(start + vals[3])
        else:
            value = start + vals[2]
        segments.append({'from': start, 'to': value, 'duration': duration, 'delay': delay, 'ease': ease})
    entry = dict(segments[0], id=aid, prop=key)
    if len(segments) > 1:
        entry.update(segments=segments, to=value,
                     duration=round(sum(s['duration'] + s['delay'] for s in segments), 6), delay=0)
    if count or any(step[-1] for step in steps):
        entry['repeat'] = max(count, *(step[-1] for step in steps))
    return entry


def _commit_endpoint(layer, entry):
    value = entry['to']
    if entry['prop'] == 'pos':
        layer.update(x=value[0], y=value[1], position_source='script')
    elif entry['prop'] == 'rotation' and not value:
        layer.pop('rotation', None)
    else:
        layer[entry['prop']] = value


def scenes(stream, lines=None, order=DEFAULT_LAYER_ORDER):
    rank = {slot.lower(): idx for idx, slot in enumerate(order)}
    layers = {}
    fvars = {}
    pending = {}
    active_anims = {}
    sync_anims = {}
    anim_seq = 0
    quake = None
    sync_quake = False
    speaker = music = ''
    voice_prefix = False
    voices, sounds, notes = [], [], []
    dissolve = stop = 0
    cuts = []
    ended = False
    stages = []
    timer = None
    mask_file = ''
    bound_in_cut = set()

    def snapshot():
        ordered = sorted(layers, key=lambda k: (rank.get(k, len(rank)), k))
        out_layers = []
        for k in ordered:
            item = dict(layers[k])
            anims = list(sync_anims.get(k, [])) + [
                it for it in active_anims.get(k, [])
                if it['prop'] not in {s['prop'] for s in sync_anims.get(k, [])}
            ]
            if anims:
                item['animations'] = deepcopy(anims)
            if item['scale'] != [1, 1] or any(it['prop'] == 'scale' for it in anims):
                item['anchor'] = 'center'
            out_layers.append(item)
        return out_layers

    for offset, op, a in stream:
        if timer is not None:
            name, seconds = timer
            timer = None
            if op == 0x12 and a[0] == name and a[1] in (1, 2) and a[2] == '':
                stages[-1]['hold'] = round(stages[-1]['hold'] + seconds, 4)
                continue
            notes.append('未模拟非相邻计时器 0x11')
        if ended and op == 0x14:
            raise ValueError('脚本转移后仍有对白，拒绝拼接不可达内容')
        if op == 7:
            ended = True
        elif op == 0x09:
            mode, var_id, val = a
            rhs = fvars.get(int(val), 0.0) if (mode & 0x80) and isfinite(val) else val
            kind = mode & 0x7f
            cur = fvars.get(var_id, 0.0)
            if kind == 0:
                fvars[var_id] = rhs
            elif kind == 1:
                fvars[var_id] = cur + rhs
            elif kind == 2:
                fvars[var_id] = cur - rhs
            elif kind == 3:
                fvars[var_id] = cur * rhs
            elif kind == 4 and rhs:
                fvars[var_id] = cur / rhs
        elif op in (0x33, 0x34, 0x35):
            key = a[0].lower()
            entry = dict(slot=key, file=a[1], frames=[], x=0, y=0, position_source='fallback',
                         scale=[1, 1], opacity=1 if a[2] else 0)
            if op in (0x33, 0x34):
                if a[3] == 4:
                    entry['filter'] = 'sepia'
                elif a[3] == 6:
                    entry['blend'] = 'add'
            if op == 0x35:
                entry['movie_id'] = f'm{offset}'
            layers[key] = entry
            bound_in_cut.add(key)
            active_anims.pop(key, None)
            sync_anims.pop(key, None)
            for pkey in [k for k in pending if k[0] == key]:
                del pending[pkey]
        elif op == 0x37:
            key = a[0].lower()
            for slot in list(layers):
                if key == '*' or slot == key or (key in ('st', 'bg') and slot.startswith(key)):
                    del layers[slot]
                    active_anims.pop(slot, None)
                    sync_anims.pop(slot, None)
                    for pkey in [k for k in pending if k[0] == slot]:
                        del pending[pkey]
        elif op == 0x45:
            slot, mode, f0, f1, f2, f3 = a
            layer = layers.get(slot.lower())
            if not layer:
                notes.append(f'未绑定图层 {slot} @0x{offset:x}')
            else:
                if mode == 0:
                    cur = (float(layer['x']), float(layer['y']), 0.0, 0.0)
                elif mode == 1:
                    cur = (0.0, 0.0, float(layer.get('rotation', 0.0)), 0.0)
                elif mode == 2:
                    cur = (float(layer['scale'][0]), float(layer['scale'][1]), 0.0, 0.0)
                elif mode == 6:
                    cur = (1.0, 1.0, 1.0, float(layer['opacity']))
                else:
                    cur = None
                if cur is not None:
                    for idx, val in zip((f0, f1, f2, f3), cur):
                        if isfinite(idx) and int(idx) >= 0:
                            fvars[int(idx)] = val
        elif op in (0x39, 0x46):
            layer = layers.get(a[0].lower())
            if not layer:
                notes.append(f'未绑定图层 {a[0]} @0x{offset:x}')
            elif op == 0x39:
                layer['frames'] = a[3]
            else:
                slot_k = a[0].lower()
                _, mode, mask, x, y, u, v = a
                rx, ry, ru, rv = _resolve_mask(mask, (x, y, u, v), fvars)
                if mode == 0:
                    if isfinite(rx) and isfinite(ry):
                        layer.update(x=rx, y=ry, position_source='script')
                        if slot_k in active_anims:
                            active_anims[slot_k] = [it for it in active_anims[slot_k] if it['prop'] != 'pos']
                    else:
                        notes.append(f'非有限坐标 {a[0]} @0x{offset:x}')
                elif mode == 1:
                    if isfinite(ru):
                        if ru:
                            layer['rotation'] = ru
                        else:
                            layer.pop('rotation', None)
                        if slot_k in active_anims:
                            active_anims[slot_k] = [it for it in active_anims[slot_k] if it['prop'] != 'rotation']
                elif mode == 2:
                    if isfinite(rx) and isfinite(ry):
                        layer['scale'] = [rx, ry]
                        if slot_k in active_anims:
                            active_anims[slot_k] = [it for it in active_anims[slot_k] if it['prop'] != 'scale']
                elif mode == 6:
                    if isfinite(rv) and (rx, ry, ru) == (1.0, 1.0, 1.0):
                        layer['opacity'] = _clamp01(rv)
                        if slot_k in active_anims:
                            active_anims[slot_k] = [it for it in active_anims[slot_k] if it['prop'] != 'opacity']
                    elif (mode, mask) != (6, 240):
                        notes.append(f'未模拟变换 {mode}/{mask} @0x{offset:x}')
                else:
                    notes.append(f'未模拟变换 {mode}/{mask} @0x{offset:x}')
        elif op == 0x47:
            slot, name, prop, ease, mask, f0, f1, f2, f3, duration, rep, delay = a
            slot_k = slot.lower()
            *vals, duration, delay = _resolve_mask(mask, (f0, f1, f2, f3, duration, delay), fvars)
            if all(isfinite(v) for v in (*vals, duration, delay)) and duration >= 0 and delay >= 0:
                pending.setdefault((slot_k, name.lower()), []).append(
                    (prop, _EASE.get(ease, 'linear'), vals, round(duration, 4), round(delay, 4), rep)
                )
        elif op == 0x48:
            slot, name, count, flag1, _flag2, _extra = a
            slot_k = slot.lower()
            items = pending.pop((slot_k, name.lower()), [])
            layer = layers.get(slot_k)
            if layer and items:
                is_sync = flag1 == 2
                bucket = sync_anims.setdefault(slot_k, []) if is_sync else active_anims.setdefault(slot_k, [])
                # 不同属性并行；同一次启动中同属性的增量按脚本顺序累积。
                groups = {}
                for prop, ease, vals, duration, delay, rep in items:
                    if prop not in (0, 1, 2, 3):
                        notes.append(f'未模拟动画属性 {prop} @0x{offset:x}')
                        continue
                    groups.setdefault(prop, []).append((ease, vals, duration, delay, rep))
                for prop, steps in groups.items():
                    anim_seq += 1
                    entry = _animation(layer, prop, steps, count, f'a{anim_seq}')
                    _set_anim(bucket, entry)
                    if is_sync:
                        _commit_endpoint(layer, entry)
                        active_anims[slot_k] = [it for it in active_anims.get(slot_k, [])
                                                if it['prop'] != entry['prop']]
        elif op == 0x66:
            mask_file = a[0]
        elif op == 0x65:
            dissolve = round(a[2], 3)
            # 等待型转场定义独立的画面边界；异步转场不应无条件串行累加。
            stage = dict(layers=snapshot(), dissolve=dissolve, hold=0, music=music,
                         music_fade=stop, sound_count=len(sounds), wait=bool(a[4]) and not a[5])
            if quake:
                stage['quake'] = dict(quake)
            if a[0]:
                effect = f' / {mask_file}' if mask_file else ''
                notes.append(f'转场 {a[0]}{effect} 暂按溶接 @0x{offset:x}')
            stages.append(stage)
            mask_file = ''
        elif op == 0x11 and stages and stages[-1]['wait'] and a[1] == 0 and 0 < a[2] <= 600:
            timer = (a[0], a[2])
        elif op == 0x67:
            _b0, _b1, count, period, ax, ay, _f3, _f4, _b2 = a
            if isfinite(period) and period > 0 and isfinite(ax) and isfinite(ay):
                quake = {'id': f'q{offset}', 'ax': round(ax, 3), 'ay': round(ay, 3),
                         'period': round(period, 4), 'count': int(count)}
                sync_quake = count != 65535
        elif op == 0x68:
            quake = None
            sync_quake = False
        elif op == 0x1e:
            music = a[1]
        elif op == 0x1f:
            music, stop = '', round(a[1], 3)
        elif op == 0x2e:
            voice_prefix = True
        elif op == 0x28:
            if voice_prefix or a[0].lower().startswith('char') or a[2][13] == 101:
                voices.append(a[1])
            else:
                sounds.append(dict(slot=a[0], file=a[1]))
            voice_prefix = False
        elif op == 0x29:
            sounds.append(dict(slot=a[0], stop=round(a[1], 3)))
        elif op == 0x15:
            speaker = a[0].removeprefix('%LC')
        elif op == 0x14:
            row = len(cuts)
            if a[0] != row or (lines is not None and row >= len(lines)):
                raise ValueError(f'0x{offset:x} 对白槽与行号 {row} 不对应')
            text = clean(lines[row] if lines is not None else a[2])
            if not layers:
                notes.append('本脚本内未设置画面，可能需要前一场景的入场状态')
            for slot, layer in layers.items():
                if layer['position_source'] == 'fallback' and (
                        slot.startswith('st') or layer['file'].upper().startswith('ST_')):
                    notes.append(f'立绘 {slot} 缺少有效定位，回退到 (0, 0)')
            out_layers = snapshot()
            cut = dict(row=row, offset=offset, speaker=speaker, text=text,
                       voices=voices, music=music, music_fade=stop, sounds=sounds,
                       layers=out_layers,
                       dissolve=dissolve, pause=0.32)
            if quake is not None:
                cut['quake'] = dict(quake)
            if stages:
                intro = []
                sync_ids = {item['id'] for items in sync_anims.values() for item in items}
                consumed_sync = set()
                consumed_quake = None
                for stage in stages[:-1]:
                    if not stage.pop('wait'):
                        if stage['dissolve']:
                            notes.append('未单独排程非等待型中间转场')
                        continue
                    if not stage['layers']:
                        notes.append('中间转场缺少画面，未单独排程')
                        continue
                    if stage['dissolve'] or stage['hold']:
                        for item in stage['layers']:
                            anims = item.get('animations')
                            if anims:
                                kept = [it for it in anims if it['id'] not in consumed_sync]
                                if kept:
                                    item['animations'] = kept
                                else:
                                    item.pop('animations', None)
                                consumed_sync.update(it['id'] for it in kept if it['id'] in sync_ids)
                        if 'quake' in stage:
                            qid = stage['quake']['id']
                            if qid == consumed_quake:
                                stage.pop('quake', None)
                            elif sync_quake and quake is not None and qid == quake['id']:
                                consumed_quake = qid
                        intro.append(stage)
                if intro:
                    if consumed_sync:
                        for item in cut['layers']:
                            anims = item.get('animations')
                            if anims:
                                kept = [it for it in anims if it['id'] not in consumed_sync]
                                if kept:
                                    item['animations'] = kept
                                else:
                                    item.pop('animations', None)
                    if consumed_quake and cut.get('quake', {}).get('id') == consumed_quake:
                        cut.pop('quake', None)
                    cut['intro'] = intro
                    last = stages[-1]
                    if last['wait']:
                        cut['landing'] = {k: last[k] for k in ('music', 'music_fade', 'sound_count')}
                if stages[-1]['hold']:
                    cut['hold'] = stages[-1]['hold']
                stages.clear()
            if mask_file:
                notes.append(f'未配对的转场素材 {mask_file}')
                mask_file = ''
            for idx, item in enumerate(cut['layers']):
                if (idx and item['file'].upper() == 'BG00_02S.PNG' and item['opacity'] == 1
                        and item['slot'].startswith('st') and (item['x'], item['y']) == (0, 0)
                        and not any(a['prop'] == 'opacity' for a in item.get('animations', ()))
                        and any(low['slot'] in bound_in_cut for low in cut['layers'][:idx])):
                    notes.append(f"上层白幕 {item['slot']}（原脚本未清槽）可能遮挡下层新画面")
            cut['notes'] = sorted(set(notes))
            cuts.append(cut)
            sync_anims.clear()
            bound_in_cut.clear()
            if sync_quake:
                quake = None
                sync_quake = False
            voices, sounds, notes = [], [], []
            speaker = ''
            dissolve = stop = 0
        elif op == 4 and a[0].upper() not in ('LAYER_ORDER', 'CG_ACHIEVEMENT'):
            notes.append(f'未执行子脚本 {a[0]}')
        elif op not in (0, 4, 9, 11, 0x16, 0x3a, 0x3e, 0x57, 0x64, 0xf0):
            notes.append(f'未模拟 0x{op:02x}')
    if lines is not None and len(lines) != len(cuts):
        raise ValueError('官中与 WS2 行数不匹配，请检查游戏版本')
    return cuts


def plan(archives, script, lang, start, end) -> 'Project':
    if lang not in ('zh-CN', 'en'):
        raise ValueError(f'AdvHD 不支持语言 {lang!r}，仅支持 zh-CN 和 en')
    member = script.lower() + '.lng'
    if lang == 'zh-CN' and member in archives.index:
        lines = translations(archives.read(member))
    else:
        lang = 'en'
        lines = None
    order = layer_order(archives.read('layer_order.ws2')) if 'layer_order.ws2' in archives.index else DEFAULT_LAYER_ORDER
    stream = decode_script(archives.read(script + '.ws2'))
    cuts = scenes(stream, lines, order=order)
    if end is None:
        end = len(cuts) - 1
    if not 0 <= start <= end < len(cuts):
        raise ValueError(f'选段越界：{script} 共 {len(cuts)} 行，从 0 编号')
    history = preroll(cuts, start)
    return dict(profile=PROFILE, script=script, lang=lang, rows=len(cuts),
                text_source='lng' if lines is not None else 'ws2',
                cps=6 if lang == 'zh-CN' else 15, gain=dict(voice=1, music=0.22, se=0.45),
                cuts=cuts[start:end + 1], **({'preroll': history} if history else {}))
