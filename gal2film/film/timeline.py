import math

from .common import FPS, number
from .project import Project


def schedule(project: Project, probe):
    """入点先转场再起声。停顿独立于字幕，时长一律向上取整，禁止截断语音。"""
    cps = number(project['cps'], 0.1, 100)
    shots, tracks = [], []
    active = {}
    frame = 0

    def stop(slot, fade):
        track = active.pop(slot, None)
        if track is not None:
            track.update(stop=frame, fade=number(fade))

    def play(kind, file, at, slot=None):
        track = dict(kind=kind, file=file, start=at)
        tracks.append(track)
        if slot is not None:
            active[slot] = track

    if not project['cuts']:
        raise ValueError('没有选中镜头')
    for cut in project['cuts']:
        lead = round(FPS * number(cut['dissolve']))
        at = frame + lead
        voice_time = max((probe(file) for file in cut['voices']), default=0)
        minimum = max(voice_time, 1.1, len(cut['text']) / cps)
        duration = number(cut.get('duration', minimum), 1 / FPS)
        if duration < voice_time:
            raise ValueError(f"行 {cut['row']} 时长不足，语音需 {voice_time:.3f} 秒")
        off = at + math.ceil(duration * FPS)
        end = off + round(number(cut['pause']) * FPS)
        shots.append(dict(cut=cut, start=frame, at=at, off=off, end=end))
        if cut['music'] != active.get('music', {}).get('file', ''):
            stop('music', cut['music_fade'])
            if cut['music']:
                play('music', cut['music'], frame, 'music')
        for event in cut['sounds']:
            slot = 'se:' + event['slot']
            for key in list(active):
                if key == slot or (slot == 'se:*' and key.startswith('se:')):
                    stop(key, event.get('stop', 0))
            if 'file' in event:
                play('se', event['file'], frame, slot)
        for voice in cut['voices']:
            play('voice', voice, at)
        frame = end
    for track in tracks:
        fade = track.get('fade', 0.5 if track['kind'] == 'music' else 0)
        stop_at = min(frame, track.get('stop', frame) + round(fade * FPS))
        track['length'] = (stop_at - track['start']) / FPS
        track['fade'] = min(track['length'], fade)
    return shots, [t for t in tracks if t['length'] > 0]
