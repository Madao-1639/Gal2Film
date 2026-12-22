from functools import lru_cache
from pathlib import PureWindowsPath
import subprocess

import numpy as np

from ..film import FPS, number

AUDIO_SUFFIXES = {'.ogg', '.wav', '.mp3', '.flac', '.aac', '.m4a', '.opus'}


def audio_files(work, assets):
    files = {}

    def extract(file):
        if file not in files:
            name = PureWindowsPath(file)
            suffix = name.suffix.lower()
            if ':' in file or name.root or '..' in name.parts or suffix not in AUDIO_SUFFIXES:
                raise ValueError(f'不支持的音频素材：{file}')
            path = work / f'{len(files)}{suffix}'
            path.write_bytes(assets.read(file))
            files[file] = path
        return files[file]

    @lru_cache(maxsize=None)
    def probe(file):
        result = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                 '-of', 'default=nk=1:nw=1', extract(file)],
                                capture_output=True, check=True)
        return number(float(result.stdout), 0.001)

    return extract, probe


def _control(path, start_frame, seconds, curves):
    # 只保存单声道控制信号，按绝对采样位置插值，分块边界不重置斜率。
    points = []
    for curve in curves:
        frames, values = np.asarray(curve, dtype=float).T
        if not all(np.diff(frames) > 0):
            raise ValueError('音量包络帧必须严格递增')
        points.append((frames * (48000 // FPS), values))
    start = start_frame * (48000 // FPS)
    end = start + round(seconds * 48000)
    with path.open('wb') as stream:
        for offset in range(start, end, 65536):
            samples = np.arange(offset, min(offset + 65536, end))
            level = 1.0
            for positions, values in points:
                level = level * np.interp(samples, positions, values)
            stream.write(level.astype('<f4').tobytes())


def audio(tracks, gain, seconds, extract, *, probe=None):
    # 输入 0 是 RGB 管道，输入 1 是与影片等长的静音基准，防止最后一句提前结束音轨。
    args = ['-f', 'lavfi', '-i', f'anullsrc=r=48000:cl=stereo:d={seconds}']
    filters, inputs = [], ['[1:a]']
    next_input = 2
    for track in tracks:
        index = next_input
        next_input += 1
        kind = track['kind']
        if kind in ('music', 'ambience'):
            args += ['-stream_loop', '-1']
        source = extract(track['file'])
        args += ['-i', source.name]
        length, fade = track['length'], track['fade']
        chain = f'[{index}:a]aresample=48000,atrim=duration={length},asetpts=PTS-STARTPTS'
        volume = gain.get(kind, 1) if kind == 'ambience' else gain[kind]
        chain += f',volume={number(volume, 0, 4) * number(track.get("gain", 1), 0, 4)}'
        if track.get('fade_in'):
            chain += f",afade=t=in:d={track['fade_in']}"
        if fade:
            chain += f',afade=t=out:st={length - fade}:d={fade}'
        curves = [track[key] for key in ('envelope', 'ducking') if track.get(key)]
        if curves:
            control = source.with_name(f'level{index}.f32')
            # 非循环轨道的窗口可延伸至片尾，控制流只需覆盖素材，留一帧重采样余量。
            extent = length
            if probe is not None and kind not in ('music', 'ambience'):
                extent = min(length, probe(track['file']) + 1 / FPS)
            _control(control, track['start'], extent, curves)
            args += ['-f', 'f32le', '-sample_rate', '48000', '-i', control.name]
            filters.append(f'[{next_input}:a]pan=stereo|c0=c0|c1=c0[g{index}]')
            next_input += 1
            filters.append(chain + f',aformat=channel_layouts=stereo[s{index}]')
            chain = f'[s{index}][g{index}]amultiply'
        label = f'[a{index}]'
        filters.append(chain + f",adelay={track['start'] * (48000 // FPS)}S:all=1" + label)
        inputs.append(label)
    filters.append(''.join(inputs) + f'amix=inputs={len(inputs)}:duration=first:normalize=0,'
                   'alimiter=limit=0.94:level=false:latency=true[mix]')
    return args, ';\n'.join(filters)
