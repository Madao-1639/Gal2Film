"""各引擎与剪辑层共用的镜头表 JSON 契约。"""
from typing import NotRequired, TypedDict


class Gain(TypedDict):
    voice: float
    music: float
    se: float


class Sound(TypedDict):
    slot: str
    file: NotRequired[str]
    stop: NotRequired[float]


class Layer(TypedDict):
    file: str
    frames: list[int]
    x: float
    y: float
    scale: list[float]
    opacity: float
    slot: NotRequired[str]
    position_source: NotRequired[str]


class Cut(TypedDict):
    row: int
    text: str
    voices: list[str]
    music: str
    music_fade: float
    sounds: list[Sound]
    layers: list[Layer]
    dissolve: float
    pause: float
    speaker: NotRequired[str]
    offset: NotRequired[int]
    notes: NotRequired[list[str]]
    monologue: NotRequired[bool]
    duration: NotRequired[float]
    zoom: NotRequired[list[float]]
    black: NotRequired[bool]


class Project(TypedDict):
    profile: str
    script: str
    lang: str
    text_source: NotRequired[str]
    rows: int
    cps: float
    gain: Gain
    cuts: list[Cut]
    skipped_rows: NotRequired[list[int]]
