# Fix #2: was "from bot.handlers import admin, user" — a self-referential import
# that causes a circular import. Import the submodules directly instead.
from bot.handlers import admin  # noqa: F401
from bot.handlers import user   # noqa: F401

__all__ = ["admin", "user"]
