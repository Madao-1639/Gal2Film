"""各引擎与剪辑层共用的镜头表 JSON 契约。"""
from typing import Literal, NotRequired, TypedDict


class Gain(TypedDict):
    voice: float
    music: float
    se: float


class Sound(TypedDict):
    offset: NotRequired[float]
    slot: str
    file: NotRequired[str]
    stop: NotRequired[float]


class Level(TypedDict):
    time: float
    gain: float


class Ducking(TypedDict, total=False):
    gain: float
    attack: float
    hold: float
    release: float


class Ambience(TypedDict):
    file: str
    start: float
    end: float
    gain: NotRequired[float]
    fade_in: NotRequired[float]
    fade_out: NotRequired[float]


class SoundDesign(TypedDict, total=False):
    envelopes: dict[Literal['music', 'voice', 'se', 'ambience'], list[Level]]
    ducking: Ducking
    ambience: list[Ambience]
    crossfade: float


class Layer(TypedDict):
    file: str
    frames: list[int]
    x: float
    y: float
    scale: list[float]
    opacity: float
    slot: NotRequired[str]
    position_source: NotRequired[str]


class CameraKeyframe(TypedDict):
    t: float
    x: float
    y: float
    zoom: float
    ease: NotRequired[Literal['linear', 'smooth', 'in', 'out']]


class Plane(TypedDict, total=False):
    x: float
    y: float
    scale: float
    parallax: float


class Focus(TypedDict):
    slot: str
    x: NotRequired[float]
    y: NotRequired[float]


class Scene(TypedDict):
    camera: list[CameraKeyframe]
    layers: NotRequired[dict[str, Plane]]
    focus: NotRequired[Focus]


class PictureShot(TypedDict):
    at: float
    visual_row: int
    layers: list[Layer]
    black: bool
    camera: NotRequired[list[CameraKeyframe]]
    scene: NotRequired[Scene]
    dissolve: NotRequired[float]


class Cut(TypedDict):
    camera: NotRequired[list[CameraKeyframe]]
    scene: NotRequired[Scene]
    shots: NotRequired[list[PictureShot]]
    voice_offset: NotRequired[float]
    subtitle_offset: NotRequired[float]
    visual_row: NotRequired[int]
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
    director_version: NotRequired[Literal[1]]
    sound: NotRequired[SoundDesign]
    join_camera: NotRequired[bool]
    profile: str
    script: str
    lang: str
    text_source: NotRequired[str]
    rows: int
    cps: float
    gain: Gain
    cuts: list[Cut]
    skipped_rows: NotRequired[list[int]]
