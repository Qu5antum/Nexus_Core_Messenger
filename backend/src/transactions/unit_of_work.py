from abc import ABC, abstractmethod
from types import TracebackType
from typing import Callable, Optional, Type
from sqlalchemy.ext.asyncio import AsyncSession

from src.repositories.chat_repository import ChatRepository
from src.repositories.chat_participant_repository import ChatParticipantRepository
from src.repositories.message_repository import MessageRepository
from src.repositories.message_attachment_repository import MessageAttachmentRepository
from src.repositories.user_repository import UserRepository
from src.repositories.user_contact_repository import UserContactRepository


class AbstractUnitOfWork(ABC):
    session: AsyncSession

    async def __aenter__(self) -> "AbstractUnitOfWork":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        if exc_type:
            await self.rollback()
        else:
            await self.commit()

    @abstractmethod
    async def commit(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def rollback(self) -> None:
        raise NotImplementedError


class UnitOfWork(AbstractUnitOfWork):
    def __init__(self, session_factory: Callable[[], AsyncSession]):
        self.session_factory = session_factory

    async def __aenter__(self) -> "UnitOfWork":
        self.session = self.session_factory()
        self.chats = ChatRepository(self.session)
        self.chat_participants = ChatParticipantRepository(self.session)
        self.messages = MessageRepository(self.session)
        self.message_attachments = MessageAttachmentRepository(self.session)
        self.users = UserRepository(self.session)
        self.user_contacts = UserContactRepository(self.session)
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        try:
            await super().__aexit__(exc_type, exc, tb)
        finally:
            await self.session.close()

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()

    async def flush(self) -> None:
        await self.session.flush()
