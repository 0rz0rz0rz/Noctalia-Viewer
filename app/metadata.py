"""Read and patch picture metadata at byte level, so that everything the app doesn't know stays as it is. Qt-free.

A picture file is split into its parts (JPEG segments, PNG or WebP chunks). The Exif part is a small TIFF file, whose
fields are found here and changed in place.
"""

import re
import struct
import zlib
from dataclasses import dataclass

ORIENTATION = 0x0112
# One more quarter turn clockwise, for each Exif orientation
CLOCKWISE = {1: 6, 6: 3, 3: 8, 8: 1, 2: 7, 7: 4, 4: 5, 5: 2}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}


class MetadataError(Exception):
    pass


def turned(orientation, turns):
    for _ in range(turns % 4):
        orientation = CLOCKWISE[orientation]
    return orientation


# -- Exif / TIFF ---------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Field:
    tag: int
    kind: int
    count: int
    entry: int  # where its 12 byte entry starts
    data: int   # where its value starts


class Tiff:
    """The fields of a TIFF structure (an Exif block or a whole TIFF file)."""

    def __init__(self, blob):
        self.blob = blob
        order = bytes(blob[:4])
        if order == b"II*\0":
            self.end = "<"
        elif order == b"MM\0*":
            self.end = ">"
        else:
            raise MetadataError("not a TIFF structure")
        self.first = self._unpack("I", 4)
        self.fields, self.next = self._directory(self.first)

    def _unpack(self, code, offset):
        try:
            return struct.unpack_from(self.end + code, self.blob, offset)[0]
        except struct.error as error:
            raise MetadataError("damaged metadata") from error

    def _directory(self, offset):
        if offset < 8:
            raise MetadataError("damaged metadata")
        count, fields = self._unpack("H", offset), {}
        for number in range(count):
            entry = offset + 2 + 12 * number
            tag, kind, amount = self._unpack("H", entry), self._unpack("H", entry + 2), self._unpack("I", entry + 4)
            size = SIZES.get(kind, 1) * amount
            data = entry + 8 if size <= 4 else self._unpack("I", entry + 8)
            if data + size <= len(self.blob):
                fields[tag] = Field(tag, kind, amount, entry, data)
        end = offset + 2 + 12 * count
        return fields, self._unpack("I", end) if end + 4 <= len(self.blob) else 0

    def sub(self, tag):
        """The fields of the directory that `tag` points to ({} without one)."""
        if tag not in self.fields:
            return {}
        try:
            return self._directory(self.value(self.fields[tag]))[0]
        except (MetadataError, TypeError):
            return {}

    def value(self, field):
        blob, at = self.blob, field.data
        if field.kind == 2:
            return bytes(blob[at:at + field.count]).split(b"\0")[0].decode("utf-8", "replace").strip()
        if field.kind in (5, 10):
            code = "I" if field.kind == 5 else "i"
            top, bottom = self._unpack(code, at), self._unpack(code, at + 4)
            return top / bottom if bottom else None
        code = {1: "B", 3: "H", 4: "I", 6: "b", 8: "h", 9: "i", 11: "f", 12: "d"}.get(field.kind)
        return self._unpack(code, at) if code and field.count else None

    def orientation(self):
        field = self.fields.get(ORIENTATION)
        value = self.value(field) if field and field.kind == 3 else 1
        return value if value in CLOCKWISE else 1


def with_orientation(blob, orientation):
    """A copy of the TIFF structure `blob` with this orientation; nothing else changes its content or place."""
    tiff, out = Tiff(blob), bytearray(blob)
    field = tiff.fields.get(ORIENTATION)
    if field and field.kind == 3 and field.count == 1:
        struct.pack_into(tiff.end + "H", out, field.data, orientation)
        return bytes(out)
    # No such field yet: a longer first directory goes to the end; the values it points to stay where they are.
    count = tiff._unpack("H", tiff.first)
    start = tiff.first + 2
    entries = [bytes(blob[start + 12 * n:start + 12 * n + 12]) for n in range(count)]
    entries = [entry for entry in entries if struct.unpack(tiff.end + "H", entry[:2])[0] != ORIENTATION]
    entries.append(struct.pack(tiff.end + "HHIHH", ORIENTATION, 3, 1, orientation, 0))
    entries.sort(key=lambda entry: struct.unpack(tiff.end + "H", entry[:2])[0])
    if len(out) % 2:
        out.append(0)
    struct.pack_into(tiff.end + "I", out, 4, len(out))
    out += struct.pack(tiff.end + "H", len(entries)) + b"".join(entries) + struct.pack(tiff.end + "I", tiff.next)
    return bytes(out)


def new_exif(orientation):
    return struct.pack("<2sHIHHHIHHI", b"II", 42, 8, 1, ORIENTATION, 3, 1, orientation, 0, 0)


