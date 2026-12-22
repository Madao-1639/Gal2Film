import re
import textwrap

from .common import FPS
from .monologue import is_monologue


def clock(frame, ass=False):
    units = 100 if ass else 1000
    seconds, fraction = divmod(round(frame * units / FPS), units)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if ass:
        return f'{hours}:{minutes:02}:{seconds:02}.{fraction:02}'
    return f'{hours:02}:{minutes:02}:{seconds:02},{fraction:03}'


def wrap(text, width):
    if re.search(r'[\u3000-\u9fff]', text):
        result = []
        while len(text) > width:
            # 优先在标点后断句，避免句号等落在下一行开头。
            split = width
            for i in range(width, width // 2, -1):
                if text[i - 1] in '，。！？、；… ':
                    split = i
                    break
            while split < len(text) and text[split] in '，。！？、；…」”':
                split += 1
            result.append(text[:split].strip())
            text = text[split:].strip()
        return result + ([text] if text else [])
    return textwrap.wrap(text, width=width * 2)


ASS = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Film,Microsoft YaHei,43,&H00F8FAFF,&H00FFFFFF,&H20101014,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,55,55,48,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''


def _pages(text, dialogue):
    left = right = ''
    if dialogue:
        text = text.strip()
        left, right = '「」'
        for opening, closing in ('「」', '『』', '“”', '‘’', '""', "''"):
            if len(text) >= 2 and text.startswith(opening) and text.endswith(closing):
                left, right = opening, closing
                text = text[1:-1]
                break
    # 先按正文折行、计时，再给每页加引号，避免影响英文宽度和分页时间。
    lines = [line for part in text.splitlines() if part.strip() for line in wrap(part, 23)] or ['']
    for i in range(0, len(lines), 2):
        body = '\n'.join(lines[i:i + 2])
        yield left + body + right, max(1, len(body))


def subtitles(shots):
    srt, ass = [], [ASS]
    visible = [(shot, is_monologue(shot['cut'])) for shot in shots if shot['cut']['text'].strip()]
    mixed = len({kind for _, kind in visible}) == 2
    for shot, monologue in visible:
        pages = list(_pages(shot['cut']['text'], mixed and not monologue))
        total = sum(weight for _, weight in pages)
        cursor = start = shot['at']
        done = 0
        for page, weight in pages:
            done += weight
            end = start + round((shot['off'] - start) * done / total)
            if end <= cursor:
                raise ValueError('字幕过长，请拆分镜头或延长 duration')
            srt.append(f'{len(srt)+1}\n{clock(cursor)} --> {clock(end)}\n{page}\n\n')
            safe = page.replace('\\', '＼').replace('{', '｛').replace('}', '｝').replace('\n', r'\N')
            ass.append(f'Dialogue: 0,{clock(cursor, True)},{clock(end, True)},Film,,0,0,0,,{safe}\n')
            cursor = end
    return ''.join(srt), ''.join(ass)
