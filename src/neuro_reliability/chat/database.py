"""SQLite диалогов и применение миграций Alembic.

Системные метки времени лежат в текстовых колонках и не
смешиваются с нормативными датами UNDM.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy import Engine
from sqlalchemy import create_engine
from sqlalchemy import event
from sqlalchemy.engine import URL
from sqlalchemy.pool import StaticPool

_SCRIPT = Path(__file__).resolve().parent / "alembic"


def open_chat_engine(database: str | None) -> Engine:
    """Память процесса или файл SQLite."""
    if database is None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False, "timeout": 30},
            poolclass=StaticPool,
        )
    else:
        url = URL.create("sqlite", database=str(Path(database)))
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
    event.listen(engine, "connect", _enable_foreign_keys)
    return engine


def upgrade_chat_database(engine: Engine) -> None:
    """Поднять схему до головы. Повтор на той же базе пустой."""
    from alembic import command
    from alembic.config import Config

    logging.getLogger("alembic").setLevel(logging.WARNING)
    config = Config()
    config.set_main_option("script_location", str(_SCRIPT))
    # Знак % в пути Windows ломает интерполяцию ConfigParser.
    config.set_main_option(
        "sqlalchemy.url",
        str(engine.url).replace("%", "%%"),
    )
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def _enable_foreign_keys(
    dbapi_connection: Any,
    connection_record: Any,
) -> None:
    del connection_record
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
