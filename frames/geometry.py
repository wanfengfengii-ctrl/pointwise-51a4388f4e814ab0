from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Geometry:
    width: int
    height: int


def validate_geometry(width: object, height: object) -> Geometry:
    if type(width) is not int or type(height) is not int:
        raise ValueError('invalid_dimensions')
    if width < 1 or height < 1:
        raise ValueError('invalid_dimensions')
    return Geometry(width, height)


def raster_byte_count(geometry: Geometry) -> int:
    return geometry.width * geometry.height * 3
