import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PresentReceipt:
    operation_id: str
    show_id: str
    screen: str
    frame_id: str
    scene: int
    sequence: int


_COLUMNS = 'operation_id, show_id, screen, frame_id, scene, sequence'


def _receipt(row: tuple) -> PresentReceipt:
    operation_id, show_id, screen, frame_id, scene, sequence = row
    return PresentReceipt(operation_id, show_id, screen, frame_id, int(scene), sequence)


class ReceiptLedger:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS present_receipts (
                operation_id TEXT PRIMARY KEY,
                show_id TEXT NOT NULL REFERENCES show_books(show_id),
                screen TEXT NOT NULL CHECK (screen IN ('main', 'aux')),
                frame_id TEXT NOT NULL REFERENCES frames(frame_id),
                scene TEXT NOT NULL,
                sequence INTEGER NOT NULL CHECK (sequence > 0),
                UNIQUE (show_id, screen, sequence)
            )
        ''')

    def append(self, receipt: PresentReceipt) -> None:
        self.db.execute(
            f'INSERT INTO present_receipts ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?)',
            (receipt.operation_id, receipt.show_id, receipt.screen, receipt.frame_id,
             str(receipt.scene), receipt.sequence),
        )

    def by_operation(self, operation_id: str) -> PresentReceipt | None:
        row = self.db.execute(
            f'SELECT {_COLUMNS} FROM present_receipts WHERE operation_id = ?', (operation_id,)
        ).fetchone()
        return None if row is None else _receipt(row)

    def by_identity(self, show_id: str, screen: str, sequence: int) -> PresentReceipt | None:
        row = self.db.execute(
            f'SELECT {_COLUMNS} FROM present_receipts '
            'WHERE show_id = ? AND screen = ? AND sequence = ?', (show_id, screen, sequence),
        ).fetchone()
        return None if row is None else _receipt(row)

    def for_show(self, show_id: str) -> tuple[PresentReceipt, ...]:
        rows = self.db.execute(
            f'SELECT {_COLUMNS} FROM present_receipts WHERE show_id = ?', (show_id,)
        )
        return tuple(_receipt(row) for row in rows)