def for_new_pixels(blob, width, height):
    """The Exif block for a picture that was drawn anew: upright, its new size, and without the small preview inside,
    which would still show what was cropped away."""
    out = bytearray(with_orientation(blob, 1))
    tiff = Tiff(out)
    if tiff.next:
        try:
            small, _ = tiff._directory(tiff.next)
            if 0x0201 in small and 0x0202 in small:
                start, size = tiff.value(small[0x0201]), tiff.value(small[0x0202])
                if 8 <= start < start + size <= len(out):
                    out[start:start + size] = bytes(size)
        except (MetadataError, TypeError):
            pass
        struct.pack_into(tiff.end + "I", out, tiff.first + 2 + 12 * tiff._unpack("H", tiff.first), 0)
    exif = tiff.sub(0x8769)
    for tag, value in ((0xA002, width), (0xA003, height)):
        field = exif.get(tag)
        if field and field.count == 1 and field.kind in (3, 4) and (field.kind == 4 or value < 65536):
            struct.pack_into(tiff.end + ("H" if field.kind == 3 else "I"), out, field.data, value)
    return bytes(out)


XMP_ORIENTATION = re.compile(rb"(tiff:Orientation(?:\s*=\s*[\"']|>)\s*)[1-8]")


def xmp_with_orientation(data, orientation):
    return XMP_ORIENTATION.sub(lambda match: match[1] + b"%d" % orientation, data)


# -- containers ----------------------------------------------------------------------------------------------------

def jpeg_segments(data):
    """[(marker, start, end)] of every segment up to and including SOS; start is at the 0xFF."""
    if data[:2] != b"\xff\xd8":
        raise MetadataError("not a JPEG")
    segments, at = [], 2
    while True:
        if at + 4 > len(data) or data[at] != 0xFF:
            raise MetadataError("damaged JPEG")
        marker = data[at + 1]
        if marker == 0xFF:  # fill byte
            at += 1
            continue
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            at += 2
            continue
        length = int.from_bytes(data[at + 2:at + 4], "big")
        if length < 2 or at + 2 + length > len(data):
            raise MetadataError("damaged JPEG")
        segments.append((marker, at, at + 2 + length))
        at += 2 + length
        if marker == 0xDA:
            return segments


EXIF_HEADER, XMP_HEADER = b"Exif\0\0", b"http://ns.adobe.com/xap/1.0/\0"


def jpeg_segment(marker, body):
    if len(body) + 2 > 0xFFFF:
        raise MetadataError("the metadata has no room for this change")
    return bytes((0xFF, marker)) + (len(body) + 2).to_bytes(2, "big") + body


def rotate_jpeg(data, turns):
    """The same JPEG, displayed `turns` quarter turns further clockwise. Its picture data stays byte for byte."""
    segments = jpeg_segments(data)
    out, at, done = bytearray(), 0, False
    orientation = turned(jpeg_orientation(data), turns)
    for marker, start, end in segments:
        body = data[start + 4:end]
        if marker == 0xE1 and body.startswith(EXIF_HEADER) and not done:
            new = jpeg_segment(marker, EXIF_HEADER + with_orientation(body[6:], orientation))
            done = True
        elif marker == 0xE1 and body.startswith(XMP_HEADER):
            new = jpeg_segment(marker, xmp_with_orientation(body, orientation))
        else:
            continue
        out += data[at:start] + new
        at = end
    out += data[at:]
    if not done:
        first = segments[0]
        place = first[2] if first[0] == 0xE0 else 2  # after JFIF, which wants to be first
        out[place:place] = jpeg_segment(0xE1, EXIF_HEADER + new_exif(orientation))
    return bytes(out)


def jpeg_exif(data):
    for marker, start, end in jpeg_segments(data):
        if marker == 0xE1 and data[start + 4:start + 10] == EXIF_HEADER:
            return data[start + 10:end]
    return None


def jpeg_orientation(data):
    blob = jpeg_exif(data)
    return Tiff(blob).orientation() if blob else 1


def jpeg_has_extras(data):
    """An HDR gain map, a second picture or a motion clip, which only survive while the picture data is untouched."""
    for marker, start, end in jpeg_segments(data):
        body = data[start + 4:end]
        if marker == 0xE2 and body.startswith(b"MPF\0"):
            return True
        if marker == 0xE1 and body.startswith(XMP_HEADER) and (b"MotionPhoto" in body or b"MicroVideo" in body or b"hdrgm:" in body):
            return True
    return False


