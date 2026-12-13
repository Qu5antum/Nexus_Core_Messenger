from .base_repository import BaseRepository
from src.database.models import UserContact


class UserContactRepository(BaseRepository):
    model = UserContact
