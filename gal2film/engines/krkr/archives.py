"""KiriKiri XP3 只读取材，以及 Hxv4 名称哈希索引。"""

from functools import lru_cache
import io
import mmap
from pathlib import Path
import re
import struct
import zlib

import numpy as np
from PIL import Image

from .config import DEFAULT_GAME, hxv4, hxv4hash, psb, tlg, xp3, resolve_hxv4_profile
from .psb_signed import SignedPsbFile, read_root_name


def _norm(name: str) -> str:
    return name.replace('\\', '/').lstrip('/').lower()


def _priority(path: Path) -> tuple[int, str]:
    """按官方 KiriKiri 启动链优先级排序（低到高），不特殊解析第三方补丁包。"""
    name = path.name.lower()
    if name == 'data.xp3':
        rank = 0
    elif name in ('data_fhd.xp3', 'data_sana.xp3'):
        rank = 2
    elif name == 'patch.xp3':
        rank = 3
    elif name == 'patch2.xp3':
        rank = 4
    else:
        rank = 1
    return rank, name


def fast_read_entry(arc: hxv4.Hxv4Archive, entry: hxv4.Entry) -> bytes:
    """用 NumPy 执行与 FilterState.apply(offset=0) 等价的 DRIP XOR。"""
    raw = bytearray()
    for segm_flags, offset, _fsize, zsize in entry.segms:
        seg = arc.data[offset:offset + zsize]
        if segm_flags & 1:
            seg = zlib.decompress(seg)
        raw += seg
    if entry.record is not None and entry.index != 0:
        state = hxv4.FilterState(
            arc.profile.drip.build_filter_state(entry.record.key, arc.open_flag))
        buf = np.frombuffer(raw, dtype=np.uint8)
        size = len(buf)
        if size:
            if state.has_bulk:
                bulk_size = min(size, 16)
                buf[:bulk_size] ^= np.frombuffer(state.bulk[:bulk_size], dtype=np.uint8)
            split = min(max(state.split, 0), size)

            def apply_boundary(start: int, stop: int, boundary) -> None:
                if stop <= start:
                    return
                buf[start:stop] ^= np.uint8(boundary.key & 0xFF)
                if boundary.byte0 and start <= boundary.pos0 < stop:
                    buf[boundary.pos0] ^= np.uint8(boundary.byte0)
                if boundary.byte1 and start <= boundary.pos1 < stop:
                    buf[boundary.pos1] ^= np.uint8(boundary.byte1)

            apply_boundary(0, split, state.b0)
            apply_boundary(split, size, state.b1)
    data = bytes(raw)
    if hxv4._is_scrambled(data):
        data = hxv4._descramble(data)
    return data


class _BytesReader:
    """为不支持 mmap 的小缓冲提供 xp3.parse_xp3 所需的 read() 与缓冲区切片接口。"""

    def __init__(self, data: bytes):
        self._buf = memoryview(data)
        self._pos = 0

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            out = self._buf[self._pos:].tobytes()
            self._pos = len(self._buf)
            return out
        out = self._buf[self._pos:self._pos + n].tobytes()
        self._pos += len(out)
        return out

    def __len__(self) -> int:
        return len(self._buf)

    def __getitem__(self, key):
        return self._buf[key]

    def __buffer__(self, flags):
        return memoryview(self._buf)


