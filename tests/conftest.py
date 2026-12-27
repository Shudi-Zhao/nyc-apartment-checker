import pytest

from nyc_checker.config import DB_PATH
from nyc_checker.store import Store


@pytest.fixture(scope="session")
def store():
    if not DB_PATH.exists():
        pytest.skip("no database; run 'make data'")
    return Store()
