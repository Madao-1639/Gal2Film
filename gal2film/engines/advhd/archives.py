import io

from PIL import Image

from .config import arcstream, pna
from .pna_composite import composite_pna


class Archives:
    """只读索引；语音大包只按需读取选中的成员。"""
    def __init__(self, game):
        self.index = {}
        if not (game / 'Rio.arc').is_file():
            raise ValueError('请用 --game 指定含 Rio.arc 的 IMHHW Steam 游戏目录')
        for path in sorted(game.glob('*.arc')) + [game / 'zh-CN/Rio.arc']:
            if not path.is_file():
                continue
            base, table = arcstream.read_index(path)
            for name, pos, size in table:
                key = name.decode('utf-16le').lower()
                if path.parent != game and not key.endswith('.lng'):
                    continue
                if key in self.index and key.endswith(('.png', '.pna', '.ogg', '.ws2', '.lng')):
                    raise ValueError(f'同名资源 {key}，请使用单一版本的游戏目录')
                self.index[key] = path, base + pos, size

    def read(self, name):
        if name.lower() not in self.index:
            raise ValueError(f'归档内没有 {name}')
        path, pos, size = self.index[name.lower()]
        with path.open('rb') as stream:
            stream.seek(pos)
            data = stream.read(size)
        if len(data) != size:
            raise ValueError(f'{path.name} 内 {name} 已截断')
        return data

    def image(self, name, frames):
        data = self.read(name)
        if name.lower().endswith('.png'):
            return Image.open(io.BytesIO(data)).convert('RGBA')
        try:
            return composite_pna(pna.parse(data, name), frames, premultiplied=True)
        except ValueError as exc:
            raise ValueError(f'{name} 选帧 {frames}：{exc}') from exc
