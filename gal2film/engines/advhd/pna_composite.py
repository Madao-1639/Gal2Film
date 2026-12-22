"""按画廊的整数混合规则合成立绘。"""
from io import BytesIO

import numpy as np
from PIL import Image


def composite_pna(package, frames, *, premultiplied=False) -> Image.Image:
    """按记录下标降序绘制，将记录框裁剪到透明 RGBA 画布内。"""
    if package.scanned:
        raise ValueError('PNA 记录表未覆盖整个文件，无法按记录选帧')
    selected = sorted(frames, reverse=True)
    if not selected:
        raise ValueError('PNA 未选帧')
    if selected[-1] < 0 or selected[0] >= package.count:
        raise ValueError('PNA 记录下标越界')

    canvas = np.zeros((package.height, package.width, 4), dtype=np.uint8)
    for index in selected:
        layer = package.layers[index]
        if not layer.data:
            continue
        x0, y0 = max(0, layer.x), max(0, layer.y)
        with Image.open(BytesIO(layer.data)) as patch:
            x1 = min(package.width, layer.x + min(layer.width, patch.width))
            y1 = min(package.height, layer.y + min(layer.height, patch.height))
            if x0 >= x1 or y0 >= y1:
                continue
            rgba = np.asarray(patch.convert('RGBA'))
        src = rgba[y0-layer.y:y1-layer.y, x0-layer.x:x1-layer.x]
        if premultiplied:
            alpha = src[..., 3]
            partial = (alpha > 0) & (alpha < 255)
            if partial.any():
                src = src.copy()
                rgb = np.asarray(src[partial, :3], dtype=np.int32)
                straight = np.rint(rgb * 255 / alpha[partial, None])
                src[partial, :3] = np.clip(straight, 0, 255)
        _over(canvas[y0:y1, x0:x1], src)
    return Image.fromarray(canvas)


def _over(dst, src):
    # 先扩宽，再计算乘积；透明源像素不改写目标。
    active = src[..., 3] != 0
    s = np.asarray(src[active], dtype=np.int32)
    d = np.asarray(dst[active], dtype=np.int32)
    sa, da = s[:, 3:], d[:, 3:]
    w1 = sa * 255
    w2 = (255 - sa) * da
    oa = sa + (((w2 + 128) * 257) >> 16)
    rgb = (s[:, :3] * w1 + d[:, :3] * w2 + oa * 127) // (oa * 255)
    # 画廊先向下取整，再由 Uint8ClampedArray 饱和到 255。
    d[:, :3] = np.clip(rgb, 0, 255)
    d[:, 3:] = oa
    dst[active] = d
