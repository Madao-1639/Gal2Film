import re
import struct

from .config import lng, ws2


def decode_script(raw):
    return instructions(ws2.decode(raw))


def layer_order(raw):
    """解析 LAYER_ORDER.ws2 中的 0x3f 槽位表，返回从底到顶的小写槽名序列。"""
    data = ws2.decode(raw)
    if len(data) < 2 or data[0] != 0x3f:
        raise ValueError('LAYER_ORDER.ws2 缺少 0x3f 槽位表')
    count = data[1]
    pos = 2
    slots = []
    for _ in range(count):
        end = data.find(b'\0', pos)
        if end < 0:
            raise ValueError('LAYER_ORDER.ws2 槽名未结束')
        slots.append(data[pos:end].decode('cp932', 'replace').lower())
        pos = end + 1
    return tuple(slots)


# 本作 WS2：z 为 NUL 串，* 为 u8 计数的 u16 数组，其他字段按小端 struct 解读。
# 单独保留 2e 前缀；39 的数组长度不限定为 1 或 4。分支不能线性展开。
LAYOUT = {
    0x00: '', 0x04: 'z', 0x07: 'z', 0x09: 'BHf', 0x0b: 'HB', 0x0c: 'HB*', 0x0e: 'HHB',
    0x11: 'zBf', 0x12: 'zBz', 0x14: 'IzzB', 0x15: 'zB', 0x16: 'BB', 0x18: 'Bz',
    0x1b: 'B', 0x1c: 'zzHB', 0x1d: 'H', 0x1e: 'zz17x', 0x1f: 'zf',
    0x28: 'zz22s', 0x29: 'zf', 0x2a: 'zfH', 0x2e: '',
    0x33: 'zzBB', 0x34: 'zzBB', 0x35: 'zzBBB', 0x36: 'z30x', 0x37: 'z',
    0x39: 'zBB*', 0x3a: 'zBB', 0x3b: 'zz38x', 0x3c: 'z', 0x3d: 'H', 0x3e: '',
    0x41: 'zB', 0x42: 'zH', 0x43: 'z', 0x44: 'zzB', 0x45: 'zH4f',
    0x46: 'zHB4f', 0x47: 'zzHBB5fHf', 0x48: 'zzHBBz', 0x49: 'zzz', 0x52: 'zz11xz',
    0x56: 'z67xzHzzf', 0x57: 'zH', 0x58: 'zz', 0x5b: 'zHB', 0x5c: 'z',
    0x64: 'B', 0x65: 'HBffBz', 0x66: 'z', 0x67: 'BBH5fB', 0x68: 'B', 0x6b: 'zz',
    0x6e: 'zz', 0x6f: 'z', 0x73: 'zzH', 0x75: 'zz', 0x80: 'z', 0xf0: 'B',
}


class BranchRequired(ValueError):
    """未选择路线，不能按字节顺序串接分支。"""


def instructions(data):
    pos = 0
    while pos < len(data):
        start = pos
        op = data[pos]
        pos += 1
        if op == 0xff and pos + 8 == len(data):
            return
        if op in (1, 2, 6, 15):
            raise BranchRequired(f'0x{start:x} 遇到分支 0x{op:02x}，需要指定路线，不能线性展开')
        if op not in LAYOUT:
            raise ValueError(f'0x{start:x} 不支持的指令 0x{op:02x} 或脚本尾表不匹配')
        args = []
        for part in re.findall(r'z|\*|[^z*]+', LAYOUT[op]):
            if part == 'z':
                end = data.find(b'\0', pos)
                if end < 0:
                    raise ValueError(f'0x{start:x} 字符串未结束')
                args.append(data[pos:end].decode('cp932', 'replace'))
                pos = end + 1
            elif part == '*':
                count, = struct.unpack_from('<B', data, pos)
                args.append(list(struct.unpack_from(f'<{count}H', data, pos + 1)))
                pos += 1 + 2 * count
            else:
                args.extend(struct.unpack_from('<' + part, data, pos))
                pos += struct.calcsize('<' + part)
        yield start, op, args
    raise ValueError('WS2 缺少结束标记和尾表')


def candidates(archives):
    """配对脚本全部保留；未配对脚本只探测到第一句对白。"""
    for name in sorted(archives.index):
        if not name.endswith('.ws2'):
            continue
        script = name[:-4]
        if script + '.lng' in archives.index:
            yield script, 'lng'
            continue
        raw = archives.read(name)
        try:
            if any(op == 0x14 for _, op, _ in decode_script(raw)):
                yield script, 'ws2'
        except (ValueError, struct.error):
            continue


def translations(raw):
    # 官中个别成员在长度表覆盖范围外有尾部填充，绝不补齐截断的正文。
    count, = struct.unpack_from('<I', raw)
    end = 4 + 2 * count + sum(struct.unpack_from(f'<{count}H', raw, 4))
    return lng.parse_lng(raw[:end], 0x88)


def clean(text):
    text = re.sub(r'%(?:LC|XS[0-9]+|[KPN])|\\d[0-9.]+\\d', '', text)
    text = re.sub(r'\{([^{}:]+):[^{}]*\}', r'\1', text)
    text = re.sub(r'(?<=[a-zA-Z,.!?;:])\\n(?=[a-zA-Z])', ' ', text)
    text = text.replace(r'\n', '').strip()
    if text.startswith('「') and text.endswith('」'):
        text = text[1:-1].strip()
    return text
