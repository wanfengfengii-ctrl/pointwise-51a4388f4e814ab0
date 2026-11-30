import base64
import binascii
import sqlite3

from display.receipts import ReceiptLedger
from display.session import ScreenStore
from frames.catalog import Frame, FrameCatalog
from frames.content import raster_lines
from program.drafts import require_text
from program.layout import require_screen
from program.release import ShowBookStore
from screencheck.store import BANDS, POLICY, Band, CheckRecord, CheckStore


def _decode_rgb(encoded: object) -> bytes:
    if not isinstance(encoded, str):
        raise ValueError('invalid_base64')
    try:
        return base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError('invalid_base64') from error


def _frame(db: sqlite3.Connection, frame_id: str) -> Frame:
    frame = FrameCatalog(db).get(frame_id)
    if frame is None:
        raise KeyError('unknown_frame')
    return frame


def _require_band(band: object) -> str:
    if band not in BANDS:
        raise ValueError('invalid_band')
    return band


def _require_band_sample(store: CheckStore, check_id: str, sample_id: str) -> str:
    owner = store.sample_owner(sample_id)
    if owner is None:
        raise KeyError('unknown_sample')
    if owner[0] != check_id:
        raise FileExistsError('sample_conflict')
    return owner[1]


def _current_receipt(db: sqlite3.Connection, show_id: str, screen: str):
    state = ScreenStore(db).load(show_id, screen)
    if state.sequence == 0:
        return None
    return ReceiptLedger(db).by_identity(show_id, screen, state.sequence)


def _incomplete(record: CheckRecord) -> bool:
    return not all(record.bands()[name].state in ('sampled', 'reported') for name in BANDS)


def _exposing(record: CheckRecord) -> bool:
    return any(record.bands()[name].state == 'exposing' for name in BANDS)


def present_blocked(db: sqlite3.Connection, show_id: str, screen: str) -> CheckRecord | None:
    """Return the check whose exposure must keep this screen on its original picture."""
    record = CheckStore(db).pending_for_screen(show_id, screen)
    if record is None:
        return None
    if _exposing(record):
        return record
    # Protection starts at the first band: the check is bound to one present receipt.
    if (record.policy == 'continuous' and record.frame_id is not None
            and _incomplete(record)):
        return record
    return None


def note_flip(db: sqlite3.Connection, show_id: str, screen: str) -> None:
    """A committed flip invalidates a per-band check still missing a sampled band."""
    store = CheckStore(db)
    record = store.pending_for_screen(show_id, screen)
    if (record is not None and record.policy == 'per_band'
            and record.frame_id is not None and _incomplete(record)):
        store.save(CheckRecord(
            record.check_id, record.show_id, record.screen, record.policy,
            'interrupted', record.top, record.bottom, record.frame_id,
            record.scene, record.operation_id, None,
        ))


def open_check(db: sqlite3.Connection, check_id: str, show_id: str, screen: str) -> CheckRecord:
    check_id = require_text(check_id)
    show_id = require_text(show_id)
    require_screen(screen)
    ShowBookStore(db).require(show_id)
    store = CheckStore(db)
    previous = store.find(check_id)
    if previous is not None:
        if (previous.show_id, previous.screen) != (show_id, screen):
            raise FileExistsError('check_conflict')
        return previous
    if store.pending_for_screen(show_id, screen) is not None:
        raise FileExistsError('check_open')
    receipt = _current_receipt(db, show_id, screen)
    if receipt is None or _frame(db, receipt.frame_id).geometry.height < 2:
        raise ValueError('screen_not_presented')
    return store.insert(CheckRecord(check_id, show_id, screen, POLICY, 'pending',
                                    Band(), Band()))


