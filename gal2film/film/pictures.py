from .camera import check_scene_slots, validate_camera, validate_scene
from .common import FPS


def build_pictures(shots, join_camera=False):
    if not isinstance(join_camera, bool):
        raise ValueError('join_camera 必须是布尔值')
    pictures = []
    # 只跨自然换句延续运镜，显式分镜始终保留独立的局部时间。
    run_start = None
    previous = None
    for shot in shots:
        try:
            cut = shot['cut']
            key = None
            if join_camera and ('camera' in cut or 'scene' in cut) and 'shots' not in cut:
                # 允许同一构图下切换表情，换素材、位置或图层顺序则重新起镜。
                layout = [{k: v for k, v in layer.items() if k != 'frames'} for layer in cut['layers']]
                key = (cut.get('camera'), cut.get('scene'), layout, cut.get('black', False))
            if key is None or key != previous or shot['at'] != shot['start']:
                _finish_run(pictures, run_start)
                run_start = len(pictures) if key is not None else None
            previous = key
            pictures.extend(_split(shot))
        except ValueError as exc:
            raise ValueError(f"行 {shot['cut']['row']}：{exc}") from exc
    _finish_run(pictures, run_start)
    return pictures


def _finish_run(pictures, first):
    if first is not None and len(pictures) - first > 1:
        for picture in pictures[first:]:
            picture.update(camera_start=pictures[first]['start'], camera_end=pictures[-1]['end'])


def _framing(item):
    if 'scene' in item:
        if 'camera' in item or 'zoom' in item:
            raise ValueError('scene 与 camera、zoom 互斥')
        return {'scene': validate_scene(item['scene'])}
    if 'camera' in item:
        return {'camera': validate_camera(item['camera'])}
    return {}


def _split(shot):
    cut = shot['cut']
    framing = _framing(cut)
    start, end = shot['start'], shot['end']
    parts = cut.get('shots')
    if 'shots' not in cut:
        if not framing:
            yield shot
        else:
            if 'scene' in framing:
                check_scene_slots(framing['scene'], cut['layers'])
            visual = {k: v for k, v in cut.items() if k not in framing}
            yield dict(shot, cut=visual, **framing)
        return
    if not isinstance(parts, list) or not parts:
        raise ValueError('shots 必须是非空数组')

    boundaries = []
    for i, part in enumerate(parts):
        if not isinstance(part, dict):
            raise ValueError(f'shots[{i}] 必须是对象')
        t = part.get('at')
        if type(t) not in (int, float) or not 0 <= t < 1 or (i == 0 and t != 0):
            raise ValueError(f'shots[{i}].at 必须在 [0, 1) 内且首段为 0')
        boundaries.append(start + round(t * (end - start)))
    boundaries.append(end)

    for i, part in enumerate(parts):
        left, right = boundaries[i:i + 2]
        if left >= right:
            raise ValueError(f'shots[{i}] 切点倒序、撞帧或越界')
        if (type(part.get('visual_row')) is not int or not isinstance(part.get('layers'), list)
                or type(part.get('black')) is not bool):
            raise ValueError(f'shots[{i}] 需要整数 visual_row、数组 layers 和布尔值 black')
        if i == 0 and 'dissolve' in part:
            raise ValueError('首段不能指定 dissolve')
        seconds = part.get('dissolve', 0)
        if type(seconds) not in (int, float) or not 0 <= seconds <= 600:
            raise ValueError(f'shots[{i}].dissolve 必须为 0 至 600 秒')
        at = shot['at'] if i == 0 else left + round(seconds * FPS)
        if at > right:
            raise ValueError(f'shots[{i}] 溶接超过段长')
        visual = dict(row=cut['row'], visual_row=part['visual_row'],
                      layers=part['layers'], black=part['black'])
        # 旧分镜未保存震动，仅同一画面源行可继承。
        if 'quake' in part:
            visual['quake'] = part['quake'].copy()
        elif part['visual_row'] == cut.get('visual_row', cut['row']) and 'quake' in cut:
            visual['quake'] = cut['quake'].copy()
        if 'zoom' in cut:
            visual['zoom'] = cut['zoom']
        local = _framing(part) or framing
        if 'scene' in local:
            check_scene_slots(local['scene'], visual['layers'])
        yield dict(start=left, at=at, end=right, cut=visual, **local)
