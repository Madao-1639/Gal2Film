import math

from .common import FPS, number
from .pictures import build_pictures
from .project import Project
from .sound import apply_sound


def schedule(project: Project, probe):
    """保留原画面与混音窗口接口；导演版字幕和事件来源使用 build_timeline。"""
    timeline = build_timeline(project, probe)
    for track in timeline['tracks']:
        track.pop('source')
    return timeline['shots'], timeline['tracks']


def build_timeline(project: Project, probe) -> dict:
    """先固定画面时基，再校验字幕和音频的全片边界。"""
    directed = 'director_version' in project
    version = project.get('director_version')
    if directed and (type(version) is not int or version != 1):
        raise ValueError(f'不支持的 director_version: {version!r}')

    def shift(item, key):
        if not directed:
            return 0
        value = item.get(key, 0)
        if type(value) not in (int, float) or not -600 <= value <= 600:
            raise ValueError(f'{key} 必须为 -600 至 600 秒')
        return round(value * FPS)

    cps = number(project['cps'], 0.1, 100)
    shots, captions, events = [], [], []
    frame = 0
    if not project['cuts']:
        raise ValueError('没有选中镜头')
    for cut in project['cuts']:
        lead = round(FPS * number(cut['dissolve']))
        at = frame + lead
        voice_time = max((probe(file) for file in cut['voices']), default=0)
        minimum = max(voice_time, 1.1, len(cut['text']) / cps)
        duration = number(cut.get('duration', minimum), 1 / FPS)
        if not directed and duration < voice_time:
            raise ValueError(f"行 {cut['row']} 时长不足，语音需 {voice_time:.3f} 秒")
        off = at + math.ceil(duration * FPS)
        end = off + round(number(cut['pause']) * FPS)
        shots.append(dict(cut=cut, start=frame, at=at, off=off, end=end))
        if cut['text'].strip():
            delta = shift(cut, 'subtitle_offset')
            captions.append(dict(shots[-1], at=at + delta, off=off + delta))
        events.append((frame, 'music', cut, None))
        for index, sound in enumerate(cut['sounds']):
            events.append((frame + shift(sound, 'offset'), 'se', cut, index))
        if cut['voices']:
            events.append((at + shift(cut, 'voice_offset'), 'voice', cut, voice_time))
        frame = end

    previous = 0
    for caption in captions:
        row = caption['cut']['row']
        if caption['at'] < 0 or caption['off'] > frame:
            raise ValueError(f'行 {row} 字幕越界')
        if caption['at'] < previous:
            raise ValueError(f'行 {row} 字幕倒序或重叠')
        previous = caption['off']
    tracks, diagnostics, voices = _audio(events, frame)
    if directed and 'sound' in project:
        apply_sound(project['sound'], tracks, voices, frame)
    pictures = build_pictures(shots, project.get('join_camera', False)) if directed else shots
    return dict(shots=shots, pictures=pictures, captions=captions, tracks=tracks, diagnostics=diagnostics)


def _audio(events, frame):
    tracks, diagnostics = [], []
    voices = []
    active = {}

    def stop(slot, fade, when):
        track = active.pop(slot, None)
        if track is not None:
            track.update(stop=when, fade=number(fade))

    # 稳定排序保留同帧的镜头顺序及镜头内的事件顺序。
    for when, kind, cut, detail in sorted(events, key=lambda event: event[0]):
        row = cut['row']
        source = dict(row=row)
        if not 0 <= when < frame:
            raise ValueError(f'行 {row} {kind} 入点越界：{when}')
        if kind == 'voice':
            natural_end = when + math.ceil(detail * FPS)
            voices.append((when, natural_end))
            if natural_end > frame:
                raise ValueError(f'行 {row} 语音在片尾截断')
            for voice in cut['voices']:
                tracks.append(dict(kind=kind, file=voice, start=when, source=source))
            continue
        if kind == 'music':
            slot = 'music'
            file = cut['music']
            if file == active.get(slot, {}).get('file', ''):
                continue
            stop(slot, cut['music_fade'], when)
            if not file:
                continue
        else:
            event = cut['sounds'][detail]
            slot = 'se:' + event['slot']
            for key in list(active):
                if key == slot or (slot == 'se:*' and key.startswith('se:')):
                    stop(key, event.get('stop', 0), when)
            if 'file' not in event:
                continue
            file = event['file']
            source.update(event=detail, slot=event['slot'])
        active[slot] = dict(kind=kind, file=file, start=when, source=source)
        tracks.append(active[slot])
    for track in tracks:
        fade = track.get('fade', 0.5 if track['kind'] == 'music' else 0)
        stop_at = min(frame, track.get('stop', frame) + round(fade * FPS))
        track['length'] = (stop_at - track['start']) / FPS
        track['fade'] = min(track['length'], fade)
        if not track['length'] and track['kind'] == 'se':
            diagnostics.append(dict(code='se_zero_length', file=track['file'],
                                    frame=track['start'], **track['source']))
    return [t for t in tracks if t['length'] > 0], diagnostics, voices
