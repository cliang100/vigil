"""Decides when a run of results opens or closes an incident."""

from dataclasses import dataclass
from typing import Literal

Transition = Literal["opened", "resolved"] | None


@dataclass
class Tracker:
    fail_after: int
    recover_after: int
    down: bool = False
    fails: int = 0
    passes: int = 0

    def record(self, ok: bool) -> Transition:
        if ok:
            self.fails = 0
            self.passes += 1
            if self.down and self.passes >= self.recover_after:
                self.down = False
                return "resolved"
            return None
        self.passes = 0
        self.fails += 1
        if not self.down and self.fails >= self.fail_after:
            self.down = True
            return "opened"
        return None
