from functools import lru_cache
from pathlib import PureWindowsPath
import subprocess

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


def audio(tracks, gain, seconds, extract):
    # 输入 0 是 RGB 管道，输入 1 是与影片等长的静音基准，防止最后一句提前结束音轨。
    args = ['-f', 'lavfi', '-i', f'anullsrc=r=48000:cl=stereo:d={seconds}']
    filters, inputs = [], ['[1:a]']
    for index, track in enumerate(tracks, 2):
        kind = track['kind']
        if kind == 'music':
            args += ['-stream_loop', '-1']
        args += ['-i', extract(track['file']).name]
        length, fade = track['length'], track['fade']
        chain = f'[{index}:a]aresample=48000,atrim=duration={length},asetpts=PTS-STARTPTS'
        chain += f',volume={number(gain[kind], 0, 4)}'
        if fade:
            chain += f',afade=t=out:st={length - fade}:d={fade}'
        label = f'[a{index}]'
        filters.append(chain + f",adelay={track['start'] * (48000 // FPS)}S:all=1" + label)
        inputs.append(label)
    filters.append(''.join(inputs) + f'amix=inputs={len(inputs)}:duration=first:normalize=0,'
                   'alimiter=limit=0.94:level=false:latency=true[mix]')
    return args, ';\n'.join(filters)
