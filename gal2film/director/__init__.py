"""将 JSON 导演配方编译为独立镜头表。"""
from copy import deepcopy

from ..film.camera import check_scene_slots, validate_camera, validate_scene
from ..film.common import FPS, number
from ..film.monologue import is_monologue
from ..film.project import Project
from ..film.sound import validate_sound

_FRAMING = {'camera', 'scene', 'zoom'}
_COMMON = _FRAMING | {'pause', 'dissolve', 'music_fade', 'duration', 'voice_offset', 'subtitle_offset'}
_EDIT = _COMMON | {'shots', 'row', 'text', 'visual_row', 'sounds', 'music'}


def _object(value, keys, path):
    if not isinstance(value, dict):
        raise ValueError(f'{path} 必须是对象')
    for key in value:
        if key not in keys:
            raise ValueError(f'{path} 未知键：{key}')
    return value


def _array(value, path):
    if not isinstance(value, list):
        raise ValueError(f'{path} 必须是数组')
    return value


def _row(value):
    if type(value) is not int or value < 0:
        raise ValueError(f'非法 row：{value!r}')
    return value


def _numeric(value, minimum=0, maximum=600):
    if isinstance(value, bool):
        raise ValueError('数字不能是布尔值')
    number(value, minimum, maximum)


def _sounds(events):
    for event in _array(events, 'sounds'):
        _object(event, {'slot', 'file', 'stop', 'offset'}, 'sounds')
        for key in ('slot', 'file') if 'file' in event else ('slot',):
            if not isinstance(event.get(key), str) or not event[key].strip():
                raise ValueError(f'sounds.{key} 必须是非空字符串')
        if 'file' not in event and 'stop' not in event:
            raise ValueError('sounds 需要 file 或 stop')
        if event['slot'] == '*' and 'file' in event:
            raise ValueError('槽 * 只能停止')
        if 'stop' in event:
            _numeric(event['stop'])
        if 'offset' in event:
            _numeric(event['offset'], -600)


def _resolve(value, cameras):
    if isinstance(value, str):
        if value not in cameras:
            raise ValueError(f'未知 camera：{value!r}')
        return cameras[value]
    return value


def _framing(values, cameras):
    if len(_FRAMING.intersection(values)) > 1:
        raise ValueError('camera、scene 与 zoom 互斥')
    if 'camera' in values:
        return {'camera': validate_camera(_resolve(values['camera'], cameras))}
    if 'scene' in values:
        scene = dict(_object(values['scene'], {'camera', 'focus', 'layers'}, 'scene'))
        scene['camera'] = _resolve(scene.get('camera'), cameras)
        return {'scene': validate_scene(scene)}
    return {}


def _apply(cut, values):
    if _FRAMING.intersection(values):
        for field in _FRAMING:
            cut.pop(field, None)
    cut.update(deepcopy(values))


def _shots(items, cut, source, cameras):
    if not _array(items, 'shots'):
        raise ValueError('shots 不能为空')
    result = []
    for i, item in enumerate(items):
        path = f'shots[{i}]'
        _object(item, {'at', 'visual_row', 'slots', 'camera', 'scene', 'dissolve'}, path)
        at = item.get('at')
        _numeric(at, 0, 1)
        if at == 1 or (not i and at != 0) or (i and at <= result[-1]['at']):
            raise ValueError(f'{path}.at 必须从 0 开始严格递增且小于 1')
        row = _row(item.get('visual_row', cut.get('visual_row', cut['row'])))
        if row not in source:
            raise ValueError(f'{path}.visual_row 未知源行：{row}')
        visual = source[row] if 'visual_row' in item else cut
        layers = _array(visual.get('layers'), f'{path}.layers')
        if 'slots' in item:
            slots = _array(item['slots'], f'{path}.slots')
            if not slots or any(not isinstance(s, str) or not s.strip() for s in slots):
                raise ValueError(f'{path}.slots 需要非空槽名列表')
            wanted = set(slots)
            if len(wanted) != len(slots) or wanted.difference(layer.get('slot') for layer in layers):
                raise ValueError(f'{path}.slots 未知或重复槽')
            layers = [layer for layer in layers if layer.get('slot') in wanted]
        shot = {'at': at, 'visual_row': row, 'layers': deepcopy(layers), 'black': bool(visual.get('black'))}
        if 'quake' in visual:
            shot['quake'] = deepcopy(visual['quake'])
        shot.update(deepcopy(_framing(item, cameras)))
        if 'dissolve' in item:
            if not i:
                raise ValueError('shots 首段不能指定 dissolve')
            _numeric(item['dissolve'])
            shot['dissolve'] = item['dissolve']
        result.append(shot)
    return result


