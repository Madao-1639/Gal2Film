from functools import lru_cache
from math import cos, pi, sin

from PIL import Image

from ..film import FPS, SIZE, number
from ..film.camera import camera_box, validate_camera
from .scene import apply_filter, apply_rotation, composite_rgba, prepare_scene


def _ease(p, mode):
    if mode == 'in':
        return 1.0 - cos(p * pi / 2.0)
    if mode == 'out':
        return sin(p * pi / 2.0)
    if mode == 'in_out':
        return 0.5 * (1.0 - cos(p * pi))
    return p


def _segment(anim, elapsed):
    cycle = anim['duration']
    elapsed -= anim.get('delay', 0)
    repeat = anim.get('repeat', 0)
    if repeat and cycle > 0 and elapsed > 0:
        if repeat == 65535 or elapsed < cycle * (repeat + 1):
            elapsed %= cycle
        else:
            elapsed = cycle
    if 'segments' in anim:
        for step in anim['segments']:
            elapsed -= step.get('delay', 0)
            if elapsed <= step['duration']:
                return step, elapsed
            elapsed -= step['duration']
        last = anim['segments'][-1]
        return last, last['duration']
    return anim, elapsed


def _eval_layers(layers, frame_index, anim_origin):
    evaluated = []
    for layer in layers:
        anims = layer.get('animations')
        if not anims:
            evaluated.append(layer)
            continue
        cur = dict(layer)
        for anim in anims:
            origin = anim_origin.setdefault(anim['id'], frame_index)
            step, elapsed = _segment(anim, (frame_index - origin) / FPS)
            dur = step['duration']
            if elapsed < 0:
                t = 0.0
            elif dur <= 0 or elapsed >= dur:
                t = 1.0
            else:
                t = _ease(elapsed / dur, step.get('ease', 'linear'))
            prop = anim['prop']
            a, b = step['from'], step['to']
            if prop == 'pos':
                cur['x'] = a[0] + (b[0] - a[0]) * t
                cur['y'] = a[1] + (b[1] - a[1]) * t
            elif prop == 'scale':
                cur['scale'] = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
            elif prop == 'opacity':
                cur['opacity'] = max(0.0, min(1.0, a + (b - a) * t))
            elif prop == 'rotation':
                cur['rotation'] = a + (b - a) * t
        evaluated.append(cur)
    return evaluated


def _apply_quake(frame, quake, local_frame):
    period = quake.get('period', 0.0)
    if period <= 0:
        return frame
    t = local_frame / FPS
    count = quake.get('count', 0)
    if count != 65535:
        total = count * period
        if total <= 0 or t >= total:
            return frame
        decay = 1.0 - t / total
    else:
        decay = 1.0
    dx_max = min(24.0, abs(quake.get('ax', 0.0)) * 0.25)
    dy_max = min(24.0, abs(quake.get('ay', 0.0)) * 0.25)
    if dx_max < 0.5 and dy_max < 0.5:
        return frame
    phase = 2.0 * pi * t / period
    ox = dx_max * decay * sin(phase)
    oy = dy_max * decay * cos(phase * 1.37)
    w, h = SIZE
    box = (dx_max + ox, dy_max + oy, w - dx_max + ox, h - dy_max + oy)
    return frame.transform(SIZE, Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)


def _transform_layer(picture, filt, sx, sy, anchor, rot):
    picture = apply_filter(picture, filt)
    orig_w, orig_h = picture.size
    dx_anc = dy_anc = 0.0
    if (sx, sy) != (1, 1):
        size = (round(orig_w * number(sx, 0.001, 16)),
                round(orig_h * number(sy, 0.001, 16)))
        if size[0] * size[1] > 40000000 or min(size) < 1:
            raise ValueError(f'缩放尺寸无效：{size}')
        picture = picture.resize(size, Image.Resampling.LANCZOS)
        if anchor == 'center':
            dx_anc = (orig_w - size[0]) / 2.0
            dy_anc = (orig_h - size[1]) / 2.0
    dx_rot = dy_rot = 0.0
    if rot:
        picture, dx_rot, dy_rot = apply_rotation(picture, rot)
    return picture, dx_anc + dx_rot, dy_anc + dy_rot


def compose(layers, image, *, _cache=None):
    canvas = Image.new('RGBA', SIZE, 'black')
    for layer in layers:
        opacity = number(layer['opacity'], 0, 1)
        if not opacity:
            continue
        sx, sy = layer['scale']
        filt = layer.get('filter', '')
        anchor = layer.get('anchor', '')
        rot = layer.get('rotation', 0)
        key = (layer['file'], tuple(layer['frames']), filt, sx, sy, anchor, rot)
        if _cache is not None:
            picture, dx, dy = _cache(key, image)
        else:
            picture, dx, dy = _transform_layer(image(layer['file'], tuple(layer['frames'])),
                                               filt, sx, sy, anchor, rot)
        px = round(layer['x'] + dx)
        py = round(layer['y'] + dy)
        left, top = max(0, px), max(0, py)
        right = min(SIZE[0], px + picture.width)
        bottom = min(SIZE[1], py + picture.height)
        if right <= left or bottom <= top:
            continue
        if left > px or top > py or right < px + picture.width or bottom < py + picture.height:
            tile = picture.crop((left - px, top - py, right - px, bottom - py))
        else:
            tile = picture
        if opacity != 1:
            tile = tile.copy()
            tile.putalpha(tile.getchannel('A').point(lambda x: round(x * opacity)))
        composite_rgba(canvas, tile, (left, top), layer.get('blend', ''))
    return canvas.convert('RGB')


