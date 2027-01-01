"""Reserved input boundary. This module opens no ports or devices."""
from dataclasses import dataclass
from typing import Literal, Protocol

@dataclass(frozen=True)
class PlayerInput:
    seconds: float
    pitch: int
    velocity: int
    kind: Literal["down","up"]
    channel: int = 0

class InputSink(Protocol):
    def accept(self, event: PlayerInput) -> None: ...
