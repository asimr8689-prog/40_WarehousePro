import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from warehousepro import config, db


@pytest.fixture()
def tmp_db_path(tmp_path):
    return tmp_path / "test_warehouse.db"


@pytest.fixture()
def conn(tmp_db_path):
    connection = db.reset_database(tmp_db_path, config.SCHEMA_SQL_PATH)
    yield connection
    connection.close()
