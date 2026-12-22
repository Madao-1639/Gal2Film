from math import isfinite
from typing import TYPE_CHECKING

from .config import PROFILE
from .ws2 import clean, decode_script, translations

if TYPE_CHECKING:
    from gal2film.film.project import Project


def scenes(stream, lines=None):
    layers = {}
    speaker = music = ''
    voice_prefix = False
    voices, sounds, notes = [], [], []
    dissolve = stop = 0
    cuts = []
    ended = False
    for offset, op, a in stream:
        if ended and op == 0x14:
            raise ValueError('脚本转移后仍有对白，拒绝拼接不可达内容')
        if op == 7:
            ended = True
        elif op in (0x33, 0x34):
            key = a[0].lower()
            layers[key] = dict(slot=key, file=a[1], frames=[], x=0, y=0, position_source='fallback',
                               scale=[1, 1], opacity=1)
        elif op == 0x37:
            key = a[0].lower()
            for slot in list(layers):
                if key == '*' or slot == key or (key in ('st', 'bg') and slot.startswith(key)):
                    del layers[slot]
        elif op in (0x39, 0x46):
            layer = layers.get(a[0].lower())
            if not layer:
                notes.append(f'未绑定图层 {a[0]} @0x{offset:x}')
            elif op == 0x39:
                layer['frames'] = a[3]
            else:
                _, mode, mask, x, y, u, v = a
                if (mode, mask) == (0, 0):
                    if isfinite(x) and isfinite(y):
                        layer.update(x=x, y=y, position_source='script')
                    else:
                        notes.append(f'非有限坐标 {a[0]} @0x{offset:x}')
                elif (mode, mask) == (2, 0):
                    layer['scale'] = [x, y]
                elif (mode, mask) == (6, 0) and (x, y, u) == (1, 1, 1):
                    layer['opacity'] = v
                elif (mode, mask) != (6, 240):
                    notes.append(f'未模拟变换 {mode}/{mask} @0x{offset:x}')
        elif op == 0x65:
            if dissolve:
                notes.append('多次转场仅保留最终画面')
            dissolve = round(a[2], 3)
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
            cuts.append(dict(row=row, offset=offset, speaker=speaker, text=text,
                             voices=voices, music=music, music_fade=stop, sounds=sounds,
                             layers=[dict(layers[k]) for k in sorted(layers)],
                             dissolve=dissolve, pause=0.32, notes=sorted(set(notes))))
            voices, sounds, notes = [], [], []
            speaker = ''
            dissolve = stop = 0
        elif op == 4 and a[0].upper() not in ('LAYER_ORDER', 'CG_ACHIEVEMENT'):
            notes.append(f'未执行子脚本 {a[0]}')
        elif op not in (0, 4, 9, 11, 0x16, 0x3e, 0x64, 0xf0):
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
    stream = decode_script(archives.read(script + '.ws2'))
    cuts = scenes(stream, lines)
    if end is None:
        end = len(cuts) - 1
    if not 0 <= start <= end < len(cuts):
        raise ValueError(f'选段越界：{script} 共 {len(cuts)} 行，从 0 编号')
    return dict(profile=PROFILE, script=script, lang=lang, rows=len(cuts),
                text_source='lng' if lines is not None else 'ws2',
                cps=6 if lang == 'zh-CN' else 15, gain=dict(voice=1, music=0.22, se=0.45),
                cuts=cuts[start:end + 1])
