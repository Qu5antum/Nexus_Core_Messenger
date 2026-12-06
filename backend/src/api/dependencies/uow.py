from collections.abc import Callable

from src.database.db import async_session
from src.transactions.unit_of_work import UnitOfWork


def get_uow_factory() -> Callable[[], UnitOfWork]:
    """Return a callable that creates a fresh UnitOfWork per service operation."""
    def factory() -> UnitOfWork:
        return UnitOfWork(async_session)

    return factory
