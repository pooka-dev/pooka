"""Rule detector shared by the chat guard and protected document runtime."""

from pipeline.privacy.rules import Match, detect

__all__ = ["Match", "detect"]
