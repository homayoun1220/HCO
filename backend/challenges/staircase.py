"""Per-user adaptive difficulty: a transformed up/down staircase.

Default 2-up/1-down (Levitt 1971): two passes in a row raise the level by one,
any failure lowers it by one. This converges near the level a person passes
~70.7% of the time. The state is not stored separately: it is replayed from
the session's trials for that family, each of which records the difficulty
it was issued at, so every decision can be audited from the trial table.
"""

from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

from challenges.base import ChallengeFamily

# Session modes in which difficulty adapts. The Prolific study stays fixed.
ADAPTIVE_MODES = frozenset({"self_test", "lab"})


@dataclass(frozen=True)
class Staircase:
    up_after: int = 2  # consecutive passes needed to step up
    down_after: int = 1  # consecutive failures needed to step down
    start: Optional[int] = None  # default: the family's default difficulty

    def next_level(self, family: ChallengeFamily, history: Iterable[Tuple[Optional[int], Optional[bool]]]) -> int:
        """Difficulty for the next trial given (difficulty, passed) of earlier ones.

        A trial that was never answered (passed is None) counts as a failure.
        """
        level = family.clamp_difficulty(self.start if self.start is not None else family.default_difficulty)
        passes = fails = 0
        for difficulty, passed in history:
            if difficulty is not None:
                level = family.clamp_difficulty(difficulty)
            if passed:
                passes, fails = passes + 1, 0
                if passes >= self.up_after:
                    level, passes = family.clamp_difficulty(level + 1), 0
            else:
                passes, fails = 0, fails + 1
                if fails >= self.down_after:
                    level, fails = family.clamp_difficulty(level - 1), 0
        return level


DEFAULT = Staircase()
