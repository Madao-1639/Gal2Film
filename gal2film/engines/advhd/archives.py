from functools import lru_cache
import io
import json
import re
import subprocess

from PIL import Image

from ...film import FPS
from .config import arcstream, pna
from .pna_composite import composite_pna


@lru_cache(maxsize=32)
def _movie_info(path_str):
    probe = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'stream=width,height', '-of', 'json', path_str],
        capture_output=True, text=True, check=True,
    )
    streams = json.loads(probe.stdout).get('streams') or []
    if not streams:
        raise ValueError(f'{path_str} 不含视频流')
    width, height = int(streams[0]['width']), int(streams[0]['height'])
    # 容器时长不能精确推导 fps 滤镜的输出帧数。只统计，不回传像素。
    progress = subprocess.run(
        ['ffmpeg', '-v', 'error', '-xerror', '-i', path_str, '-map', '0:v:0',
         '-vf', f'fps={FPS}', '-stats_period', '86400', '-progress', 'pipe:1', '-f', 'null', '-'],
        stdout=subprocess.PIPE, text=True, check=True,
    )
    fields = dict(line.split('=', 1) for line in progress.stdout.splitlines() if '=' in line)
    count = int(fields.get('frame', 0))
    if fields.get('progress') != 'end' or count < 1 or min(width, height) < 1:
        raise ValueError(f'{path_str} 未解码出有效视频帧')
    return (width, height), count


_BLOCK_BYTES = 24 * 1024 * 1024


@lru_cache(maxsize=2)
def _movie_block(path_str, start):
    size, count = _movie_info(path_str)
    stride = size[0] * size[1] * 3
    length = min(count - start, max(1, _BLOCK_BYTES // stride))
    # 从头建立时间轴，在 fps 之后裁剪，避免关键帧寻址改变采样相位。
    raw = subprocess.run(
        ['ffmpeg', '-v', 'error', '-xerror', '-i', path_str, '-map', '0:v:0',
         '-vf', f'fps={FPS},trim=start_frame={start}:end_frame={start + length},setpts=PTS-STARTPTS',
         '-frames:v', str(length), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
        stdout=subprocess.PIPE, check=True,
    ).stdout
    if len(raw) != length * stride:
        raise ValueError(f'{path_str} 从第 {start} 帧起视频数据截断或长度异常：预期 {length * stride}，实际 {len(raw)}')
    return raw


class Archives:
    """只读索引；语音大包只按需读取选中的成员。"""
    def __init__(self, game):
        self.index = {}
        self.movies = {}
        if not (game / 'Rio.arc').is_file():
            raise ValueError('请用 --game 指定含 Rio.arc 的 AdvHD Steam 游戏目录')

        layers = sorted(game.glob('*.arc')) + [game / 'zh-CN/Rio.arc']
        for path in layers:
            if not path.is_file():
                continue
            base, table = arcstream.read_index(path)
            for name, pos, size in table:
                key = name.decode('utf-16le').lower()
                if path.parent != game and not key.endswith('.lng'):
                    continue
                if key in self.index and key.endswith(('.png', '.pna', '.ogg', '.ws2', '.lng')):
                    if not self._same_member(self.index[key], (path, base + pos, size)):
                        raise ValueError(f'同名资源 {key}，请使用单一版本的游戏目录')
                    continue
                self.index[key] = path, base + pos, size
        for path in sorted(game.glob('*.dat')):
            if not path.is_file():
                continue
            key = path.name.lower()
            self.movies[key] = path
            if key not in self.index:
                self.index[key] = path, 0, path.stat().st_size

    @staticmethod
    def _read_slice(loc):
        path, pos, size = loc
        with path.open('rb') as stream:
            stream.seek(pos)
            data = stream.read(size)
        return data if len(data) == size else None

    @classmethod
    def _same_member(cls, prev, cur):
        if prev[2] != cur[2]:
            return False
        first = cls._read_slice(prev)
        second = cls._read_slice(cur)
        return first is not None and first == second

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

    def is_animated(self, name):
        return name.lower() in self.movies

    def video_frame(self, name, index):
        key = name.lower()
        if key not in self.movies:
            raise ValueError(f'目录内没有影片 {name}')
        path = str(self.movies[key])
        size, count = _movie_info(path)
        stride = size[0] * size[1] * 3
        index %= count
        offset = index % max(1, _BLOCK_BYTES // stride)
        raw = _movie_block(path, index - offset)
        frame = raw[offset * stride:(offset + 1) * stride]
        return Image.frombytes('RGB', size, frame).convert('RGBA')

    def image(self, name, frames):
        if self.is_animated(name):
            return self.video_frame(name, frames[0] if frames else 0)
        data = self.read(name)
        if name.lower().endswith('.png'):
            return Image.open(io.BytesIO(data)).convert('RGBA')
        try:
            return composite_pna(pna.parse(data, name), frames, premultiplied=True)
        except ValueError as exc:
            raise ValueError(f'{name} 选帧 {frames}：{exc}') from exc
