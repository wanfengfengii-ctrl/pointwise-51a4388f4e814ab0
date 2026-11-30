from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ShowDraft:
    show_id: str
    scenes: tuple[dict, ...]


def require_text(value: object) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError('invalid_text')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise ValueError('invalid_text') from error
    return value


def parse_draft(show_id: str, scenes: object) -> ShowDraft:
    show_id = require_text(show_id)
    if not isinstance(scenes, list) or not scenes:
        raise ValueError('invalid_scene_list')
    for entry in scenes:
        if not isinstance(entry, dict) or set(entry) != {'scene', 'screens'}:
            raise ValueError('invalid_scene_entry')
    return ShowDraft(show_id, tuple(scenes))
