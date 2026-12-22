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


class LayerAnimation(TypedDict):
    id: str
    prop: Literal['pos', 'scale', 'opacity', 'rotation']
    from_: NotRequired[object]
    to: object
    duration: float
    delay: NotRequired[float]
    ease: NotRequired[Literal['linear', 'in', 'out']]


class Preroll(TypedDict):
    extra_frames: NotRequired[int]
    offsets: NotRequired[dict[str, int]]
    starts: list[str]
    chars: int
    voices: list[str]
    dissolve: float
    pause: float


class Quake(TypedDict):
    id: NotRequired[str]
    ax: float
    ay: float
    period: float
    count: int


class Layer(TypedDict):
    movie_id: NotRequired[str]
    file: str
    frames: list[int]
    x: float
    y: float
    scale: list[float]
    opacity: float
    slot: NotRequired[str]
    position_source: NotRequired[str]
    rotation: NotRequired[float]
    anchor: NotRequired[Literal['topleft', 'center']]
    filter: NotRequired[str]
    blend: NotRequired[str]
    animations: NotRequired[list[dict]]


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
    filter: str


class Focus(TypedDict):
    slot: str
    x: NotRequired[float]
    y: NotRequired[float]


class Scene(TypedDict):
    camera: list[CameraKeyframe]
    layers: NotRequired[dict[str, Plane]]
    focus: NotRequired[Focus]


class PictureShot(TypedDict):
    quake: NotRequired[Quake]
    at: float
    visual_row: int
    layers: list[Layer]
    black: bool
    camera: NotRequired[list[CameraKeyframe]]
    scene: NotRequired[Scene]
    dissolve: NotRequired[float]


class AudioBoundary(TypedDict):
    music: str
    music_fade: float
    sound_count: int


class Intro(AudioBoundary):
    layers: list[Layer]
    dissolve: float
    hold: float
    quake: NotRequired[Quake]


class Cut(TypedDict):
    intro: NotRequired[list[Intro]]
    landing: NotRequired[AudioBoundary]
    hold: NotRequired[float]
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
    quake: NotRequired[Quake]


class Project(TypedDict):
    preroll: NotRequired[list[Preroll]]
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
