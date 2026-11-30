import sqlite3

from capture.issue import finalize_capture
from capture.qualification import qualify_capture
from capture.records import CaptureRecord, CaptureStore
from display.trigger import read_press_evidence, record_press
from program.release import ShowBookStore


def request_capture(db: sqlite3.Connection, show_id: str, capture_id: str) -> CaptureRecord:
    ShowBookStore(db).require(show_id)
    store = CaptureStore(db)
    record = store.find(capture_id)
    if record is None:
        press = record_press(db, show_id, capture_id)
        record = store.create_pending(capture_id, show_id, press.press_id)
    elif record.show_id != show_id:
        raise FileExistsError('capture_conflict')
    return resume_capture(db, record)


def resume_capture(db: sqlite3.Connection, record: CaptureRecord) -> CaptureRecord:
    if record.status != 'pending':
        return record
    evidence = read_press_evidence(db, record.press_id)
    return finalize_capture(db, record, qualify_capture(record, evidence))


def refresh_show_captures(db: sqlite3.Connection, show_id: str) -> tuple[CaptureRecord, ...]:
    return tuple(resume_capture(db, record) for record in CaptureStore(db).for_show(show_id))
