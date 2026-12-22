"""复用成片的画面排程和取景，只合成指定页的采样帧。"""
from pathlib import Path
import tempfile

from PIL import Image, ImageDraw

from ..film import SIZE
from ..film.project import Project
from .mix import audio_files
from .prepare import prepare
from .video import frames

PAGE_SIZE = 10
TILE = (320, 180)


def _samples(picture):
    last = picture['end'] - picture['start'] - 1
    return sorted({0, last // 2, last})


def storyboard(project: Project, assets, output: Path, page: int = 1) -> dict:
    if output.suffix.lower() != '.png':
        raise ValueError('分镜预览输出必须是 .png 文件')
    with tempfile.TemporaryDirectory() as temp:
        _, probe = audio_files(Path(temp), assets)
        timeline, _ = prepare(project, probe)
    pictures = timeline['pictures']
    pages = (len(pictures) + PAGE_SIZE - 1) // PAGE_SIZE
    if not 1 <= page <= pages:
        raise ValueError(f'分镜预览页码应为 1 至 {pages}')
    first = (page - 1) * PAGE_SIZE
    selected = pictures[first:first + PAGE_SIZE]
    # 翻页时首镜可能接着上一页溶入；只需上一个镜头的末帧作为底图。
    previous = pictures[first - 1] if first and selected[0]['at'] > selected[0]['start'] else None

    def sample(picture):
        # 前页只登记事件的时间原点，不解码素材。
        if picture['start'] < selected[0]['start'] and picture is not previous:
            return ()
        return _samples(picture)[-1:] if picture is previous else _samples(picture)

    blocks = frames(pictures[:first + len(selected)], assets, sample=sample)
    if previous:
        next(blocks)
    w, h = TILE
    sheet = Image.new('RGB', (3 * (w + 4) + 4, len(selected) * (h + 28) + 4), '#14171e')
    draw = ImageDraw.Draw(sheet)
    rows = []
    for i, picture in enumerate(selected):
        cut = picture['cut']
        row, visual = cut['row'], cut.get('visual_row', cut['row'])
        indices = [picture['start'] + n for n in _samples(picture)]
        rows.append(dict(row=row, visual_row=visual, frames=indices))
        y = i * (h + 28)
        for j, index in enumerate(indices):
            x = 4 + j * (w + 4)
            label = f'#{first+i+1:02}    ROW {row}    IMAGE {visual}    F {index}'
            draw.text((x + 4, y + 7), label, fill='#dce7f5')
            frame = Image.frombytes('RGB', SIZE, next(blocks))
            sheet.paste(frame.resize(TILE, Image.Resampling.LANCZOS), (x, y + 24))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)
    return dict(output=str(output), page=page, pages=pages, pictures=rows)
