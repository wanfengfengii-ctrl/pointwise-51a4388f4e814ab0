import sqlite3

from capture.qualification import Qualification
from capture.records import CaptureRecord, CaptureStore
from frames.catalog import FrameCatalog


def finalize_capture(db: sqlite3.Connection, record: CaptureRecord,
                     decision: Qualification) -> CaptureRecord:
    if record.status != 'pending' or decision.status == 'pending':
        return record
    if decision.status == 'issued':
        catalog = FrameCatalog(db)
        for proof in decision.proofs:
            if not catalog.exists(proof.frame_id):
                raise RuntimeError('capture proof references a missing frame')
    return CaptureStore(db).set_terminal(record, decision.status, decision.proofs)
