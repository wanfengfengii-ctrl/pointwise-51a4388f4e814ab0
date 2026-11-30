import hashlib
import re
from dataclasses import dataclass

from frames.geometry import Geometry, raster_byte_count


_HEADER = re.compile(rb'P6\n([0-9]+) ([0-9]+)\n255\n')


@dataclass(frozen=True, slots=True)
class FrameContent:
    original: bytes
    sha256: str


def inspect_rgb8(original: bytes, declared: Geometry) -> FrameContent:
    if not isinstance(original, bytes):
        raise ValueError('invalid_image_bytes')
    header = _HEADER.match(original)
    if header is None:
        raise ValueError('invalid_image_header')
    if (header[1].lstrip(b'0'), header[2].lstrip(b'0')) != (
        str(declared.width).encode('ascii'), str(declared.height).encode('ascii')
    ):
        raise ValueError('image_dimensions_mismatch')
    # The first raster byte may itself be whitespace.
    if len(original) - header.end() != raster_byte_count(declared):
        raise ValueError('invalid_raster_length')
    return FrameContent(original, hashlib.sha256(original).hexdigest())


def raster_lines(original: bytes) -> tuple[bytes, bytes]:
    """Return the first and last pixel rows of an inspected P6 RGB8 original."""
    header = _HEADER.match(original)
    if header is None:
        raise ValueError('invalid_image_header')
    width, height = int(header[1]), int(header[2])
    stride = width * 3
    start = header.end()
    return original[start:start + stride], original[start + (height - 1) * stride:start + height * stride]
