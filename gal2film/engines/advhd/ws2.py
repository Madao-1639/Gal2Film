import re
import struct

from .config import lng, ws2


def decode_script(raw):
    return instructions(ws2.decode(raw), gates=True)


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
    0x00: '', 0x04: 'z', 0x05: '', 0x07: 'z', 0x08: 'B', 0x09: 'BHf',
    0x0a: '6x', 0x0b: 'HB', 0x0c: 'HB*', 0x0e: 'HHB', 0x11: 'zBf', 0x12: 'zBz',
    0x13: '', 0x14: 'IzzB', 0x15: 'zB', 0x16: 'BB', 0x17: '', 0x18: 'Bz', 0x19: '',
    0x1a: 'z', 0x1b: 'B', 0x1c: 'zzHB', 0x1d: 'H', 0x1e: 'zz17x', 0x1f: 'zf',
    0x20: 'zfH', 0x28: 'zz22s', 0x29: 'zf', 0x2a: 'zfH', 0x2e: '', 0x32: 'z',
    0x33: 'zzBB', 0x34: 'zzBB', 0x35: 'zzBBB', 0x36: 'z30x', 0x37: 'z',
    0x38: 'zB', 0x39: 'zBB*', 0x3a: 'zBB', 0x3b: 'zz38x', 0x3c: 'z', 0x3d: 'H',
    0x3e: '', 0x41: 'zB', 0x42: 'zH', 0x43: 'z', 0x44: 'zzB', 0x45: 'zH4f',
    0x46: 'zHB4f', 0x47: 'zzHBB5fHf', 0x48: 'zzHBBz', 0x49: 'zzz', 0x4a: 'zz',
    0x51: 'zz7x', 0x52: 'zz11xz', 0x56: 'z67xzHzzf', 0x57: 'zH',
    0x58: 'zz', 0x5b: 'zHB', 0x5c: 'z', 0x64: 'B', 0x65: 'HBffBz', 0x66: 'z',
    0x67: 'BBH5fB', 0x68: 'B', 0x6b: 'zz', 0x6e: 'zz', 0x6f: 'z', 0x73: 'zzH',
    0x71: '', 0x75: 'zz', 0x80: 'z', 0x8f: 'zzBz', 0xc9: 'zz6x', 0xf0: 'B', 0xfb: 'B', 0xfd: '',
}


class BranchRequired(ValueError):
    """未选择路线，不能按字节顺序串接分支。"""


BRANCHES = (1, 2, 6, 15, 0x0f)


def _read_z(data, pos, start):
    end = data.find(b'\0', pos)
    if end < 0:
        raise ValueError(f'0x{start:x} 字符串未结束')
    return data[pos:end].decode('cp932', 'replace'), end + 1


def _read_at(data, start, *, branches):
    pos = start
    op = data[pos]
    pos += 1
    if op in BRANCHES:
        if not branches or op == 0x0f:
            raise BranchRequired(f'0x{start:x} 遇到分支 0x{op:02x}，需要指定路线，不能线性展开')
        if op == 1:
            if pos >= len(data):
                raise BranchRequired(f'0x{start:x} 条件指令截断')
            mode = data[pos]
            if mode == 0:
                if pos + 4 > len(data):
                    raise BranchRequired(f'0x{start:x} 条件指令截断')
                pos += 4
                return start, op, [mode], pos
            if pos + 15 > len(data):
                raise BranchRequired(f'0x{start:x} 条件指令截断')
            vid, val, a, b = struct.unpack_from('<HfII', data, pos + 1)
            return start, op, [mode, vid, val, a, b], pos + 15
        if pos + 4 > len(data):
            raise BranchRequired(f'0x{start:x} 分支指令截断')
        target, = struct.unpack_from('<I', data, pos)
        return start, op, [target], pos + 4
    if op == 0x0e:
        if pos >= len(data):
            raise ValueError(f'0x{start:x} 指令截断')
        size = 14 if data[pos] == 0x00 else 5
        if pos + size > len(data):
            raise ValueError(f'0x{start:x} 指令截断')
        return start, op, [data[pos:pos + size].hex()], pos + size
    if op == 0x40:
        # 第二个操作数只在它是资源文件名时存在（如 LAYERMASK_*.PNG），否则为单串形态。
        name, pos = _read_z(data, pos, start)
        args = [name]
        end = data.find(b'\0', pos, pos + 64)
        if end > pos:
            cand = data[pos:end]
            if b'.' in cand and all(0x20 <= c < 0x7f for c in cand):
                args.append(cand.decode('cp932', 'replace'))
                pos = end + 1
        return start, op, args, pos
    if op == 0x53:
        # 0x40 前缀形态与裸名 + 2 字节尾形态并存。
        if data[pos] == 0x40:
            name, pos = _read_z(data, pos, start)
            return start, op, [name], pos
        name, pos = _read_z(data, pos, start)
        if pos + 2 > len(data):
            raise ValueError(f'0x{start:x} 指令截断')
        return start, op, [name], pos + 2
    if op not in LAYOUT:
        raise ValueError(f'0x{start:x} 不支持的指令 0x{op:02x} 或脚本尾表不匹配')
    args = []
    for part in re.findall(r'z|\*|[^z*]+', LAYOUT[op]):
        if part == 'z':
            text, pos = _read_z(data, pos, start)
            args.append(text)
        elif part == '*':
            count, = struct.unpack_from('<B', data, pos)
            args.append(list(struct.unpack_from(f'<{count}H', data, pos + 1)))
            pos += 1 + 2 * count
        else:
            args.extend(struct.unpack_from('<' + part, data, pos))
            pos += struct.calcsize('<' + part)
    return start, op, args, pos


