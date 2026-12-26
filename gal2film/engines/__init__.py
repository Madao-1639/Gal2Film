from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from PIL import Image

if TYPE_CHECKING:
    from gal2film.film.project import Project


class AssetSource(Protocol):
    def read(self, name: str) -> bytes: ...
    def image(self, name: str, frames: tuple[int, ...]) -> Image.Image: ...


class GameSession(Protocol):
    assets: AssetSource

    def list_scripts(self) -> list[str]: ...
    def audit(self) -> dict: ...
    def plan(self, script: str, lang: str, start: int, end: int | None) -> "Project": ...


ENGINES = {
    'advhd': ('advhd.imhhw-steam', 'gal2film.engines.advhd'),
    'krkr': ('krkr.mashiro-fhd-steam', 'gal2film.engines.krkr'),
}
DEFAULT_ENGINE = 'advhd'


def engine_for_profile(profile: str | None) -> str:
    for key, (registered, _) in ENGINES.items():
        if registered == profile:
            return key
    raise ValueError(f'未知游戏配置 profile: {profile!r}')


def open_game(engine: str, game: Path | None) -> GameSession:
    if engine not in ENGINES:
        raise ValueError(f'未知引擎: {engine}')
    profile, module = ENGINES[engine]
    adapter = import_module(module)
    if adapter.PROFILE != profile:
        raise ValueError(f'引擎 {engine} 的 profile 与注册表不匹配')
    return adapter.open_game(game)