def jpeg_with_metadata(new, old, width, height):
    """`new` (freshly encoded) with the metadata segments of `old`."""
    kept = bytearray()
    for marker, start, end in jpeg_segments(old):
        body = data = old[start + 4:end]
        if marker == 0xE1 and body.startswith(EXIF_HEADER):
            data = EXIF_HEADER + for_new_pixels(body[6:], width, height)
        elif marker == 0xE1 and body.startswith(XMP_HEADER):
            data = xmp_with_orientation(body, 1)
        elif marker == 0xE2 and body.startswith(b"MPF\0"):
            continue  # points to pictures behind the old one
        elif not (0xE1 <= marker <= 0xED or marker in (0xEF, 0xFE)):
            continue  # JFIF and Adobe (0xEE) describe the encoding; the rest is the picture
        kept += jpeg_segment(marker, data)
    out, placed = bytearray(b"\xff\xd8"), False
    segments = jpeg_segments(new)
    for marker, start, end in segments:
        if marker == 0xE0 or marker == 0xEE:
            out += new[start:end]
        elif not (0xE1 <= marker <= 0xEF or marker == 0xFE):
            if not placed:
                out += kept
                placed = True
            out += new[start:end]
    return bytes(out + new[segments[-1][2]:])


def png_chunks(data):
    if data[:8] != PNG_SIGNATURE:
        raise MetadataError("not a PNG")
    at, chunks = 8, []
    while at + 12 <= len(data):
        length, name = int.from_bytes(data[at:at + 4], "big"), bytes(data[at + 4:at + 8])
        if at + 12 + length > len(data):
            break
        chunks.append((name, bytes(data[at + 8:at + 8 + length])))
        at += 12 + length
        if name == b"IEND":
            return chunks
    raise MetadataError("damaged PNG")


def png_with_metadata(new, old, width, height):
    """`new` (freshly encoded) with the descriptive chunks of `old`."""
    encoding = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"}
    kept = []
    for name, body in png_chunks(old):
        if name in encoding or name in (b"bKGD", b"hIST", b"sPLT", b"oFFs"):
            continue
        if name == b"eXIf":
            body = for_new_pixels(body, width, height)
        elif name == b"iTXt" and body.startswith(b"XML:com.adobe.xmp\0"):
            body = xmp_with_orientation(body, 1)
        kept.append((name, body))
    own = [chunk for chunk in png_chunks(new) if chunk[0] in encoding]
    out = bytearray(PNG_SIGNATURE)
    for name, body in own[:1] + kept + own[1:]:
        out += len(body).to_bytes(4, "big") + name + body + zlib.crc32(name + body).to_bytes(4, "big")
    return bytes(out)


def webp_chunks(data):
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise MetadataError("not a WebP")
    at, chunks = 12, []
    while at + 8 <= len(data):
        length = int.from_bytes(data[at + 4:at + 8], "little")
        chunks.append((bytes(data[at:at + 4]), bytes(data[at + 8:at + 8 + length])))
        at += 8 + length + length % 2
    return chunks


def find_exif(data):
    """The Exif block of a picture file, or None. Never raises for damaged files."""
    try:
        if data[:2] == b"\xff\xd8":
            return jpeg_exif(data)
        if data[:8] == PNG_SIGNATURE:
            return next((body for name, body in png_chunks(data) if name == b"eXIf"), None)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            body = next((body for name, body in webp_chunks(data) if name == b"EXIF"), None)
            return body[6:] if body and body.startswith(EXIF_HEADER) else body
        if data[:4] in (b"II*\0", b"MM\0*"):
            return data
        # HEIF, AVIF and JPEG XL keep it in a box; it starts with this header
        for header in (b"Exif\0\0II*\0", b"Exif\0\0MM\0*"):
            at = data.find(header, 0, 4 << 20)
            if at >= 0:
                return data[at + 6:at + 6 + (1 << 18)]
    except MetadataError:
        pass
    return None


# -- what the details show -----------------------------------------------------------------------------------------

def camera_details(blob):
    """{taken, camera, lens, exposure, aperture, iso, focal} as far as the Exif block has them."""
    try:
        tiff = Tiff(blob)
    except MetadataError:
        return {}
    exif, found = tiff.sub(0x8769), {}

    def read(fields, tag):
        try:
            return tiff.value(fields[tag]) if tag in fields else None
        except MetadataError:
            return None
    maker, model = read(tiff.fields, 0x010F), read(tiff.fields, 0x0110)
    if isinstance(model, str) and model:
        first = maker.split()[0] if isinstance(maker, str) and maker.split() else ""
        found["camera"] = model if not first or model.casefold().startswith(first.casefold()) else f"{first} {model}"
    taken = read(exif, 0x9003) or read(exif, 0x9004)
    match = re.match(r"(\d{4})[:-](\d\d)[:-](\d\d)[ T](\d\d):(\d\d)(?::(\d\d))?", taken) if isinstance(taken, str) else None
    if match and match[1] != "0000":
        found["taken"] = tuple(int(part or 0) for part in match.groups())
    for name, tag, kinds in (("lens", 0xA434, str), ("exposure", 0x829A, float), ("aperture", 0x829D, float),
                             ("iso", 0x8827, int), ("focal", 0x920A, float)):
        value = read(exif, tag)
        if isinstance(value, kinds) and value:
            found[name] = value
    return found