def _validate(values, source, cameras, *, edit=False):
    _object(values, _EDIT if edit else _COMMON, 'edits' if edit else 'set')
    values = dict(values)
    values.update(_framing(values, cameras))
    for key, value in values.items():
        if key in ('row', 'visual_row'):
            if _row(value) not in source:
                raise ValueError(f'{key} 未知源行：{value}')
        elif key in ('text', 'music'):
            if not isinstance(value, str):
                raise ValueError(f'{key} 必须是字符串')
        elif key == 'sounds':
            _sounds(value)
        elif key in ('camera', 'scene', 'shots'):
            continue
        elif key == 'zoom':
            if len(_array(value, key)) != 2:
                raise ValueError('zoom 需要起止两个值')
            for scale in value:
                _numeric(scale, 1, 3)
        elif key.endswith('_offset'):
            _numeric(value, -600)
        else:
            _numeric(value, 1 / FPS if key == 'duration' else 0)
    return values


def direct(project: Project, recipe: dict) -> Project:
    """按原行号选片，依次应用规则和逐行覆盖；所有引用均指向原表。"""
    if not isinstance(project, dict) or 'director_version' in project:
        raise ValueError('无效镜头表或已编译导演配方')
    _object(recipe, {'version', 'order', 'gain', 'rules', 'edits', 'cameras', 'join_camera', 'sound'}, 'recipe')
    if type(recipe.get('version')) is not int or recipe['version'] != 1:
        raise ValueError('version 必须是整数 1')
    cameras = recipe.get('cameras', {})
    if not isinstance(cameras, dict):
        raise ValueError('cameras 必须是对象')
    for name, camera in cameras.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError('cameras 名称必须是非空字符串')
        # 命名机位可在两个空间复用，画布范围在引用处校验。
        validate_camera(camera, scene=True)
    source = {}
    for cut in _array(project.get('cuts'), 'cuts'):
        if not isinstance(cut, dict):
            raise ValueError('cut 必须是对象')
        row = _row(cut.get('row'))
        if row in source:
            raise ValueError(f'重复源行：{row}')
        source[row] = cut

    selected = {}
    for row in _array(recipe.get('order', list(source)), 'order'):
        if _row(row) not in source or row in selected:
            raise ValueError(f'order 未知或重复行：{row}')
        selected[row] = deepcopy(source[row])
    if not selected:
        raise ValueError('order 不能为空')

    result = deepcopy({k: v for k, v in project.items() if k != 'cuts'})
    result['director_version'] = 1
    if 'sound' in recipe:
        validate_sound(recipe['sound'])
        result['sound'] = deepcopy(recipe['sound'])
    if 'join_camera' in recipe:
        if not isinstance(recipe['join_camera'], bool):
            raise ValueError('join_camera 必须是布尔值')
        result['join_camera'] = recipe['join_camera']
    result['cuts'] = list(selected.values())
    gain = _object(recipe.get('gain', {}), {'voice', 'music', 'se'}, 'gain')
    for key, value in gain.items():
        _numeric(value, 0, 4)
        result.setdefault('gain', {})[key] = value

    for rule in _array(recipe.get('rules', []), 'rules'):
        _object(rule, {'match', 'set'}, 'rules')
        match = rule.get('match')
        if match not in ('all', 'dialogue', 'monologue', 'voiced'):
            raise ValueError(f'未知 match：{match!r}')
        values = rule.get('set')
        values = _validate(values, source, cameras)
        for row, cut in selected.items():
            original = source[row]
            if match == 'voiced' and not original.get('voices'):
                continue
            if match == 'dialogue' and not (original.get('text', '').strip() or original.get('voices')):
                continue
            if match in ('dialogue', 'monologue') and is_monologue(original) != (match == 'monologue'):
                continue
            _apply(cut, values)

    edited = set()
    for edit in _array(recipe.get('edits', []), 'edits'):
        edit = _validate(edit, source, cameras, edit=True)
        row = _row(edit.get('row'))
        if row not in selected or row in edited:
            raise ValueError(f'edits 未选中或重复行：{row}')
        edited.add(row)
        cut = selected[row]
        shots = _array(edit.pop('shots'), 'shots') if 'shots' in edit else None
        # 显式重剪画面取代原片前奏；改编声音后，原事件下标不再有效。
        if shots is not None or {'visual_row', 'sounds', 'music'}.intersection(edit):
            for key in ('intro', 'landing', 'hold'):
                cut.pop(key, None)
        _apply(cut, edit)
        if 'visual_row' in edit:
            visual = source[edit['visual_row']]
            cut['layers'] = deepcopy(visual['layers'])
            if 'quake' in visual:
                cut['quake'] = deepcopy(visual['quake'])
            else:
                cut.pop('quake', None)
            if 'black' in visual:
                cut['black'] = visual['black']
            else:
                cut.pop('black', None)
        if shots is not None:
            cut['shots'] = _shots(shots, cut, source, cameras)
    for cut in selected.values():
        for part in cut.get('shots', [cut]):
            scene = part.get('scene', cut.get('scene'))
            if scene is not None and 'camera' not in part:
                try:
                    check_scene_slots(scene, part.get('layers', []))
                except ValueError as exc:
                    raise ValueError(f"行 {cut['row']}：{exc}") from exc
    return result
