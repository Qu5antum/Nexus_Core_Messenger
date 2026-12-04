from abc import ABC, abstractmethod
from sqlalchemy import select
from uuid import UUID
from typing import Dict, Any, Sequence, Optional

from sqlalchemy.ext.asyncio import AsyncSession


class AbstractRepository(ABC):
    @abstractmethod
    async def create(self, data: dict) -> Any:
        raise NotImplementedError
    
    @abstractmethod
    async def get(self, id: UUID) -> Any:
        raise NotImplementedError

    @abstractmethod
    async def get_obj(self, id: UUID) -> Any:
        raise NotImplementedError

    @abstractmethod
    async def get_all(self):
        raise NotImplementedError

    @abstractmethod
    async def update(self, obj: Any, data: Dict[str, Any]) -> Any:
        raise NotImplementedError

    @abstractmethod
    async def delete(self, obj: Any) -> Any:
        raise NotImplementedError

    @abstractmethod
    async def add_all(self, obj_list: Sequence[Any]) -> None:
        raise NotImplementedError


class BaseRepository(AbstractRepository):
    model = None

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, **kwargs) -> Any:
        try:
            new_object = self.model(**kwargs)  
            self.session.add(new_object)
            await self.session.flush()
            await self.session.refresh(new_object)

        except:
            await self.session.rollback()
            raise

        return new_object

    async def get(self, id: UUID) -> Any:
        obj = await self.session.get(self.model, id)

        return obj
    
    async def get_obj(self, id: UUID) -> Optional[Any]:
        obj = await self.session.execute(
            select(self.model).where(self.model.id == id)
        )

        return obj.scalar_one_or_none()
     
    async def get_all(self) -> list[Any]:
        result = await self.session.execute(select(self.model))

        return result.scalars().all()
    
    async def update(self, obj: Any, data: Dict[str, Any]) -> Any:
        try:
            for key, value in data.items():
                if hasattr(obj, key):
                    setattr(obj, key, value)
            
            await self.session.commit()
            await self.session.refresh(obj)

            return obj

        except:
            await self.session.rollback()
            raise

    async def delete(self, obj: Any) -> Any:
        try:
            await self.session.delete(obj)
            await self.session.commit()

            return obj
        
        except:
            await self.session.rollback()
            raise

    async def add_all(self, obj_list: Sequence[Any]) -> None:
        self.session.add_all(obj_list)
        await self.session.flush()
        await self.session.commit()
        return None