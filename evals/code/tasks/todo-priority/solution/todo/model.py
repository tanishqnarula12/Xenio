from dataclasses import dataclass

PRIORITIES = ("high", "normal", "low")


@dataclass
class Todo:
    title: str
    done: bool = False
    priority: str = "normal"

    def __post_init__(self):
        if self.priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {PRIORITIES}")
