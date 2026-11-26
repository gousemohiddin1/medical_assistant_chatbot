import pytest

from app.config import Settings, load_settings


@pytest.fixture
def settings() -> Settings:
    """The default settings, read from an empty environment."""
    return load_settings({})
