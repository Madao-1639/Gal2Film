from .common import SIZE


def validate_camera(camera):
    if not isinstance(camera, list) or not camera:
        raise ValueError('camera 必须是非空关键帧数组')
    required = {'t', 'x', 'y', 'zoom'}
    previous = -1
    for i, key in enumerate(camera):
        if not isinstance(key, dict) or set(key) - {'ease'} != required:
            raise ValueError(f'camera[{i}] 需要 t、x、y、zoom，仅 ease 可选')
        for name in required:
            low, high = (1, 3) if name == 'zoom' else (0, 1)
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


def camera_box(camera, progress):
    """按已校验的关键帧插值，最后将取景框限制在画布内。"""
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

    width, height = SIZE
    w, h = width / zoom, height / zoom
    left = min(max(0.0, x * width - w / 2), width - w)
    top = min(max(0.0, y * height - h / 2), height - h)
    return left, top, left + w, top + h
