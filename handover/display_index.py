from dataclasses import dataclass

from display.receipts import PresentReceipt
from program.layout import SCREEN_POSITIONS


@dataclass(frozen=True, slots=True)
class DisplayEntry:
    operation_id: str
    frame_id: str
    scene: int
    sequence: int


def build_display_index(receipts: tuple[PresentReceipt, ...]) -> dict[str, list[DisplayEntry]]:
    screens = {screen: [] for screen in SCREEN_POSITIONS}
    for receipt in receipts:
        screens[receipt.screen].append(DisplayEntry(
            receipt.operation_id, receipt.frame_id, receipt.scene, receipt.sequence
        ))
    for entries in screens.values():
        entries.sort(key=lambda entry: entry.sequence)
    return screens
