from dataclasses import dataclass

from capture.records import CaptureRecord, ScreenProof
from display.trigger import PressEvidence
from program.layout import SCREEN_POSITIONS


@dataclass(frozen=True, slots=True)
class Qualification:
    status: str
    proofs: tuple[ScreenProof, ...] = ()


def qualify_capture(record: CaptureRecord, evidence: tuple[PressEvidence, ...]) -> Qualification:
    by_screen = {}
    for entry in evidence:
        press, screen, receipt = entry.press, entry.screen, entry.receipt
        if (press.press_id, press.show_id, press.capture_id) != (
            record.press_id, record.show_id, record.capture_id
        ):
            return Qualification('pending')
        if (screen not in SCREEN_POSITIONS or screen in by_screen
                or receipt.show_id != record.show_id or receipt.screen != screen):
            return Qualification('pending')
        by_screen[screen] = ScreenProof(
            screen, receipt.frame_id, receipt.sequence, receipt.scene, receipt.operation_id
        )
    if len(by_screen) != len(SCREEN_POSITIONS):
        return Qualification('pending')
    main, aux = (by_screen[screen] for screen in SCREEN_POSITIONS)
    status = 'issued' if main.scene == aux.scene else 'mixed'
    return Qualification(status, (main, aux))
