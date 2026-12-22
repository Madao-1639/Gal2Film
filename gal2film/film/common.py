FPS = 24
SIZE = (1280, 720)


def number(value, minimum=0, maximum=600):
    if not isinstance(value, (float, int)) or not minimum <= value <= maximum:
        raise ValueError(f'数值必须在 {minimum} 至 {maximum} 之间：{value!r}')
    return value
