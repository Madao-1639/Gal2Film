from functools import lru_cache

from PIL import Image

from ..film import SIZE, number
from ..film.camera import camera_box, validate_camera
from .scene import prepare_scene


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


def frames(shots, assets, *, sample=None):
    image = lru_cache(maxsize=6)(assets.image)
    previous = Image.new('RGB', SIZE, 'black')
    for shot in shots:
        cut = shot['cut']
        if not cut['layers'] and not cut.get('black'):
            raise ValueError(f"第 {cut['row']} 行没有图层。请补齐入场画面或显式指定 black=true")
        scene = shot.get('scene')
        if scene:
            render_scene = prepare_scene(scene, cut['layers'], image)
        else:
            still = compose(cut['layers'], image)
        lead = shot['at'] - shot['start']
        count = shot['end'] - shot['start']
        camera = scene['camera'] if scene else shot.get('camera')
        if camera is not None:
            if not scene:
                validate_camera(camera)
            origin = shot.get('camera_start', shot['start'])
            span = max(1, shot.get('camera_end', shot['end']) - origin - 1)
            static = len(camera) == 1
        else:
            z0, z1 = (number(z, 1, 3) for z in cut.get('zoom', [1, 1]))
            static = z0 == z1
        fixed = None
        indices = range(count) if sample is None else sample(shot)
        for i in indices:
            if fixed is None:
                if scene:
                    current = render_scene((shot['start'] + i - origin) / span)
                else:
                    if camera is not None:
                        box = camera_box(camera, (shot['start'] + i - origin) / span)
                    else:
                        zoom = z0 + (z1 - z0) * i / max(1, count - 1)
                        x, y = (dim * (1 - 1 / zoom) / 2 for dim in SIZE)
                        box = (x, y, SIZE[0] - x, SIZE[1] - y)
                    current = still if box == (0, 0, *SIZE) else still.transform(
                        SIZE, Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)
                if static:
                    fixed = current.tobytes()
            if i < lead:
                yield Image.blend(previous, current, (i + 1) / lead).tobytes()
            else:
                yield fixed if fixed is not None else current.tobytes()
        previous = current
