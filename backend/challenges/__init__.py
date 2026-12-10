"""Challenge families. Importing this package registers every family."""

from challenges import attention, biometric, cognitive, dynamic, perceptual, reasoning, visual  # noqa: F401
from challenges.registry import exists, families, for_mode, get, names  # noqa: F401