class _PlainArchive:
    def __init__(self, path: Path):
        self.path = path
        self._fp = path.open('rb')
        try:
            self.data = mmap.mmap(self._fp.fileno(), 0, access=mmap.ACCESS_READ)
            reader = self.data
        except (ValueError, OSError):
            self.data = self._fp.read()
            reader = _BytesReader(self.data)
        try:
            self.entries = xp3.parse_xp3(reader, show_log=False)
        except Exception:
            self.close()
            raise

    def read_entry(self, entry) -> bytes:
        return bytes(xp3.extract_entry(memoryview(self.data), entry))

    def close(self) -> None:
        if isinstance(self.data, mmap.mmap):
            self.data.close()
            self.data = b''
        if getattr(self, '_fp', None) is not None:
            self._fp.close()
            self._fp = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class KrkrArchives:
    """合并根目录 XP3；同名资源由高优先级归档覆盖。"""

    _LANG_DOMAINS = {
        'zh-CN': ('cn/scn/', 'scn/', ''),
        'zh-TW': ('tw/scn/',),
        'en': ('en/scn/',),
    }

    def __init__(self, game: Path = DEFAULT_GAME):
        self.game = Path(game)
        self._archives = []
        self._hxv4_arcs = {}
        self._plain_by_path = {}
        self._plain_by_base = {}
        self.hxv4_by_fhash: dict[bytes, list[tuple[int, str, bytes, hxv4.Entry]]] = {}
        self.hxv4_by_domain: dict[bytes, list[tuple[int, str, hxv4.Entry]]] = {}
        self._salt = None
        paths = sorted((p for p in self.game.glob('*.xp3') if p.is_file()),
                       key=lambda p: (_priority(p), p.name.lower()))
        if not paths:
            raise ValueError(f'游戏目录内没有 XP3 归档：{self.game}')

        profile = None
        try:
            for ordinal, path in enumerate(paths):
                with path.open('rb') as stream:
                    header = stream.read(0x20)
                encrypted = (len(header) >= 0x1B and
                             struct.unpack_from('<I', header, 0x17)[0] == 0x80)
                if encrypted:
                    if profile is None:
                        profile_path = resolve_hxv4_profile(self.game)
                        if profile_path is None:
                            raise ValueError(
                                'Hxv4 加密归档需要匹配的配置文件，请设置 '
                                'GAL2FILM_KRKR_HXV4_PROFILE 指向 profile_live.json')
                        profile = hxv4.Hxv4Profile.load_json(str(profile_path))
                        self._salt = profile.salt
                    arc = hxv4.Hxv4Archive(str(path), profile)
                    self._archives.append(arc)
                    self._hxv4_arcs[path.name.lower()] = arc
                    for entry in arc.entries:
                        record = entry.record
                        if record is None or not entry.segms:
                            continue
                        self.hxv4_by_fhash.setdefault(record.file_hash, []).append(
                            (ordinal, path.name, record.domain_hash, entry))
                        self.hxv4_by_domain.setdefault(record.domain_hash, []).append(
                            (ordinal, path.name, entry))
                else:
                    arc = _PlainArchive(path)
                    self._archives.append(arc)
                    for entry in arc.entries:
                        if not entry.name or not entry.segms:
                            continue
                        name = _norm(entry.name)
                        item = (ordinal, arc, entry)
                        self._plain_by_path.setdefault(name, []).append(item)
                        self._plain_by_base.setdefault(name.rsplit('/', 1)[-1], []).append(item)
        except Exception:
            self.close()
            raise

    def _hashes(self, name: str) -> tuple[bytes, bytes]:
        if self._salt is None:
            raise ValueError('明文归档没有 Hxv4 名称哈希')
        directory, basename = name.rsplit('/', 1) if '/' in name else ('', name)
        domain = directory + '/' if directory else ''
        return hxv4hash.domain_hash(domain, self._salt), hxv4hash.file_hash(basename, self._salt)

    def _lookup(self, name: str):
        key = _norm(name)
        candidates = []
        plain = self._plain_by_path.get(key) if '/' in key else self._plain_by_base.get(key)
        if plain:
            candidates.extend((priority, arc, entry, _norm(entry.name))
                              for priority, arc, entry in plain)
        if self._salt is not None:
            domain_hash, file_hash = self._hashes(key)
            hits = self.hxv4_by_fhash.get(file_hash, ())
            for priority, arc_name, domain, entry in hits:
                if '/' not in key or domain == domain_hash:
                    arc = self._hxv4_arcs[arc_name.lower()]
                    candidates.append((priority, arc, entry, key))
        return max(candidates, key=lambda item: item[0]) if candidates else None

    def read(self, name: str) -> bytes:
        found = self._lookup(name)
        if found is None:
            raise ValueError(f'归档内没有 {name}')
        _priority_value, arc, entry, _canonical = found
        if isinstance(arc, hxv4.Hxv4Archive):
            return fast_read_entry(arc, entry)
        return arc.read_entry(entry)

    def has_asset(self, name: str) -> bool:
        return self._lookup(name) is not None

    def resolve_asset(self, name: str, exts: tuple[str, ...] = ()) -> str | None:
        base = _norm(name)
        candidates = [base]
        candidates.extend(base + ext.lower() for ext in exts)
        for candidate in candidates:
            found = self._lookup(candidate)
            if found is not None:
                return found[3]
        return None

    def image(self, name: str, frames: tuple[int, ...] = ()) -> Image.Image:
        key = name.lower()
        if key in ('__solid_black__', '__solid_white__'):
            color = (0, 0, 0, 255) if key == '__solid_black__' else (255, 255, 255, 255)
            return Image.new('RGBA', self.screen_size(), color)
        data = self.read(name)
        if key.endswith(('.png', '.jpg', '.jpeg', '.bmp')):
            return Image.open(io.BytesIO(data)).convert('RGBA')
        if key.endswith('.tlg'):
            img = tlg.decode(data)
            return Image.frombytes('RGBA', (img.width, img.height), img.rgba)
        if key.endswith('.pimg'):
            parsed = SignedPsbFile(data)
            root = parsed.root
            canvas = Image.new('RGBA', (int(root['width']), int(root['height'])), (0, 0, 0, 0))
            selected = set(frames)
            for layer in root.get('layers', []):
                if not layer.get('visible', False):
                    continue
                if selected and int(layer.get('layer_id', -1)) not in selected:
                    continue
                resource = layer.get('resource')
                if resource is None:
                    continue
                index = resource.index if isinstance(resource, psb.PsbResource) else int(resource)
                decoded = tlg.decode(parsed.resource_bytes(index))
                part = Image.frombytes('RGBA', (decoded.width, decoded.height), decoded.rgba)
                left = int(layer.get('left', layer.get('x', 0)))
                top = int(layer.get('top', layer.get('y', 0)))
                canvas.alpha_composite(part, (left, top))
            return canvas
        raise ValueError(f'不支持的图像格式：{name}')

    @lru_cache(maxsize=256)
    def image_size(self, name: str) -> tuple[int, int]:
        key = name.lower()
        if key in ('__solid_black__', '__solid_white__'):
            return self.screen_size()
        data = self.read(name)
        if key.endswith('.png'):
            if len(data) < 24 or data[:8] != b'\x89PNG\r\n\x1a\n':
                raise ValueError(f'PNG 头部无效：{name}')
            return struct.unpack('>II', data[16:24])
        if key.endswith('.tlg'):
            return tlg.header(data).size
        return self.image(name, ()).size

    @lru_cache(maxsize=1)
    def screen_size(self) -> tuple[int, int]:
        if not self.has_asset('Config.tjs'):
            return 1920, 1080
        data = self.read('Config.tjs')
        text = data.decode('utf-8-sig', errors='replace')
        if '\x00' in text:
            text = data.decode('utf-16', errors='replace')
        width = re.search(r';?\s*scWidth\s*=\s*(\d+)', text)
        height = re.search(r';?\s*scHeight\s*=\s*(\d+)', text)
        if width and height:
            return int(width.group(1)), int(height.group(1))
        return 1920, 1080

    def list_scripts(self, lang: str = 'zh-CN') -> list[tuple[str, str]]:
        domains = self._LANG_DOMAINS.get(lang)
        if domains is None:
            raise ValueError(f'不支持的语言：{lang}')
        found = {}
        if self._salt is not None:
            for domain_rank, domain in enumerate(domains):
                # 根域还混有全部媒体资源；已有语言脚本域时不为它整库解码。
                if domain == '' and found:
                    continue
                domain_hash = hxv4hash.domain_hash(domain, self._salt)
                for priority, _arc_name, entry in self.hxv4_by_domain.get(domain_hash, ()):
                    arc = self._hxv4_arcs[_arc_name.lower()]
                    raw = fast_read_entry(arc, entry)
                    if raw[:3].lower() != b'mdf' and raw[:4] != psb.PSB_SIG:
                        continue
                    try:
                        name = read_root_name(raw)
                    except (psb.PsbError, ValueError, IndexError):
                        continue
                    candidate = (-domain_rank, priority, domain.rstrip('/'))
                    if name not in found or candidate[:2] > found[name][:2]:
                        found[name] = candidate
        else:
            for domain_rank, domain in enumerate(domains):
                for path, items in self._plain_by_path.items():
                    if not path.endswith('.scn') or not path.startswith(domain):
                        continue
                    if domain == '' and '/' in path:
                        continue
                    for priority, arc, entry in items:
                        raw = arc.read_entry(entry)
                        try:
                            name = read_root_name(raw)
                        except (psb.PsbError, ValueError, IndexError):
                            name = path.rsplit('/', 1)[-1][:-4]
                        candidate = (-domain_rank, priority, domain.rstrip('/'))
                        if name not in found or candidate[:2] > found[name][:2]:
                            found[name] = candidate
        return sorted((name, value[2]) for name, value in found.items())

    @staticmethod
    def _script_candidates(script: str) -> list[str]:
        name = _norm(script).rsplit('/', 1)[-1]
        candidates = []
        if name.endswith('.scn'):
            without_scn = name[:-4]
            candidates.append(name)
            if without_scn.endswith('.txt'):
                candidates.extend((without_scn, without_scn[:-4]))
            else:
                candidates.append(without_scn)
        elif name.endswith('.txt'):
            candidates.extend((name + '.scn', name, name[:-4]))
        else:
            candidates.extend((name + '.txt.scn', name + '.scn', name + '.txt', name))
        return list(dict.fromkeys(candidates))

    def read_script(self, script: str, lang: str = 'zh-CN') -> tuple[bytes, str, str]:
        if lang not in self._LANG_DOMAINS:
            raise ValueError(f'不支持的语言：{lang}')
        if lang == 'zh-CN':
            domains = ('cn/scn/', 'scn/', 'en/scn/', '')
        else:
            domains = self._LANG_DOMAINS[lang]
        for domain in domains:
            for candidate in self._script_candidates(script):
                found = self._lookup(domain + candidate)
                if found is None:
                    continue
                _priority_value, arc, entry, _canonical = found
                raw = fast_read_entry(arc, entry) if isinstance(arc, hxv4.Hxv4Archive) else arc.read_entry(entry)
                actual_lang = 'en' if domain == 'en/scn/' else lang
                return raw, actual_lang, domain.rstrip('/')
        raise ValueError(f'归档内没有脚本 {script}（语言 {lang}）')

    def close(self) -> None:
        for arc in getattr(self, '_archives', ()):
            try:
                arc.close()
            except Exception:
                pass
        self._archives = []

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass
