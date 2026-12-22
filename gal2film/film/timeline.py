import math

from .common import FPS, number
from .pictures import build_pictures
from .motion import stage_frames
from .project import Project
from .sound import apply_sound


def _timing(cut, cps, probe):
    voice_time = max((probe(file) for file in cut['voices']), default=0)
    chars = cut['chars'] if 'chars' in cut else len(cut['text'])
    duration = number(cut.get('duration', max(voice_time, 1.1, chars / cps)), 1 / FPS)
    return (round(FPS * number(cut['dissolve'])), duration,
            round(FPS * number(cut['pause'])), voice_time)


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
    shots, captions, events, visuals = [], [], [], []
    has_stages = False
    frame = 0
    if not project['cuts']:
        raise ValueError('没有选中镜头')
    origins = {}
    elapsed = 0
    for prior in reversed(project.get('preroll', ())):
        lead, duration, pause, _ = _timing(prior, cps, probe)
        elapsed += lead + math.ceil(duration * FPS) + pause
        elapsed += prior.get('extra_frames', 0)
        origins.update((key, -elapsed + prior.get('offsets', {}).get(key, 0)) for key in prior['starts'])
    for cut in project['cuts']:
        lead, duration, pause, voice_time = _timing(cut, cps, probe)
        cursor = frame
        sound_index = 0

        def checkpoint(stage, stop_index):
            nonlocal sound_index
            if not sound_index <= stop_index <= len(cut['sounds']):
                raise ValueError(f"行 {cut['row']} 音效边界无效")
            events.append((cursor, 'music', dict(row=cut['row'], music=stage['music'],
                                                 music_fade=stage.get('music_fade', 0)), None))
            for index in range(sound_index, stop_index):
                events.append((cursor + shift(cut['sounds'][index], 'offset'), 'se', cut, index))
            sound_index = stop_index

        for stage in cut.get('intro', ()):
            has_stages = True
            checkpoint(stage, stage['sound_count'])
            finish = cursor + stage_frames(stage)
            if finish > cursor:
                visuals.append(dict(cut=dict(stage, row=cut['row']), start=cursor,
                                    at=cursor + round(FPS * stage['dissolve']), off=finish, end=finish))
            cursor = finish
        main_start = cursor
        if 'landing' in cut:
            has_stages = True
            checkpoint(cut['landing'], cut['landing']['sound_count'])
            cursor += lead
        checkpoint(cut, len(cut['sounds']))
        hold_frames = round(FPS * number(cut.get('hold', 0)))
        if hold_frames:
            has_stages = True
        at = main_start + lead + hold_frames
        if not directed and duration < voice_time:
            raise ValueError(f"行 {cut['row']} 时长不足，语音需 {voice_time:.3f} 秒")
        off = at + math.ceil(duration * FPS)
        end = off + pause
        shots.append(dict(cut=cut, start=frame, at=at, off=off, end=end))
        if cut['text'].strip():
            delta = shift(cut, 'subtitle_offset')
            captions.append(dict(shots[-1], at=at + delta, off=off + delta))
        visuals.append(dict(shots[-1], start=main_start, at=main_start + lead))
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
    if directed:
        pictures = build_pictures(visuals, project.get('join_camera', False))
    else:
        pictures = visuals if has_stages else shots
    if origins:
        if pictures is shots:
            pictures = [dict(shots[0], origins=origins), *shots[1:]]
        else:
            pictures[0]['origins'] = origins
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
