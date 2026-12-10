"""Прогон миграций на переданном соединении."""

from __future__ import annotations

from alembic import context

config = context.config


def run_migrations_online() -> None:
    """Использовать соединение, которое открыл сервис чатов."""
    connection = config.attributes.get("connection")
    if connection is None:
        raise RuntimeError("соединение миграции не передано")
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
