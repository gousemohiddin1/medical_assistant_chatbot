import hashlib
import re

import pytest
from chromadb import Documents, EmbeddingFunction, Embeddings

from app.config import Settings, load_settings

FAKE_DIMENSIONS = 512


class FakeEmbedder(EmbeddingFunction[Documents]):
    """Turns each word into a bucket of a 512-number vector: no model, no download."""

    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        vectors = []
        for text in input:
            vector = [0.0] * FAKE_DIMENSIONS
            for word in re.findall(r"\w+", text.lower()):
                bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % FAKE_DIMENSIONS
                vector[bucket] += 1.0
            vectors.append(vector if any(vector) else [1.0] + [0.0] * (FAKE_DIMENSIONS - 1))
        return vectors

    @staticmethod
    def name() -> str:
        return "test-fake"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "FakeEmbedder":
        return FakeEmbedder()


@pytest.fixture
def settings() -> Settings:
    """The default settings, read from an empty environment."""
    return load_settings({})


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture(autouse=True)
def no_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never read the real .env (it may hold a live API key). A test of the .env loading
    itself puts the real loader back and points REPO_ROOT at a temporary folder."""
    monkeypatch.setattr("app.config.load_dotenv", lambda *args, **kwargs: False)


@pytest.fixture(autouse=True)
def fresh_word_counts() -> None:
    """The rare-word counts are remembered per collection; each test starts without them."""
    from app.keyword import clear_indexes
    from app.terms import clear_counts

    clear_counts()
    clear_indexes()


@pytest.fixture(autouse=True)
def fresh_abbreviations() -> None:
    from app.abbreviations import clear_definitions

    clear_definitions()
