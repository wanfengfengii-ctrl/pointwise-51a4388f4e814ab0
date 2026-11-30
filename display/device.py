import sqlite3

from display.receipts import PresentReceipt, ReceiptLedger


class SimulatedDisplay:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    @staticmethod
    def ensure_schema(db: sqlite3.Connection) -> None:
        db.execute('''
            CREATE TABLE IF NOT EXISTS screen_reports (
                operation_id TEXT PRIMARY KEY REFERENCES present_receipts(operation_id),
                available INTEGER NOT NULL CHECK (available IN (0, 1))
            )
        ''')

    def confirm_flip(self, receipt: PresentReceipt) -> PresentReceipt:
        # The flip and its original receipt become observable on the caller's commit.
        ReceiptLedger(self.db).append(receipt)
        self.db.execute(
            'INSERT INTO screen_reports (operation_id, available) VALUES (?, 1)',
            (receipt.operation_id,),
        )
        return receipt

    def hold_report(self, operation_id: str) -> None:
        self._set_availability(operation_id, False)

    def release_report(self, operation_id: str) -> None:
        self._set_availability(operation_id, True)

    def _set_availability(self, operation_id: str, available: bool) -> None:
        changed = self.db.execute(
            'UPDATE screen_reports SET available = ? WHERE operation_id = ?',
            (available, operation_id),
        )
        if changed.rowcount != 1:
            raise KeyError('unknown_report')

    def report_available(self, operation_id: str) -> bool:
        row = self.db.execute(
            'SELECT available FROM screen_reports WHERE operation_id = ?', (operation_id,)
        ).fetchone()
        return row is not None and row[0] == 1
