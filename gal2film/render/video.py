from functools import lru_cache

from PIL import Image

from ..film import SIZE, number


def compose(layers, image):
    canvas = Image.new('RGBA', SIZE, 'black')
    for layer in layers:
        opacity = number(layer['opacity'], 0, 1)
        if not opacity:
            continue
        picture = image(layer['file'], tuple(layer['frames']))
        sx, sy = layer['scale']
        if (sx, sy) != (1, 1):
            size = (round(picture.width * number(sx, 0.001, 16)),
                    round(picture.height * number(sy, 0.001, 16)))
            if size[0] * size[1] > 40000000 or min(size) < 1:
                raise ValueError(f'缩放尺寸无效：{size}')
            picture = picture.resize(size, Image.Resampling.LANCZOS)
        if opacity != 1:
            picture = picture.copy()
            picture.putalpha(picture.getchannel('A').point(lambda x: round(x * opacity)))
        canvas.alpha_composite(picture, (round(layer['x']), round(layer['y'])))
    return canvas.convert('RGB')


def frames(shots, assets):
    image = lru_cache(maxsize=6)(assets.image)
    previous = Image.new('RGB', SIZE, 'black')
    for shot in shots:
        cut = shot['cut']
        if not cut['layers'] and not cut.get('black'):
            raise ValueError(f"第 {cut['row']} 行没有图层。请补齐入场画面或显式指定 black=true")
        still = compose(cut['layers'], image)
        lead = shot['at'] - shot['start']
        count = shot['end'] - shot['start']
        z0, z1 = (number(z, 1, 3) for z in cut.get('zoom', [1, 1]))
        fixed = still.tobytes() if z0 == z1 == 1 else None
        for i in range(count):
            current = still
            if fixed is None:
                zoom = z0 + (z1 - z0) * i / max(1, count - 1)
                x, y = (dim * (1 - 1 / zoom) / 2 for dim in SIZE)
                current = still.transform(SIZE, Image.Transform.EXTENT,
                                          (x, y, SIZE[0] - x, SIZE[1] - y), Image.Resampling.BILINEAR)
            if i < lead:
                yield Image.blend(previous, current, (i + 1) / lead).tobytes()
            else:
                yield fixed if fixed is not None else current.tobytes()
        previous = current
