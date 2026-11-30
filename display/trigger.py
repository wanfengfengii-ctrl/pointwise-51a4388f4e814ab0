import sqlite3
from dataclasses import dataclass

from display.device import SimulatedDisplay
from display.receipts import PresentReceipt, ReceiptLedger
from display.session import ScreenStore
from program.layout import SCREEN_POSITIONS


@dataclass(frozen=True, slots=True)
class Press:
    press_id: int
    show_id: str
    capture_id: str


@dataclass(frozen=True, slots=True)
class PressEvidence:
    press: Press
    screen: str
    receipt: PresentReceipt


class PressStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS presses (
                press_id INTEGER PRIMARY KEY,
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                capture_id TEXT NOT NULL UNIQUE
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS press_views (
                press_id INTEGER NOT NULL REFERENCES presses(press_id),
                screen TEXT NOT NULL CHECK (screen IN ('main', 'aux')),
                sequence INTEGER CHECK (sequence > 0),
                PRIMARY KEY (press_id, screen)
            )
        ''')

    def save(self, show_id: str, capture_id: str, views: dict[str, int | None]) -> Press:
        inserted = self.db.execute(
            'INSERT INTO presses (show_id, capture_id) VALUES (?, ?)', (show_id, capture_id)
        )
        press_id = inserted.lastrowid
        self.db.executemany(
            'INSERT INTO press_views (press_id, screen, sequence) VALUES (?, ?, ?)',
            [(press_id, screen, views[screen]) for screen in SCREEN_POSITIONS],
        )
        return Press(press_id, show_id, capture_id)

    def load(self, press_id: int) -> tuple[Press, dict[str, int | None]]:
        row = self.db.execute(
            'SELECT show_id, capture_id FROM presses WHERE press_id = ?', (press_id,)
        ).fetchone()
        if row is None:
            raise RuntimeError('capture press is missing')
        views = dict(self.db.execute(
            'SELECT screen, sequence FROM press_views WHERE press_id = ?', (press_id,)
        ))
        return Press(press_id, *row), views


def record_press(db: sqlite3.Connection, show_id: str, capture_id: str) -> Press:
    # This runs in the same writer transaction as acceptance, ordered with flip commits.
    screens = ScreenStore(db)
    views = {screen: screens.load(show_id, screen).sequence or None for screen in SCREEN_POSITIONS}
    return PressStore(db).save(show_id, capture_id, views)


def read_press_evidence(db: sqlite3.Connection, press_id: int) -> tuple[PressEvidence, ...]:
    press, views = PressStore(db).load(press_id)
    ledger = ReceiptLedger(db)
    device = SimulatedDisplay(db)
    evidence = []
    for screen in SCREEN_POSITIONS:
        sequence = views.get(screen)
        if sequence is None:
            continue
        receipt = ledger.by_identity(press.show_id, screen, sequence)
        if receipt is None:
            raise RuntimeError('press references a missing present receipt')
        if device.report_available(receipt.operation_id):
            evidence.append(PressEvidence(press, screen, receipt))
    return tuple(evidence)
