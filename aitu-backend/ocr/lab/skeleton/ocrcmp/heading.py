"""The heading parser moved to ``aitu_backend.skeleton.heading`` (run-time code); this keeps the lab imports working."""

from aitu_backend.skeleton.heading import *  # noqa: F401,F403
from aitu_backend.skeleton.heading import STOP, __all__, norm_words, parse_heading, roman_to_int, strip_accents  # noqa: F401
