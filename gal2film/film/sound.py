from .common import FPS


def _object(value, keys, path):
    if not isinstance(value, dict):
        raise ValueError(f'{path} 必须是对象')
    for key in value:
        if key not in keys:
            raise ValueError(f'{path} 未知字段 {key!r}')


def _value(value, path, maximum):
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError(f'{path} 必须在 0 至 {maximum} 之间')
    return value


def _frames(value, path):
    return round(_value(value, path, (2**53 - 1) // FPS) * FPS)


def validate_sound(sound):
    """仅校验配置；全片边界在画面排程完成后检查。"""
    _compile(sound, None)


def _compile(sound, total):
    _object(sound, {'envelopes', 'ducking', 'crossfade', 'ambience'}, 'sound')
    cross = _frames(sound.get('crossfade', 0), 'sound.crossfade')
    curves = {}
    envelopes = sound.get('envelopes', {})
    _object(envelopes, {'music', 'voice', 'se', 'ambience'}, 'sound.envelopes')
    for kind, points in envelopes.items():
        path = f'sound.envelopes.{kind}'
        if not isinstance(points, list) or not points:
            raise ValueError(f'{path} 必须为非空点列')
        curve = curves[kind] = []
        for i, point in enumerate(points):
            name = f'{path}[{i}]'
            _object(point, {'time', 'gain'}, name)
            at = _frames(point.get('time'), name + '.time')
            if curve and at <= curve[-1][0]:
                raise ValueError(f'{name}.time 必须按帧严格递增')
            if total is not None and at > total:
                raise ValueError(f'{name}.time 越界')
            curve.append([at, _value(point.get('gain'), name + '.gain', 4)])

    duck = None
    if 'ducking' in sound:
        opts = sound['ducking']
        _object(opts, {'gain', 'attack', 'hold', 'release'}, 'sound.ducking')
        duck = dict(gain=_value(opts.get('gain', 0.5), 'sound.ducking.gain', 1))
        for key, default in [('attack', 0.125), ('hold', 0.25), ('release', 0.5)]:
            duck[key] = _frames(opts.get(key, default), 'sound.ducking.' + key)

    beds = []
    items = sound.get('ambience', [])
    if not isinstance(items, list):
        raise ValueError('sound.ambience 必须是数组')
    for i, item in enumerate(items):
        path = f'sound.ambience[{i}]'
        _object(item, {'file', 'start', 'end', 'gain', 'fade_in', 'fade_out'}, path)
        file = item.get('file')
        if not isinstance(file, str) or not file.strip() or '\x00' in file:
            raise ValueError(f'{path}.file 必须是非空素材名')
        start = _frames(item.get('start'), path + '.start')
        end = _frames(item.get('end'), path + '.end')
        if start >= end or (total is not None and end > total):
            raise ValueError(f'{path} 区间为空或越界')
        intro = _frames(item.get('fade_in', 0), path + '.fade_in')
        outro = _frames(item.get('fade_out', 0), path + '.fade_out')
        if intro + outro > end - start:
            raise ValueError(f'{path} 淡入淡出总长超过区间')
        gain = _value(item.get('gain', 1), path + '.gain', 4)
        bed = dict(kind='ambience', file=file, start=start, length=(end-start) / FPS,
                   fade=outro / FPS, source=dict(ambience=i))
        if intro:
            bed['fade_in'] = intro / FPS
        if gain != 1:
            bed['gain'] = gain
        beds.append(bed)
    return cross, curves, duck, beds


def _ducking(voices, total, gain, attack, hold, release):
    if gain == 1 or not voices:
        return []
    spans = []
    for start, end in voices:
        if spans and start - attack <= spans[-1][1] + release:
            spans[-1][1] = max(spans[-1][1], end + hold)
        else:
            spans.append([start, end + hold])

    # 零时长的跳变用相邻帧表示；同帧以低增益为准。
    points = {}
    for start, end in spans:
        if start:
            points.setdefault(max(0, start - max(1, attack)), 1)
        points[start] = gain
        points[min(total, end)] = gain
        if end < total:
            width = max(1, release)
            last = min(total, end + width)
            points[last] = gain + (1 - gain) * ((last - end) / width)
    return [[at, points[at]] for at in sorted(points)]


def apply_sound(sound, tracks, voices, total):
    cross, curves, duck, beds = _compile(sound, total)
    attenuation = _ducking(voices, total, **duck) if duck else []
    tracks.extend(beds)
    previous = None
    for track in tracks:
        kind = track['kind']
        if kind in curves:
            track['envelope'] = curves[kind]
        if kind != 'music':
            continue
        if attenuation:
            track['ducking'] = attenuation
        start = track['start']
        if cross and previous and previous.get('stop') == start:
            # 不让上一首的尾巴跨过下一次停曲或换曲。
            width = min(cross, track.get('stop', total) - start)
            previous.update(length=(start + width - previous['start']) / FPS, fade=width / FPS)
            track['fade_in'] = width / FPS
        previous = track
