import os
from pathlib import Path
import sys

WORKSPACE = Path(__file__).resolve().parents[4]
_root = os.getenv('GALREV_ROOT', str(WORKSPACE / 'GalRevserse/GalRev'))
sys.path.insert(0, _root)
try:
    from galrev.krkr import hxv4, hxv4hash, psb, scn, tlg, xp3
except ModuleNotFoundError as exc:
    if exc.name != 'galrev' and not (exc.name or '').startswith('galrev.'):
        raise
    raise ModuleNotFoundError(
        f'找不到 GalRev 的 KiriKiri 模块，请将 GALREV_ROOT 指向包含 galrev 包的源码目录（当前：{_root}）',
        name=exc.name,
    ) from exc
finally:
    sys.path.remove(_root)

PROFILE = 'krkr.mashiro-fhd-steam'
DEFAULT_GAME = Path(r'E:\SteamLibrary\steamapps\common\MashiroiroSymphonyFHD')


def resolve_hxv4_profile(game: Path) -> Path | None:
    """定位当前游戏构建对应的 Hxv4 密钥与 DRIP 配置。"""
    configured = os.getenv('GAL2FILM_KRKR_HXV4_PROFILE')
    if configured:
        path = Path(configured)
        return path if path.is_file() else None

    local = game / 'hxv4_profile.json'
    if local.is_file():
        return local

    bundled = WORKSPACE / ('MashiroiroSymphonyFHD/MashiroiroSymphonyFHD_Retranslation_Patch/'
                           'resource/hxv4/profile_live.json')
    return bundled if bundled.is_file() else None
