import json
import sqlite3
from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class ScreenProof:
    screen: str
    frame_id: str
    sequence: int
    scene: int
    operation_id: str


@dataclass(frozen=True, slots=True)
class CaptureRecord:
    capture_id: str
    show_id: str
    press_id: int
    status: str
    proofs: tuple[ScreenProof, ...] = ()

    def view(self) -> dict:
        return {
            'capture_id': self.capture_id,
            'show_id': self.show_id,
            'press_id': self.press_id,
            'status': self.status,
            'screens': {proof.screen: asdict(proof) for proof in self.proofs},
        }


_COLUMNS = 'capture_id, show_id, press_id, status, proofs'


def _record(row: tuple) -> CaptureRecord:
    capture_id, show_id, press_id, status, proofs = row
    return CaptureRecord(capture_id, show_id, press_id, status, tuple(
        ScreenProof(**proof) for proof in json.loads(proofs)
    ))


class CaptureStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS captures (
                capture_id TEXT PRIMARY KEY,
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                press_id INTEGER NOT NULL UNIQUE REFERENCES presses(press_id),
                status TEXT NOT NULL CHECK (status IN ('pending', 'issued', 'mixed')),
                proofs TEXT NOT NULL
            )
        ''')
        db.execute('CREATE INDEX IF NOT EXISTS captures_by_show ON captures (show_id, press_id)')

    def find(self, capture_id: str) -> CaptureRecord | None:
        row = self.db.execute(
            f'SELECT {_COLUMNS} FROM captures WHERE capture_id = ?', (capture_id,)
        ).fetchone()
        return None if row is None else _record(row)

    def create_pending(self, capture_id: str, show_id: str, press_id: int) -> CaptureRecord:
        self.db.execute(
            f'INSERT INTO captures ({_COLUMNS}) VALUES (?, ?, ?, ?, ?)',
            (capture_id, show_id, press_id, 'pending', '[]'),
        )
        return CaptureRecord(capture_id, show_id, press_id, 'pending')

    def set_terminal(self, record: CaptureRecord, status: str,
                     proofs: tuple[ScreenProof, ...]) -> CaptureRecord:
        if status not in ('issued', 'mixed') or len(proofs) != 2:
            raise RuntimeError('invalid terminal capture')
        changed = self.db.execute('''
            UPDATE captures SET status = ?, proofs = ?
            WHERE capture_id = ? AND show_id = ? AND press_id = ? AND status = 'pending'
        ''', (status, json.dumps([asdict(proof) for proof in proofs]),
              record.capture_id, record.show_id, record.press_id))
        if changed.rowcount != 1:
            raise RuntimeError('capture already finalized or missing')
        return CaptureRecord(record.capture_id, record.show_id, record.press_id, status, proofs)

    def for_show(self, show_id: str) -> tuple[CaptureRecord, ...]:
        rows = self.db.execute(
            f'SELECT {_COLUMNS} FROM captures WHERE show_id = ? ORDER BY press_id', (show_id,)
        )
        return tuple(_record(row) for row in rows)
