"""Shared pytest fixtures cleanly resetting DRF throttle cache between tests."""

from __future__ import annotations

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _reset_cache_between_tests():
    cache.clear()
    yield
    cache.clear()
