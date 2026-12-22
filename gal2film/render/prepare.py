"""排程和字幕校验由预览和导出共用；预览不解码画面。"""
import math
from pathlib import Path
import tempfile
from typing import TYPE_CHECKING

from ..film import FPS, build_timeline, subtitles
from ..film.monologue import is_monologue
from ..film.project import Project
from .mix import audio_files

if TYPE_CHECKING:
    from ..engines import AssetSource


def prepare(project: Project, probe):
    timeline = build_timeline(project, probe)
    return timeline, subtitles(timeline['captions'])


def _picture_info(picture):
    cut = picture['cut']
    return dict(row=cut['row'], visual_row=cut.get('visual_row', cut['row']),
                start=picture['start'], at=picture['at'], end=picture['end'],
                camera_start=picture.get('camera_start', picture['start']),
                camera_end=picture.get('camera_end', picture['end']),
                camera=picture.get('camera'), scene=picture.get('scene'),
                zoom=None if 'camera' in picture or 'scene' in picture else cut.get('zoom', [1, 1]),
                black=cut.get('black', False), layers=cut['layers'])


def analyze(project: Project, assets: 'AssetSource') -> dict:
    with tempfile.TemporaryDirectory() as temp:
        _, probe = audio_files(Path(temp), assets)
        timeline, _ = prepare(project, probe)
        for track in timeline['tracks']:
            # 混音窗口可长于非循环素材，不能把窗口末尾当作语音或 SE 的自然结束点。
            seconds = probe(track['file'])
            frames = round(track['length'] * FPS)
            if track['kind'] not in ('music', 'ambience'):
                frames = min(frames, math.ceil(seconds * FPS))
            track.update(asset_seconds=seconds, end=track['start'] + frames)

    captions = iter(timeline['captions'])
    shots = []
    for shot in timeline['shots']:
        cut = shot['cut']
        interval = None
        if cut['text'].strip():
            caption = next(captions)
            interval = dict(at=caption['at'], off=caption['off'])
        shots.append(dict(row=cut['row'], speaker=cut.get('speaker', ''), text=cut['text'],
                          monologue=is_monologue(cut), visual_row=cut.get('visual_row', cut['row']),
                          start=shot['start'], at=shot['at'], off=shot['off'], end=shot['end'],
                          subtitle=interval, layers=[layer['file'] for layer in cut['layers']],
                          zoom=cut.get('zoom', [1, 1]), black=cut.get('black', False),
                          voices=cut['voices'], music=cut['music'], sounds=cut['sounds'],
                          notes=cut.get('notes', [])))
    return dict(mode='directed' if 'director_version' in project else 'faithful', fps=FPS,
                frames=shots[-1]['end'], shots=shots, tracks=timeline['tracks'],
                pictures=[_picture_info(p) for p in timeline['pictures']],
                gain=project['gain'], diagnostics=timeline['diagnostics'])
