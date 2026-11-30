from dataclasses import dataclass

from frames.catalog import FrameCatalog
from program.drafts import require_text
from program.scenes import Scene


SCREEN_POSITIONS = ('main', 'aux')


@dataclass(frozen=True, slots=True)
class ScreenAssignment:
    scene: int
    screen: str
    frame_id: str


def require_screen(screen: str) -> str:
    if screen not in SCREEN_POSITIONS:
        raise ValueError('invalid_screen')
    return screen


def build_layout(scenes: tuple[Scene, ...], catalog: FrameCatalog) -> tuple[ScreenAssignment, ...]:
    assignments = []
    seen = set()
    checked_frames = set()
    for scene in scenes:
        if not isinstance(scene.screens, dict) or set(scene.screens) != set(SCREEN_POSITIONS):
            raise ValueError('incomplete_scene_screens')
        for screen in SCREEN_POSITIONS:
            frames = scene.screens[screen]
            if not isinstance(frames, list) or not frames:
                raise ValueError('incomplete_scene_screens')
            for candidate in frames:
                frame_id = require_text(candidate)
                key = (screen, frame_id)
                if key in seen:
                    raise ValueError('ambiguous_frame_assignment')
                if frame_id not in checked_frames:
                    if not catalog.exists(frame_id):
                        raise ValueError('unknown_frame')
                    checked_frames.add(frame_id)
                seen.add(key)
                assignments.append(ScreenAssignment(scene.number, screen, frame_id))
    return tuple(assignments)


def find_assignment(assignments: tuple[ScreenAssignment, ...], screen: str,
                    frame_id: str) -> ScreenAssignment:
    require_screen(screen)
    for assignment in assignments:
        if assignment.screen == screen and assignment.frame_id == frame_id:
            return assignment
    raise ValueError('frame_not_assigned_to_screen')
