"""在舞台坐标中定位原始图层，只采样落入镜头的区域。"""
from math import ceil, floor, isfinite

from PIL import Image

from ..film import SIZE, number
from ..film import camera


def _finite(value):
    if type(value) not in (float, int) or not isfinite(value):
        raise ValueError(f'图层坐标或缩放无效：{value!r}')
    return value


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
        src = image(layer['file'], tuple(layer['frames']))
        w, h = src.width * sx, src.height * sy
        x = _finite(layer['x']) + _finite(opts.get('x', 0)) + w * (1 - scale) / 2
        y = _finite(layer['y']) + _finite(opts.get('y', 0)) + h * (1 - scale) / 2
        if focus and slot == focus['slot']:
            target = (x + w * scale * focus.get('x', .5),
                      y + h * scale * focus.get('y', .5))
        if opacity:
            planes.append((src, x, y, sx * scale, sy * scale, parallax, opacity))

    def render(progress):
        u, v, zoom = camera.camera_pose(scene['camera'], progress)
        dx = target[0] - center[0] + (u - .5) * SIZE[0]
        dy = target[1] - center[1] + (v - .5) * SIZE[1]
        canvas = Image.new('RGBA', SIZE, 'black')
        for src, x, y, sx, sy, parallax, opacity in planes:
            left = center[0] + (x - center[0] - dx * parallax) * zoom
            top = center[1] + (y - center[1] - dy * parallax) * zoom
            _draw(canvas, src, left, top, sx * zoom, sy * zoom, opacity)
        return canvas.convert('RGB')

    return render


def _draw(canvas, src, x, y, sx, sy, opacity):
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
    canvas.alpha_composite(tile, (left, top))
