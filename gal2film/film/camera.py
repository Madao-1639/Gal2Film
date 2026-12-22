from .common import SIZE


def validate_camera(camera, *, scene=False):
    if not isinstance(camera, list) or not camera:
        raise ValueError('camera 必须是非空关键帧数组')
    required = {'t', 'x', 'y', 'zoom'}
    previous = -1
    for i, key in enumerate(camera):
        if not isinstance(key, dict) or set(key) - {'ease'} != required:
            raise ValueError(f'camera[{i}] 需要 t、x、y、zoom，仅 ease 可选')
        for name in required:
            low, high = (1, 3) if name == 'zoom' else (0, 1)
            if scene and name != 't':
                low, high = (0.25, 6) if name == 'zoom' else (-4, 5)
            value = key[name]
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError(f'camera[{i}].{name} 必须是 {low} 至 {high} 的数值')
        if key.get('ease', 'linear') not in ('linear', 'smooth', 'in', 'out'):
            raise ValueError(f'camera[{i}].ease 无效')
        if key['t'] <= previous or (i == 0 and key['t'] != 0):
            raise ValueError(f'camera[{i}].t 必须从 0 开始严格递增')
        previous = key['t']
    if len(camera) > 1 and previous != 1:
        raise ValueError('camera 末帧 t 必须为 1')
    return camera


def camera_pose(camera, progress):
    """插值得到未受画布边界限制的机位。"""
    if type(progress) not in (int, float) or not 0 <= progress <= 1:
        raise ValueError('progress 必须是 0 至 1 的数值')
    i = 0
    while i + 1 < len(camera) and progress >= camera[i + 1]['t']:
        i += 1
    start = camera[i]
    x, y, zoom = start['x'], start['y'], start['zoom']
    if i + 1 < len(camera):
        end = camera[i + 1]
        u = (progress - start['t']) / (end['t'] - start['t'])
        ease = start.get('ease', 'linear')
        if ease == 'smooth':
            u = u * u * (3 - 2 * u)
        elif ease == 'in':
            u = u * u
        elif ease == 'out':
            u = u * (2 - u)
        x += (end['x'] - x) * u
        y += (end['y'] - y) * u
        zoom += (end['zoom'] - zoom) * u
    return x, y, zoom


def camera_box(camera, progress):
    """画布摄影机不允许露出画布以外的区域。"""
    x, y, zoom = camera_pose(camera, progress)
    width, height = SIZE
    w, h = width / zoom, height / zoom
    left = min(max(0.0, x * width - w / 2), width - w)
    top = min(max(0.0, y * height - h / 2), height - h)
    return left, top, left + w, top + h


def validate_scene(scene):
    if not isinstance(scene, dict) or set(scene) - {'camera', 'layers', 'focus'}:
        raise ValueError('scene 只接受 camera、layers 和 focus')
    validate_camera(scene.get('camera'), scene=True)
    layers = scene.get('layers', {})
    if not isinstance(layers, dict):
        raise ValueError('scene.layers 必须是槽名到变换的映射')

    def check(slot, fields, limits):
        if not isinstance(slot, str) or not slot.strip():
            raise ValueError('scene 需要非空槽名')
        if not isinstance(fields, dict) or set(fields) - limits.keys():
            raise ValueError(f'scene 槽 {slot} 的参数无效')
        for name, value in fields.items():
            low, high = limits[name]
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError(f'scene 槽 {slot}.{name} 必须在 {low} 至 {high} 之间')

    for slot, fields in layers.items():
        if not isinstance(slot, str) or not slot.strip():
            raise ValueError('scene 需要非空槽名')
        if not isinstance(fields, dict):
            raise ValueError(f'scene 槽 {slot} 的参数无效')
        rest = dict(fields)
        if 'filter' in rest:
            if rest.pop('filter') not in ('', 'sepia'):
                raise ValueError(f'scene 槽 {slot}.filter 无效')
        check(slot, rest, {'x': (-16384, 16384), 'y': (-16384, 16384),
                           'scale': (.01, 16), 'parallax': (0, 3)})
    if 'focus' in scene:
        if not isinstance(scene['focus'], dict):
            raise ValueError('scene.focus 必须是对象')
        focus = dict(scene['focus'])
        check(focus.pop('slot', None), focus, {'x': (0, 1), 'y': (0, 1)})
    return scene


def check_scene_slots(scene, layers):
    # 使用借景、筛层后的槽名，不以内容行的槽名推断。
    wanted = set(scene.get('layers', {}))
    if 'focus' in scene:
        wanted.add(scene['focus']['slot'])
    slots = [layer.get('slot') for layer in layers]
    for name in wanted:
        if slots.count(name) != 1:
            raise ValueError(f'scene 引用了不存在或不唯一的槽：{name}')
