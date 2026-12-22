import os
from pathlib import Path
import sys

WORKSPACE = Path(__file__).resolve().parents[4]
_root = os.getenv('GALREV_ROOT', str(WORKSPACE / 'GalRevserse/GalRev'))
sys.path.insert(0, _root)
try:
    from galrev.advhd import arcstream, lng, pna, ws2
except ModuleNotFoundError as exc:
    if exc.name not in ('galrev', 'galrev.advhd'):
        raise
    raise ModuleNotFoundError(
        f'找不到 GalRev 的 AdvHD 模块，请将 GALREV_ROOT 指向包含 galrev 包的源码目录（当前：{_root}）',
        name=exc.name,
    ) from exc
finally:
    sys.path.remove(_root)

DEFAULT_GAME = WORKSPACE / 'If_My_Heart_Had_Wings/If_My_Heart_Had_Wings_Content_Restoration_Patch/backup'
PROFILE = 'advhd.imhhw-steam'
