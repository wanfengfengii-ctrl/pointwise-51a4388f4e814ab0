from dataclasses import dataclass

from program.drafts import ShowDraft


@dataclass(frozen=True, slots=True)
class Scene:
    number: int
    screens: object


def validate_scenes(draft: ShowDraft) -> tuple[Scene, ...]:
    validated = []
    numbers = set()
    for entry in draft.scenes:
        number = entry['scene']
        if type(number) is not int or number < 1:
            raise ValueError('invalid_scene_number')
        if number in numbers:
            raise ValueError('duplicate_scene_number')
        numbers.add(number)
        validated.append(Scene(number, entry['screens']))
    return tuple(validated)
