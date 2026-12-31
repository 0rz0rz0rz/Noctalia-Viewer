"""Title, artist, album and cover from OGG and Opus files, which Qt Multimedia doesn't tell. Qt-free.

The files are untrusted: anything unexpected ends the search, and nothing larger than LIMIT is read.
"""

import base64
import binascii
import struct

LIMIT = 24 << 20


def _packets(handle):
    """The packets of the first stream."""
    packet, stream, total = bytearray(), None, 0
    while total < LIMIT:
        head = handle.read(27)
        if len(head) < 27 or head[:4] != b"OggS":
            return
        serial, count = head[14:18], head[26]
        sizes = handle.read(count)
        data = handle.read(sum(sizes))
        total += 27 + count + len(data)
        stream = stream or serial
        if serial != stream:
            continue
        place = 0
        for size in sizes:
            packet += data[place:place + size]
            place += size
            if size < 255:  # a shorter piece is the last one of its packet
                yield bytes(packet)
                packet.clear()


def _comments(packet):
    for mark in (b"OpusTags", b"\x03vorbis"):
        if packet.startswith(mark):
            break
    else:
        return
    place = len(mark)

    def text():
        nonlocal place
        size = struct.unpack_from("<I", packet, place)[0]
        place += 4 + size
        if place > len(packet):
            raise ValueError
        return packet[place - size:place]
    text()  # the name of the encoder
    count = struct.unpack_from("<I", packet, place)[0]
    place += 4
    for _ in range(count):
        name, _, value = text().partition(b"=")
        yield name.decode("ascii", "replace").upper(), value


def _picture(value):
    """The image file inside a FLAC picture block."""
    block = base64.b64decode(value)
    place = 4
    for _ in range(2):  # its type and description
        place += 4 + struct.unpack_from(">I", block, place)[0]
    place += 16  # width, height, depth, colors
    size = struct.unpack_from(">I", block, place)[0]
    return block[place + 4:place + 4 + size]


def read(path):
    """{"title": …, "artist": …, "album": …, "cover": bytes}, with only what is there."""
    found, names = {}, {"TITLE": "title", "ARTIST": "artist", "ALBUM": "album"}
    try:
        with open(path, "rb") as handle:
            packets = _packets(handle)
            next(packets, None)  # what kind of stream it is
            for name, value in _comments(next(packets, b"")):
                if name in names:
                    found.setdefault(names[name], value.decode("utf-8", "replace"))
                elif name == "METADATA_BLOCK_PICTURE" and "cover" not in found:
                    found["cover"] = _picture(value)
    except (OSError, ValueError, struct.error, binascii.Error):
        pass
    return found