def start_band(db: sqlite3.Connection, check_id: str, band: str, sample_id: str) -> CheckRecord:
    band = _require_band(band)
    check_id = require_text(check_id)
    sample_id = require_text(sample_id)
    store = CheckStore(db)
    record = store.find(check_id)
    if record is None:
        raise KeyError('unknown_check')
    if record.status in ('mismatch', 'issued'):
        raise FileExistsError('check_closed')
    held = record.bands()[band]
    if held.sample_id is not None and held.sample_id != sample_id:
        raise FileExistsError('sample_conflict')
    if held.state in ('sampled', 'reported'):
        raise FileExistsError('band_sampled')
    if record.status == 'interrupted' and held.state == 'unstarted':
        raise FileExistsError('check_interrupted')
    if held.state == 'exposing':
        store.record_sample(record.show_id, check_id, sample_id, band)
        return record
    receipt = _current_receipt(db, record.show_id, record.screen)
    if receipt is None:
        raise FileExistsError('screen_not_presented')
    frame = _frame(db, receipt.frame_id)
    if frame.geometry.height < 2:
        raise ValueError('screen_not_presented')
    if record.frame_id is not None and record.operation_id != receipt.operation_id:
        raise FileExistsError('screen_changed')
    store.record_sample(record.show_id, check_id, sample_id, band)
    store.guard_exposure(record.show_id, record.screen, check_id)
    new_band = Band('exposing', sample_id, None)
    record = CheckRecord(
        record.check_id, record.show_id, record.screen, record.policy, record.status,
        new_band if band == 'top' else record.top,
        new_band if band == 'bottom' else record.bottom,
        record.frame_id or receipt.frame_id, record.scene or receipt.scene,
        record.operation_id or receipt.operation_id, None,
    )
    return store.save(record)


def finish_band(db: sqlite3.Connection, check_id: str, sample_id: str,
                encoded_rgb: object) -> CheckRecord:
    check_id = require_text(check_id)
    sample_id = require_text(sample_id)
    store = CheckStore(db)
    record = store.find(check_id)
    if record is None:
        raise KeyError('unknown_check')
    band = _require_band_sample(store, check_id, sample_id)
    held = record.bands()[band]
    rgb = _decode_rgb(encoded_rgb)
    if held.state == 'sampled':
        if held.rgb != rgb:
            raise FileExistsError('sample_conflict')
        return record
    if held.state != 'exposing':
        raise FileExistsError('band_sampled')
    frame = _frame(db, record.frame_id)
    if len(rgb) != frame.geometry.width * 3:
        raise ValueError('invalid_sample_length')
    new_band = Band('sampled', sample_id, rgb)
    record = store.save(CheckRecord(
        record.check_id, record.show_id, record.screen, record.policy, record.status,
        new_band if band == 'top' else record.top,
        new_band if band == 'bottom' else record.bottom,
        record.frame_id, record.scene, record.operation_id, record.certificate,
    ))
    if not _exposing(record):
        store.release_exposure(record.show_id, record.screen, record.check_id)
    return record


def _certificate(record: CheckRecord) -> dict:
    return {
        'show_id': record.show_id,
        'screen': record.screen,
        'frame_id': record.frame_id,
        'operation_id': record.operation_id,
        'samples': {'top': record.top.sample_id, 'bottom': record.bottom.sample_id},
    }


def _verify(db: sqlite3.Connection, record: CheckRecord) -> bool:
    frame = _frame(db, record.frame_id)
    top, bottom = raster_lines(frame.content.original)
    return top == record.top.rgb and bottom == record.bottom.rgb


def report_band(db: sqlite3.Connection, check_id: str, sample_id: str) -> CheckRecord:
    check_id = require_text(check_id)
    sample_id = require_text(sample_id)
    store = CheckStore(db)
    record = store.find(check_id)
    if record is None:
        raise KeyError('unknown_check')
    band = _require_band_sample(store, check_id, sample_id)
    held = record.bands()[band]
    if held.state == 'reported':
        if held.sample_id != sample_id:
            raise FileExistsError('sample_conflict')
        return record
    if held.state != 'sampled':
        raise FileExistsError('band_not_sampled')
    new_band = Band('reported', sample_id, held.rgb)
    status = record.status
    certificate = record.certificate
    top = new_band if band == 'top' else record.top
    bottom = new_band if band == 'bottom' else record.bottom
    if top.state == 'reported' and bottom.state == 'reported' and status == 'pending':
        candidate = CheckRecord(record.check_id, record.show_id, record.screen,
                                record.policy, status, top, bottom, record.frame_id,
                                record.scene, record.operation_id, None)
        if _verify(db, candidate):
            status = 'issued'
            certificate = _certificate(candidate)
        else:
            status = 'mismatch'
    return store.save(CheckRecord(
        record.check_id, record.show_id, record.screen, record.policy, status,
        top, bottom, record.frame_id, record.scene, record.operation_id, certificate,
    ))


def inspect_check(db: sqlite3.Connection, check_id: str) -> CheckRecord:
    check_id = require_text(check_id)
    record = CheckStore(db).find(check_id)
    if record is None:
        raise KeyError('unknown_check')
    return record
