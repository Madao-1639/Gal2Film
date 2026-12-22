"""在舞台坐标中定位原始图层，只采样落入镜头的区域。"""
from math import ceil, floor, isfinite

import numpy as np
from PIL import Image

from ..film import SIZE, number
from ..film import camera

_SEPIA = np.array([
    [0.484, 0.654, 0.161],
    [0.297, 0.733, 0.143],
    [0.231, 0.454, 0.261],
], dtype=np.float32)


def _finite(value):
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError(f'图层坐标或缩放无效：{value!r}')
    return value


def apply_filter(image, mode):
    if mode != 'sepia':
        return image
    arr = np.asarray(image, dtype=np.float32)
    rgb = np.clip(arr[..., :3] @ _SEPIA.T, 0, 255).astype(np.uint8)
    out = np.empty_like(arr, dtype=np.uint8)
    out[..., :3] = rgb
    out[..., 3] = arr[..., 3].astype(np.uint8)
    return Image.fromarray(out, 'RGBA')


def apply_rotation(image, angle):
    if not angle:
        return image, 0.0, 0.0
    w, h = image.size
    rotated = image.rotate(-angle, resample=Image.Resampling.BILINEAR, expand=True)
    return rotated, (w - rotated.width) / 2.0, (h - rotated.height) / 2.0


def composite_rgba(canvas, tile, pos, blend=''):
    if blend != 'add':
        canvas.alpha_composite(tile, pos)
        return
    x, y = pos
    left, top = max(0, x), max(0, y)
    right = min(canvas.width, x + tile.width)
    bottom = min(canvas.height, y + tile.height)
    if right <= left or bottom <= top:
        return
    dst = np.asarray(canvas.crop((left, top, right, bottom)), dtype=np.float32)
    src = np.asarray(tile.crop((left - x, top - y, right - x, bottom - y)), dtype=np.float32)
    alpha = src[..., 3:4] / 255.0
    dst[..., :3] = np.minimum(255.0, dst[..., :3] + src[..., :3] * alpha)
    canvas.paste(Image.fromarray(dst.astype(np.uint8), 'RGBA'), (left, top))


def prepare_scene(scene, layers, image):
    overrides = scene.get('layers', {})
    focus = scene.get('focus')
    center = (SIZE[0] / 2, SIZE[1] / 2)
    target = center
    planes = []
    for layer in layers:
        slot = layer.get('slot')
        opts = overrides.get(slot, {})
        opacity = number(layer['opacity'], 0, 1)
        sx, sy = (number(v, .001, 16) for v in layer['scale'])
        scale = _finite(opts.get('scale', 1))
        if scale <= 0:
            raise ValueError('图层 scale 必须为正数')
        parallax = number(opts.get('parallax', 1), 0, 3)
        src = apply_filter(image(layer['file'], tuple(layer['frames'])),
                           opts.get('filter', layer.get('filter', '')))
        orig_w, orig_h = src.size
        rot = _finite(layer.get('rotation', 0))
        if rot:
            src, dx_rot, dy_rot = apply_rotation(src, rot)
        else:
            dx_rot = dy_rot = 0.0
        dx_anc = orig_w * (1 - sx) / 2.0 if layer.get('anchor') == 'center' else 0.0
        dy_anc = orig_h * (1 - sy) / 2.0 if layer.get('anchor') == 'center' else 0.0
        w, h = src.width * sx, src.height * sy
        x = _finite(layer['x']) + dx_anc + dx_rot * sx + _finite(opts.get('x', 0)) + w * (1 - scale) / 2
        y = _finite(layer['y']) + dy_anc + dy_rot * sy + _finite(opts.get('y', 0)) + h * (1 - scale) / 2
        if focus and slot == focus['slot']:
            target = (x + w * scale * focus.get('x', .5),
                      y + h * scale * focus.get('y', .5))
        if opacity:
            planes.append((src, x, y, sx * scale, sy * scale, parallax, opacity, layer.get('blend', '')))

    def render(progress):
        u, v, zoom = camera.camera_pose(scene['camera'], progress)
        dx = target[0] - center[0] + (u - .5) * SIZE[0]
        dy = target[1] - center[1] + (v - .5) * SIZE[1]
        canvas = Image.new('RGBA', SIZE, 'black')
        for src, x, y, sx, sy, parallax, opacity, blend in planes:
            left = center[0] + (x - center[0] - dx * parallax) * zoom
            top = center[1] + (y - center[1] - dy * parallax) * zoom
            _draw(canvas, src, left, top, sx * zoom, sy * zoom, opacity, blend)
        return canvas.convert('RGB')

    return render


def _draw(canvas, src, x, y, sx, sy, opacity, blend=''):
    left, top = max(0, floor(x)), max(0, floor(y))
    right = min(SIZE[0], ceil(x + src.width * sx))
    bottom = min(SIZE[1], ceil(y + src.height * sy))
    if right <= left or bottom <= top:
        return
    if sx == sy == 1 and x == round(x) and y == round(y):
        tile = src.crop((left - x, top - y, right - x, bottom - y))
    else:
        # 逆映射到素材，保留双线性插值邻域；只对该区域做预乘。
        a, b = (left - x) / sx, (top - y) / sy
        c, d = (right - x) / sx, (bottom - y) / sy
        i, j = max(0, floor(a) - 1), max(0, floor(b) - 1)
        region = src.crop((i, j, min(src.width, ceil(c) + 1), min(src.height, ceil(d) + 1)))
        tile = region.convert('RGBa').transform(
            (right - left, bottom - top), Image.Transform.EXTENT,
            (a - i, b - j, c - i, d - j), Image.Resampling.BILINEAR).convert('RGBA')
    if opacity != 1:
        tile.putalpha(tile.getchannel('A').point(lambda alpha: round(alpha * opacity)))
    composite_rgba(canvas, tile, (left, top), blend)
