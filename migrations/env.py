from logging.config import fileConfig
from typing import Any, Literal

from alembic import context

from app.core.db import get_engine
from app.models import Base
from app.models.base import UTCDateTime

if context.config.config_file_name:
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)


def render_item(kind: str, item: Any, _context: Any) -> str | Literal[False]:
    # Migrations use the plain column type, so they never import application code.
    if kind == "type" and isinstance(item, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


with get_engine().connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_item=render_item,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()
