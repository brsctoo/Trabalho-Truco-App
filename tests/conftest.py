from random import Random

from fastapi.testclient import TestClient
import pytest

from backend.api import criar_app
from database.migrate import migrate


@pytest.fixture
def banco(tmp_path):
    caminho = tmp_path / "truco.sqlite3"
    migrate(caminho)
    return caminho


@pytest.fixture
def cliente(banco):
    with TestClient(criar_app(banco, origens=["http://localhost:5173"], rng=Random(7))) as client:
        yield client
