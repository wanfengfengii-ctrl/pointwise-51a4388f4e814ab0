import json
import sqlite3
from dataclasses import dataclass


POLICY = 'per_band'
BANDS = ('top', 'bottom')
BAND_STATES = ('unstarted', 'exposing', 'sampled', 'reported')
STATUSES = ('pending', 'interrupted', 'mismatch', 'issued')


@dataclass(frozen=True, slots=True)
class Band:
    state: str = 'unstarted'
    sample_id: str | None = None
    rgb: bytes | None = None


@dataclass(frozen=True, slots=True)
class CheckRecord:
    check_id: str
    show_id: str
    screen: str
    policy: str
    status: str
    top: Band
    bottom: Band
    frame_id: str | None = None
    scene: int | None = None
    operation_id: str | None = None
    certificate: dict | None = None

    def bands(self) -> dict[str, Band]:
        return {'top': self.top, 'bottom': self.bottom}

    def view(self) -> dict:
        return {
            'check_id': self.check_id,
            'show_id': self.show_id,
            'screen': self.screen,
            'policy': self.policy,
            'status': self.status,
            'bands': {name: self.bands()[name].state for name in BANDS},
            'certificate': self.certificate,
        }


def stored_band(band: Band) -> dict:
    return {'state': band.state, 'sample_id': band.sample_id,
            'rgb': None if band.rgb is None else band.rgb.hex()}


def load_band(data: dict) -> Band:
    rgb = data.get('rgb')
    return Band(data['state'], data.get('sample_id'),
                None if rgb is None else bytes.fromhex(rgb))


def stored_certificate(certificate: dict | None) -> str | None:
    return None if certificate is None else json.dumps(certificate, sort_keys=True)


def load_certificate(text: str | None) -> dict | None:
    return None if text is None else json.loads(text)


class CheckStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS screen_checks (
                check_id TEXT PRIMARY KEY,
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                screen TEXT NOT NULL CHECK (screen IN ('main', 'aux')),
                policy TEXT NOT NULL CHECK (policy IN ('continuous', 'per_band')),
                status TEXT NOT NULL CHECK (status IN ('pending', 'interrupted', 'mismatch', 'issued')),
                top TEXT NOT NULL,
                bottom TEXT NOT NULL,
                frame_id TEXT REFERENCES frames(frame_id),
                scene TEXT,
                operation_id TEXT REFERENCES present_receipts(operation_id),
                certificate TEXT
            )
        ''')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS one_pending_check_per_screen '
                   "ON screen_checks (show_id, screen) WHERE status = 'pending'")
        # A sample number may be used by one band of one check only across the service.
        db.execute('''
            CREATE TABLE IF NOT EXISTS screen_check_samples (
                sample_id TEXT PRIMARY KEY,
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                check_id TEXT NOT NULL REFERENCES screen_checks(check_id),
                band TEXT NOT NULL CHECK (band IN ('top', 'bottom'))
            )
        ''')
        # Exposure guard rows: one per show/screen while a band is exposing.
        db.execute('''
            CREATE TABLE IF NOT EXISTS screen_check_exposure (
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                screen TEXT NOT NULL CHECK (screen IN ('main', 'aux')),
                check_id TEXT NOT NULL REFERENCES screen_checks(check_id),
                PRIMARY KEY (show_id, screen)
            )
        ''')

    def find(self, check_id: str) -> CheckRecord | None:
        row = self.db.execute(
            'SELECT check_id, show_id, screen, policy, status, top, bottom, '
            'frame_id, scene, operation_id, certificate FROM screen_checks '
            'WHERE check_id = ?', (check_id,),
        ).fetchone()
        if row is None:
            return None
        return self._record(row)

    @staticmethod
    def _record(row: tuple) -> CheckRecord:
        check_id, show_id, screen, policy, status, top, bottom, frame_id, scene, \
            operation_id, certificate = row
        return CheckRecord(
            check_id, show_id, screen, policy, status, load_band(json.loads(top)),
            load_band(json.loads(bottom)), frame_id,
            int(scene) if scene is not None else None, operation_id,
            load_certificate(certificate),
        )

    def insert(self, record: CheckRecord) -> CheckRecord:
        self.db.execute(
            'INSERT INTO screen_checks (check_id, show_id, screen, policy, status, top, '
            'bottom, frame_id, scene, operation_id, certificate) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (record.check_id, record.show_id, record.screen, record.policy, record.status,
             json.dumps(stored_band(record.top)), json.dumps(stored_band(record.bottom)),
             record.frame_id, None if record.scene is None else str(record.scene),
             record.operation_id, stored_certificate(record.certificate)),
        )
        return record

    def save(self, record: CheckRecord) -> CheckRecord:
        self.db.execute(
            'UPDATE screen_checks SET status = ?, top = ?, bottom = ?, frame_id = ?, scene = ?, '
            'operation_id = ?, certificate = ? WHERE check_id = ?',
            (record.status, json.dumps(stored_band(record.top)),
             json.dumps(stored_band(record.bottom)), record.frame_id,
             None if record.scene is None else str(record.scene),
             record.operation_id, stored_certificate(record.certificate), record.check_id),
        )
        return record

    def pending_for_screen(self, show_id: str, screen: str) -> CheckRecord | None:
        row = self.db.execute(
            'SELECT check_id, show_id, screen, policy, status, top, bottom, '
            'frame_id, scene, operation_id, certificate FROM screen_checks '
            'WHERE show_id = ? AND screen = ? AND status = ?', (show_id, screen, 'pending'),
        ).fetchone()
        return None if row is None else self._record(row)

    def record_sample(self, show_id: str, check_id: str, sample_id: str, band: str) -> None:
        previous = self.sample_owner(sample_id)
        if previous is None:
            self.db.execute(
                'INSERT INTO screen_check_samples (sample_id, show_id, check_id, band) '
                'VALUES (?, ?, ?, ?)', (sample_id, show_id, check_id, band),
            )
        elif previous != (check_id, band):
            raise FileExistsError('sample_conflict')

    def sample_owner(self, sample_id: str) -> tuple[str, str] | None:
        row = self.db.execute(
            'SELECT check_id, band FROM screen_check_samples WHERE sample_id = ?',
            (sample_id,),
        ).fetchone()
        return None if row is None else (row[0], row[1])

    def exposing_check(self, show_id: str, screen: str) -> str | None:
        row = self.db.execute(
            'SELECT check_id FROM screen_check_exposure WHERE show_id = ? AND screen = ?',
            (show_id, screen),
        ).fetchone()
        return None if row is None else row[0]

    def guard_exposure(self, show_id: str, screen: str, check_id: str) -> None:
        held = self.exposing_check(show_id, screen)
        if held is None:
            self.db.execute(
                'INSERT INTO screen_check_exposure (show_id, screen, check_id) VALUES (?, ?, ?)',
                (show_id, screen, check_id),
            )
        elif held != check_id:
            raise FileExistsError('exposure_conflict')

    def release_exposure(self, show_id: str, screen: str, check_id: str) -> None:
        changed = self.db.execute(
            'DELETE FROM screen_check_exposure WHERE show_id = ? AND screen = ? AND check_id = ?',
            (show_id, screen, check_id),
        )
        if changed.rowcount != 1:
            raise RuntimeError('exposure guard is missing')
