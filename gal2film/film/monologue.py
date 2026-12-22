from copy import deepcopy

from .project import Cut, Project


def is_monologue(cut: Cut) -> bool:
    override = cut.get('monologue')
    if isinstance(override, bool):
        return override
    return bool(cut.get('text', '').strip() and not cut.get('speaker', '').strip()
                and not cut.get('voices'))


def skip_monologue(project: Project) -> Project:
    """过滤无声独白，并将其音效和转场时长交给下一保留镜头。"""
    result = deepcopy(project)
    cuts = []
    skipped_rows = list(result.get('skipped_rows', []))
    pending_sounds = []
    pending_transitions = {}
    transition_keys = ('dissolve', 'music_fade')

    for cut in result['cuts']:
        if is_monologue(cut) and not cut.get('voices'):
            skipped_rows.append(cut['row'])
            pending_sounds.extend(cut.get('sounds', []))
            for key in transition_keys:
                value = cut.get(key)
                if isinstance(value, (int, float)) and value != 0:
                    pending_transitions[key] = value
            continue

        if pending_sounds:
            for stage in cut.get('intro', ()):
                stage['sound_count'] += len(pending_sounds)
            if 'landing' in cut:
                cut['landing']['sound_count'] += len(pending_sounds)
            cut['sounds'] = pending_sounds + cut.get('sounds', [])
            pending_sounds.clear()
        for key, value in pending_transitions.items():
            own = cut.get(key)
            if not (isinstance(own, (int, float)) and own > 0):
                cut[key] = value
        pending_transitions.clear()
        cuts.append(cut)

    if not cuts:
        raise ValueError('跳过独白后没有保留镜头')
    result['cuts'] = cuts
    result['skipped_rows'] = skipped_rows
    return result
