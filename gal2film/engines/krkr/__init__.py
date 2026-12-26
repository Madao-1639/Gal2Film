from pathlib import Path
from typing import TYPE_CHECKING

from .archives import KrkrArchives
from .config import DEFAULT_GAME, PROFILE

if TYPE_CHECKING:
    from gal2film.film.project import Project


class Game:
    def __init__(self, assets: KrkrArchives):
        self.assets = assets

    def list_scripts(self) -> list[str]:
        return sorted(name for name, _ in self.assets.list_scripts('zh-CN'))

    def audit(self) -> dict:
        from .audit import audit
        return audit(self.assets)

    def plan(self, script, lang, start, end) -> 'Project':
        from .scene import plan
        return plan(self.assets, script, lang, start, end)


def open_game(game: Path | None) -> Game:
    return Game(KrkrArchives(DEFAULT_GAME if game is None else game))


__all__ = ['PROFILE', 'open_game', 'Game', 'KrkrArchives']
