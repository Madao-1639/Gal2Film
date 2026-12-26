"""只读审计全部 KiriKiri 剧情脚本及其素材引用。"""
import struct

from .archives import KrkrArchives
from .config import psb
from .scene import BranchRequired, plan


def audit(assets: KrkrArchives) -> dict:
    summary = dict(ok=0, branch=0, failed=0, rows=0, notes_rows=0,
                   no_layers_rows=0, missing_resources=0)
    scripts = {}
    all_missing = set()
    for script, source in assets.list_scripts('zh-CN'):
        try:
            project = plan(assets, script, 'zh-CN', 0, None)
        except BranchRequired as exc:
            summary['branch'] += 1
            scripts[script] = dict(status='branch', text_source=source, error=str(exc))
            continue
        except (OSError, ValueError, TypeError, KeyError, IndexError, struct.error, psb.PsbError) as exc:
            summary['failed'] += 1
            scripts[script] = dict(status='failed', text_source=source, error=type(exc).__name__)
            continue

        cuts = project['cuts']
        counts = dict(rows=project['rows'], notes_rows=sum(bool(c.get('notes')) for c in cuts),
                      no_layers_rows=sum(not c['layers'] for c in cuts))
        missing = set()
        for cut in cuts:
            files = [cut['music'], *cut['voices']]
            for stage in cut.get('intro', ()):
                files.append(stage['music'])
                files.extend(layer['file'] for layer in stage['layers'])
            files.extend(layer['file'] for layer in cut['layers'])
            files.extend(sound.get('file', '') for sound in cut['sounds'])
            missing.update(file for file in files if file and not file.startswith('__solid_')
                           and not assets.has_asset(file))
        scripts[script] = dict(status='ok', text_source=project['text_source'], **counts,
                               missing_resources=sorted(missing))
        summary['ok'] += 1
        for key, count in counts.items():
            summary[key] += count
        all_missing.update(missing)
    summary['missing_resources'] = len(all_missing)
    return dict(summary=summary, scripts=scripts)
