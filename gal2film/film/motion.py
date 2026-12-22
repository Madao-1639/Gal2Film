"""仅保留切片前仍在播放的画面事件所需的计时依据，不排入音轨。"""


from .common import FPS, number


def stage_frames(stage):
    return round(FPS * number(stage['dissolve'])) + round(FPS * number(stage.get('hold', 0)))


def visible_origins(cut):
    origins = {}
    frame = 0
    for stage in [*cut.get('intro', ()), cut]:
        for key in motion_ids(stage):
            origins.setdefault(key, frame)
        frame += stage_frames(stage)
    return origins


def motion_ids(cut):
    if 'id' in cut.get('quake', {}):
        yield cut['quake']['id']
    for layer in cut.get('layers', ()):
        if 'movie_id' in layer:
            yield layer['movie_id']
        for anim in layer.get('animations', ()):
            yield anim['id']


def preroll(cuts, start):
    active = set(visible_origins(cuts[start]))
    history = []
    for i in range(start - 1, -1, -1):
        if not active:
            break
        cut = cuts[i]
        active.intersection_update(motion_ids(cut))
        if not active:
            break
        previous = set(motion_ids(cuts[i - 1])) if i else set()
        starts = sorted(active - previous)
        origin = visible_origins(cut)
        history.append(dict(starts=starts, chars=len(cut['text']), voices=cut['voices'],
                            dissolve=cut['dissolve'], pause=cut['pause'],
                            extra_frames=sum(map(stage_frames, cut.get('intro', ()))) + round(FPS * cut.get('hold', 0)),
                            offsets={key: origin[key] for key in starts}))
    return history[::-1]
