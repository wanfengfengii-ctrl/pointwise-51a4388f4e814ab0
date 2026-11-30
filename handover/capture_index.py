from dataclasses import dataclass

from capture.records import CaptureRecord


@dataclass(frozen=True, slots=True)
class CaptureIndex:
    pending: tuple[str, ...]
    issued: tuple[CaptureRecord, ...]
    mixed: tuple[CaptureRecord, ...]


def build_capture_index(records: tuple[CaptureRecord, ...]) -> CaptureIndex:
    pending = []
    issued = []
    mixed = []
    for record in records:
        if record.status == 'pending':
            pending.append(record.capture_id)
        elif record.status == 'issued':
            issued.append(record)
        elif record.status == 'mixed':
            mixed.append(record)
        else:
            raise RuntimeError('unrecognized capture status')
    return CaptureIndex(tuple(pending), tuple(issued), tuple(mixed))
