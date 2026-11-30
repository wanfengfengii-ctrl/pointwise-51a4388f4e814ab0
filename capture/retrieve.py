import sqlite3
from dataclasses import dataclass

from capture.records import CaptureRecord, CaptureStore, ScreenProof
from capture.requests import resume_capture
from frames.catalog import Frame, FrameCatalog
from program.layout import require_screen


@dataclass(frozen=True, slots=True)
class CaptureDownload:
    capture_id: str
    proof: ScreenProof
    frame: Frame


def capture_status(db: sqlite3.Connection, capture_id: str) -> CaptureRecord:
    record = CaptureStore(db).find(capture_id)
    if record is None:
        raise KeyError('unknown_capture')
    return resume_capture(db, record)


def download(db: sqlite3.Connection, capture_id: str, screen: str) -> CaptureDownload:
    require_screen(screen)
    record = CaptureStore(db).find(capture_id)
    if record is None or record.status != 'issued':
        raise KeyError('no_download')
    for proof in record.proofs:
        if proof.screen == screen:
            frame = FrameCatalog(db).get(proof.frame_id)
            if frame is None:
                raise RuntimeError('issued capture frame is missing')
            return CaptureDownload(capture_id, proof, frame)
    raise RuntimeError('issued capture screen proof is missing')
