from uuid import UUID
from typing import Callable

from src.transactions.unit_of_work import UnitOfWork


class WebsocketHelper:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]):
        self.uow_factory = uow_factory

    async def get_related_user_ids(self, user_id: UUID) -> set[UUID]:
        async with self.uow_factory() as uow:
            chat_participants = await uow.chat_participants.get_user_participant_in_chats(user_id)
                            
            chat_ids = [
                participant.chat_id
                for participant in chat_participants
            ]

            chats = await uow.chats.get_chats_by_ids(chat_ids, user_id)

            user_ids: set[UUID] = set()

            for chat in chats:
                participants = await uow.chat_participants.get_participants(
                    chat.id
                )

                for participant in participants:
                    if str(participant.user_id) != str(user_id):
                        user_ids.add(participant.user_id)

        return user_ids