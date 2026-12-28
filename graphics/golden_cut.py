"""Cuts a program out of the shared cache so that dlopen can load it.

HAO's cutter keeps every segment at its cache address, which leaves large gaps between them. When a program asks for
such a file with dlopen, dyld first looks at it unmapped, as plain file bytes, and reads __objc_imageinfo at the
section's distance from the start (MachOAnalyzer::hasSwiftOrObjC). That is only right where a segment's place in the
file equals its place in memory; past a gap it is an address outside the file, and dyld crashes. Files loaded when a
program starts skip this step. The graphics drivers are always loaded with dlopen.

dyld takes the first __objc_imageinfo of a __DATA* segment. So a copy goes right after __TEXT, before the first gap,
where both places are equal.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'hao'))
import cache_dylib  # noqa: E402
import dsc  # noqa: E402

PAGE = 0x1000
SEGMENT, SECTION = '__DATA_INFO', '__objc_imageinfo'


class Extraction(cache_dylib.Extraction):
    def add_pool(self):
        super().add_pool()
        info = next((s for seg in self.out.segments for s in seg.sections
                     if s.name == SECTION and seg.name.startswith('__DATA')), None)
        if info is None:
            return
        end = self.out.segments[0].vmaddr
        for seg in self.out.segments:       # the end of the part without gaps
            if seg.vmaddr != end:
                break
            if seg.vmaddr <= info.addr < seg.vmaddr + len(seg.data):
                return                      # dyld already finds it
            end += len(seg.data)
        if any(s.vmaddr < end + PAGE and end < s.vmaddr + len(s.data) for s in self.out.segments):
            raise cache_dylib.ExtractError('no room for %s at %#x' % (SEGMENT, end))
        new = dsc.Segment(struct.pack('<II', dsc.LC_SEGMENT_64, 72) + bytes(64))
        new.name, new.vmaddr, new.vmsize, new.initprot, new.maxprot = SEGMENT, end, PAGE, 3, 3
        sect = dsc.Section(bytes(80))
        sect.name, sect.segment, sect.addr, sect.size, sect.align = SECTION, SEGMENT, end, info.size, 2
        new.sections = [sect]
        self.out.add(new, bytearray(self.out.read(info.addr, info.size).ljust(PAGE, b'\0')))
        self.note('imageinfo_copies')


def unmapped_info(data):
    """What dyld reads from DATA, the bytes of a thin file, before it maps it: None without __objc_imageinfo.
    Raises LookupError where dyld would read outside the file, or bytes that are not the section."""
    count, at, base = struct.unpack_from('<I', data, 16)[0], 32, None
    for _ in range(count):
        cmd, size = struct.unpack_from('<II', data, at)
        if cmd == dsc.LC_SEGMENT_64:
            seg = dsc.Segment(data[at:at + size])
            if seg.name == '__TEXT':
                base = seg.vmaddr
            for s in seg.sections:
                if s.name == SECTION and seg.name.startswith('__DATA'):
                    place = s.addr - base
                    if place + s.size > len(data) or place != s.offset:
                        raise LookupError('dyld would look for %s at %#x, it is at %#x' % (SECTION, place, s.offset))
                    return data[place:place + s.size]
        at += size
    return None


def paths(folder, arch, prefix):
    cache = dsc.Cache(folder, arch)
    try:
        return sorted(path for _, path in cache.image_list if path.startswith(prefix))
    finally:
        cache.close()


def cut(folder, arch, path, out):
    original, cache_dylib.Extraction = cache_dylib.Extraction, Extraction
    try:
        record = cache_dylib.extract(folder, arch, path, out)
    finally:
        cache_dylib.Extraction = original
    unmapped_info(Path(out).read_bytes())
    return record