def _skip_gate(data, start, args, getskip_args):
    """识别 Steam 跳过已读机制：GetMsgSkip 后的双出口都只是 StopMusic。"""
    if len(args) != 5 or len(getskip_args) < 3 or args[0] != 2 or args[1] != getskip_args[2] or args[2] != 1.0:
        return None
    _, _, _, a, b = args
    if not a or not b:
        return None
    try:
        _, fall_op, fall_args, fall_next = _read_at(data, start + 16, branches=True)
        if fall_op != 0x1f:
            return None
        _, jump_op, jump_args, _jump_next = _read_at(data, fall_next, branches=True)
        if jump_op != 0x02 or jump_args[0] != b:
            return None
        _, alt_op, alt_args, alt_next = _read_at(data, a, branches=True)
    except (ValueError, struct.error, IndexError):
        return None
    if alt_op != 0x1f or alt_next != b or alt_args[0] != fall_args[0]:
        return None
    return a


def instructions(data, gates=False):
    pos = 0
    while pos < len(data):
        start = pos
        op = data[pos]
        if op == 0xff and pos + 9 == len(data):
            return
        start, op, args, pos = _read_at(data, start, branches=gates)
        if gates and op == 0x1c and args and isinstance(args[0], str) and args[0].lower() == 'getmsgskip':
            condition = _read_at(data, pos, branches=True)
            if condition[1] == 1:
                target = _skip_gate(data, pos, condition[2], args)
                if target is None:
                    raise BranchRequired(f'0x{pos:x} 遇到分支 0x01，需要指定路线，不能线性展开')
                pos = target
                continue
        if gates and op == 1:
            raise BranchRequired(f'0x{start:x} 遇到分支 0x01，需要指定路线，不能线性展开')
        if gates and op in (2, 6, 15):
            raise BranchRequired(f'0x{start:x} 遇到分支 0x{op:02x}，需要指定路线，不能线性展开')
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
    lens = struct.unpack_from(f'<{count}H', raw, 4)
    end = 4 + 2 * count + sum(lens)
    if end > len(raw):
        raise ValueError('lng length table does not cover payload')
    off = 4 + 2 * count
    key = None
    for length in lens:
        if length < 2 or off + length > end:
            raise ValueError('lng length table does not cover payload')
        tail = raw[off + length - 2:off + length]
        if tail[0] != tail[1]:
            raise ValueError('lng 字符串缺少终止空字节')
        if key is None:
            key = tail[0]
        elif tail[0] != key:
            raise ValueError('lng 字符串密钥不一致')
        off += length
    if off != end:
        raise ValueError('lng length table does not cover payload')
    return lng.parse_lng(raw[:end], 0 if key is None else key)


def clean(text):
    text = re.sub(r'%(?:LC|XS[0-9]+|[KPN])|\\d[0-9.]+\\d', '', text)
    text = re.sub(r'\{([^{}:]+):[^{}]*\}', r'\1', text)
    text = re.sub(r'(?<=[a-zA-Z,.!?;:])\\n(?=[a-zA-Z])', ' ', text)
    text = text.replace(r'\n', '').strip()
    if text.startswith('「') and text.endswith('」'):
        text = text[1:-1].strip()
    return text
