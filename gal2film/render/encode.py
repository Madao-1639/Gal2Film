from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING
import os
import shutil
import subprocess
import tempfile

from ..film import FPS, SIZE
from .mix import audio, audio_files
from .prepare import prepare
from .video import frames

if TYPE_CHECKING:
    from ..engines import AssetSource
    from ..film.project import Project


def render(project: "Project", assets: "AssetSource", output: Path, burn: bool = False):
    if output.suffix.lower() != '.mp4':
        raise ValueError('视频输出必须是 .mp4 文件')
    sidecar = output.with_suffix('.srt')
    if burn and sidecar.exists():
        raise ValueError(f'同名 SRT 已存在：{sidecar}，请更换输出文件名以避免字幕重叠')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        raise ValueError('PATH 中需要 ffmpeg 和 ffprobe')
    output.parent.mkdir(parents=True, exist_ok=True)
    with ExitStack() as staged, tempfile.TemporaryDirectory(dir=output.parent) as temp:
        def stage(suffix):
            # 在输出目录直接创建，使 Windows 成品继承该目录的 ACL。
            fd, name = tempfile.mkstemp(dir=output.parent, suffix=suffix)
            path = Path(name)
            staged.callback(path.unlink, missing_ok=True)
            os.close(fd)
            return path
        work = Path(temp).resolve()
        extract, probe = audio_files(work, assets)
        timeline, (srt, ass) = prepare(project, probe)
        pictures, tracks = timeline['pictures'], timeline['tracks']
        seconds = pictures[-1]['end'] / FPS
        if not burn:
            srt_stage = stage('.srt')
            srt_stage.write_text(srt, encoding='utf-8')
        args, graph = audio(tracks, project['gain'], seconds, extract, probe=probe)
        (work / 'audio.txt').write_text(graph, encoding='utf-8')
        mp4_stage = stage('.mp4')
        cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
               '-s', f'{SIZE[0]}x{SIZE[1]}', '-r', str(FPS), '-i', 'pipe:0', *args,
               '-/filter_complex', 'audio.txt', '-map', '0:v:0', '-map', '[mix]']
        if burn and srt:
            (work / 'film.ass').write_text(ass, encoding='utf-8')
            cmd += ['-vf', 'ass=film.ass']
        cmd += ['-c:v', 'libx264', '-crf', '17', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                '-b:a', '192k', '-movflags', '+faststart', str(mp4_stage)]
        with subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE) as proc:
            try:
                for block in frames(pictures, assets):
                    proc.stdin.write(block)
                proc.stdin.close()
                if proc.wait():
                    raise ValueError(f'FFmpeg 编码失败：{proc.returncode}')
            except BaseException:
                proc.kill()
                raise
        mp4_stage.replace(output)
        if not burn:
            srt_stage.replace(sidecar)
        result = dict(output=str(output), seconds=round(seconds, 3), frames=pictures[-1]['end'],
                      tracks=len(tracks), notes=sum(len(c.get('notes', [])) for c in project['cuts']))
        if timeline['diagnostics']:
            result['diagnostics'] = timeline['diagnostics']
        return result
