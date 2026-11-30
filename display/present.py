import sqlite3

from display.device import SimulatedDisplay
from display.receipts import PresentReceipt, ReceiptLedger
from display.session import ScreenStore
from program.layout import find_assignment, require_screen
from program.release import ShowBookStore
from screencheck.service import note_flip, present_blocked


def present(db: sqlite3.Connection, show_id: str, screen: str, frame_id: str,
            operation_id: str) -> PresentReceipt:
    require_screen(screen)
    previous = ReceiptLedger(db).by_operation(operation_id)
    if previous is not None:
        if (previous.show_id, previous.screen, previous.frame_id) != (show_id, screen, frame_id):
            raise FileExistsError('operation_conflict')
        return previous

    book = ShowBookStore(db).require(show_id)
    assignment = find_assignment(book.assignments, screen, frame_id)
    if present_blocked(db, show_id, screen) is not None:
        raise FileExistsError('check_pending')
    sequence = ScreenStore(db).advance(show_id, assignment)
    receipt = PresentReceipt(operation_id, show_id, screen, frame_id, assignment.scene, sequence)
    receipt = SimulatedDisplay(db).confirm_flip(receipt)
    note_flip(db, show_id, screen)
    return receipt
