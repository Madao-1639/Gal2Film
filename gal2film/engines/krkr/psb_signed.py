"""保留 GalRev PSB 行为，只修正内嵌整数的有符号解释。"""

import io
import struct
import zlib

from .config import psb


class SignedPsbFile(psb.PsbFile):
    """将 NUMBER_N1..N8 按补码读取，其余对象格式与 GalRev 完全一致。"""

    def _unpack(self, br: io.BytesIO, path: str = '$'):
        pos = br.tell()
        raw_type = br.read(1)
        if not raw_type:
            raise psb.PsbError('unexpected EOF in object')
        t = raw_type[0]
        if t in (psb.NONE, psb.NULL):
            return None
        if t == psb.FALSE:
            return False
        if t == psb.TRUE:
            return True
        if t == psb.NUMBER_N0:
            self._note_int(path, pos, 0, 0)
            return 0
        if psb.NUMBER_N1 <= t <= psb.NUMBER_N8:
            width = t - psb.NUMBER_N0
            raw = br.read(width)
            if len(raw) != width:
                raise psb.PsbError('unexpected EOF')
            value = int.from_bytes(raw, 'little', signed=True)
            self._note_int(path, pos, width, value)
            return value
        if psb.ARRAY_N1 <= t <= psb.ARRAY_N8:
            br.seek(pos)
            return psb._read_array(br)
        if psb.STRING_N1 <= t <= psb.STRING_N4:
            width = t - psb.STRING_N1 + 1
            index = psb._read_le(br, width)
            self._note_str(path, pos, width, index)
            return self.get_string(index)
        if psb.RESOURCE_N1 <= t <= psb.RESOURCE_N4:
            idx = psb._read_le(br, t - psb.RESOURCE_N1 + 1)
            res = self.resources.get(idx)
            if res is None:
                res = self.resources[idx] = psb.PsbResource(idx)
            return res
        if t == psb.FLOAT0:
            return 0.0
        if t == psb.FLOAT:
            return struct.unpack('<f', br.read(4))[0]
        if t == psb.DOUBLE:
            return struct.unpack('<d', br.read(8))[0]
        if t == psb.LIST:
            offsets = psb._read_array(br)
            base = br.tell()
            out = []
            for i, off in enumerate(offsets):
                br.seek(base + off)
                out.append(self._unpack(br, f'{path}[{i}]'))
            br.seek(base)
            return out
        if t == psb.OBJECTS:
            name_refs = psb._read_array(br)
            offsets = psb._read_array(br)
            base = br.tell()
            out = {}
            for i, nref in enumerate(name_refs):
                br.seek(base + offsets[i])
                key = self.names[nref]
                out[key] = self._unpack(br, f'{path}.{key}')
            br.seek(base)
            return out
        if psb.EXTRA_CHUNK_N1 <= t <= psb.EXTRA_CHUNK_N4:
            idx = psb._read_le(br, t - psb.EXTRA_CHUNK_N1 + 1)
            key = ('x', idx)
            res = self.resources.get(key)
            if res is None:
                res = self.resources[key] = psb.PsbResource(idx, True)
            return res
        raise psb.PsbError(f'unknown object type 0x{t:02x} at 0x{pos:x}')


def _psb_body(data: bytes) -> bytes:
    if data[:3].lower() == b'mdf':
        expected = struct.unpack_from('<I', data, 4)[0]
        body = zlib.decompress(data[8:])
        if len(body) != expected:
            raise psb.PsbError(f'mdf length mismatch: {len(body)} != {expected}')
        return body
    return data


def read_root_name(data: bytes) -> str:
    """只读取根对象的 name 字符串，不展开 scenes 等大型子树。"""
    body = _psb_body(data)
    if body[:4] != psb.PSB_SIG:
        raise psb.PsbError(f'not a PSB: {body[:4]!r}')
    version, encrypted = struct.unpack_from('<HH', body, 4)
    if encrypted:
        raise psb.PsbError('encrypted header is not supported')
    if version != 3:
        raise psb.PsbError(f'unsupported PSB version {version}')
    offset_names, offset_strings, offset_strings_data = struct.unpack_from('<3I', body, 12)
    offset_entries = struct.unpack_from('<I', body, 36)[0]

    br = io.BytesIO(body)
    br.seek(offset_names)
    charset = psb._read_array(br)
    names_data = psb._read_array(br)
    name_indexes = psb._read_array(br)

    def decode_name(root_idx: int) -> str:
        out = []
        node = names_data[root_idx]
        for _ in range(4096):
            if node == 0:
                break
            nxt = names_data[node]
            out.append((node - charset[nxt]) & 0xFF)
            node = nxt
        else:
            raise psb.PsbError('name trie loop')
        out.reverse()
        return bytes(out).decode('utf-8', errors='replace')

    names = [decode_name(i) for i in name_indexes]
    br.seek(offset_strings)
    string_offsets = psb._read_array(br)
    br.seek(offset_entries)
    if br.read(1) != bytes([psb.OBJECTS]):
        raise psb.PsbError('PSB root is not an object')
    name_refs = psb._read_array(br)
    offsets = psb._read_array(br)
    base = br.tell()
    for nref, offset in zip(name_refs, offsets):
        if names[nref] != 'name':
            continue
        br.seek(base + offset)
        raw_type = br.read(1)
        if not raw_type or not (psb.STRING_N1 <= raw_type[0] <= psb.STRING_N4):
            raise psb.PsbError('PSB root name is not a string')
        index = psb._read_le(br, raw_type[0] - psb.STRING_N1 + 1)
        start = offset_strings_data + string_offsets[index]
        end = body.index(b'\x00', start)
        return body[start:end].decode('utf-8', errors='replace')
    raise psb.PsbError('PSB root has no name')
