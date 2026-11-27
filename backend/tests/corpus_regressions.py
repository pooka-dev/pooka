"""Only a reproduced, specifically identified wrong result may be an expected failure."""

import pytest


class ObservedRegression(AssertionError):
    pass


def known_failure(reason: str) -> pytest.MarkDecorator:
    return pytest.mark.xfail(strict=True, raises=ObservedRegression, reason=reason)
