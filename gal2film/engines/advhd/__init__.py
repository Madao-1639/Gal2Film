from pathlib import Path
from typing import TYPE_CHECKING

from .archives import Archives
from .audit import audit
from .config import DEFAULT_GAME, PROFILE, WORKSPACE, pna
from .pna_composite import composite_pna
from .scene import plan, scenes
from .ws2 import BranchRequired, LAYOUT, candidates, clean, instructions, translations

if TYPE_CHECKING:
    from gal2film.film.project import Project


class Game:
    def __init__(self, assets: Archives):
        self.assets = assets

    def list_scripts(self) -> list[str]:
        return sorted(script.upper() for script, _ in candidates(self.assets))

    def audit(self) -> dict:
        return audit(self.assets)

    def plan(self, script, lang, start, end) -> 'Project':
        return plan(self.assets, script, lang, start, end)


def open_game(game: Path | None) -> Game:
    return Game(Archives(DEFAULT_GAME if game is None else game))
