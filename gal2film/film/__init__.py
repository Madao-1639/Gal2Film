"""剪辑层：按帧安排镜头、字幕与音轨，不依赖游戏指令。"""
from .common import FPS, SIZE, number
from .monologue import skip_monologue
from .timeline import build_timeline, schedule
from .captions import ASS, clock, subtitles, wrap