def frames(shots, assets, *, sample=None):
    image = lru_cache(maxsize=6)(assets.image)
    is_animated = getattr(assets, 'is_animated', None)
    video_frame = getattr(assets, 'video_frame', None)

    @lru_cache(maxsize=16)
    def _cached_transform(file, sel, filt, sx, sy, anchor, rot):
        return _transform_layer(image(file, sel), filt, sx, sy, anchor, rot)

    def _layer_cache(key, fetch):
        file = key[0]
        if is_animated and is_animated(file):
            return _transform_layer(fetch(file, key[1]), *key[2:])
        return _cached_transform(*key)

    anim_origin = {}
    previous = Image.new('RGB', SIZE, 'black')
    for shot in shots:
        cut = shot['cut']
        if not cut['layers'] and not cut.get('black'):
            raise ValueError(f"第 {cut['row']} 行没有图层。请补齐入场画面或显式指定 black=true")
        anim_origin.update(shot.get('origins', {}))
        quake = cut.get('quake')
        if quake:
            quake_key = quake.get('id', ('quake', cut['row'], cut.get('visual_row', cut['row'])))
            quake_start = anim_origin.setdefault(quake_key, shot['start'])
        movie_starts = {}
        for j, layer in enumerate(cut['layers']):
            if is_animated and video_frame and is_animated(layer['file']):
                key = layer.get('movie_id', ('movie', layer.get('slot', j), layer['file']))
                movie_starts[j] = anim_origin.setdefault(key, shot['start'])
            for anim in layer.get('animations', ()):
                anim_origin.setdefault(anim['id'], shot['start'])
        count = shot['end'] - shot['start']
        indices = range(count) if sample is None else tuple(sample(shot))
        if not indices:
            continue
        has_anims = any(layer.get('animations') for layer in cut['layers'])
        animated = bool(movie_starts)
        dynamic_layers = animated or has_anims
        scene = shot.get('scene')
        if not dynamic_layers:
            if scene:
                render_scene = prepare_scene(scene, cut['layers'], image)
            else:
                still = compose(cut['layers'], image, _cache=_layer_cache)
        lead = shot['at'] - shot['start']
        camera = scene['camera'] if scene else shot.get('camera')
        if camera is not None:
            if not scene:
                validate_camera(camera)
            origin = shot.get('camera_start', shot['start'])
            span = max(1, shot.get('camera_end', shot['end']) - origin - 1)
            static = (not dynamic_layers) and (not quake) and len(camera) == 1
        else:
            z0, z1 = (number(z, 1, 3) for z in cut.get('zoom', [1, 1]))
            static = (not dynamic_layers) and (not quake) and z0 == z1
        fixed = None
        for i in indices:
            if fixed is None:
                g = shot['start'] + i
                if dynamic_layers:
                    cur_layers = _eval_layers(cut['layers'], g, anim_origin) if has_anims else cut['layers']
                    if animated:
                        # 每次绑定单独计时，同一影片可同时出现在两个槽位。
                        cur_layers = list(cur_layers)
                        for j, start in movie_starts.items():
                            cur_layers[j] = dict(cur_layers[j], frames=[g - start])

                        def fetch(name, sel):
                            return video_frame(name, sel[0]) if is_animated(name) else image(name, sel)
                    else:
                        fetch = image
                    if scene:
                        current = prepare_scene(scene, cur_layers, fetch)((g - origin) / span)
                    else:
                        still = compose(cur_layers, fetch, _cache=_layer_cache)
                        if camera is not None:
                            box = camera_box(camera, (g - origin) / span)
                        else:
                            zoom = z0 + (z1 - z0) * i / max(1, count - 1)
                            x, y = (dim * (1 - 1 / zoom) / 2 for dim in SIZE)
                            box = (x, y, SIZE[0] - x, SIZE[1] - y)
                        current = still if box == (0, 0, *SIZE) else still.transform(
                            SIZE, Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)
                elif scene:
                    current = render_scene((g - origin) / span)
                else:
                    if camera is not None:
                        box = camera_box(camera, (g - origin) / span)
                    else:
                        zoom = z0 + (z1 - z0) * i / max(1, count - 1)
                        x, y = (dim * (1 - 1 / zoom) / 2 for dim in SIZE)
                        box = (x, y, SIZE[0] - x, SIZE[1] - y)
                    current = still if box == (0, 0, *SIZE) else still.transform(
                        SIZE, Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)
                if quake:
                    current = _apply_quake(current, quake, g - quake_start)
                if static:
                    fixed = current.tobytes()
            if i < lead:
                yield Image.blend(previous, current, (i + 1) / lead).tobytes()
            else:
                yield fixed if fixed is not None else current.tobytes()
        previous = current
