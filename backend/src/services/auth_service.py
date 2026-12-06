from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from jose import JWTError
from datetime import timedelta
import logging
from uuid import UUID
from typing import Callable

from src.exception_handlers.user_exceptions import UnauthorizedException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.auth.utils import verify_password, hash_password
from src.core.config import settings
from src.auth.jwt_handler import JWTHandler
from src.api.schemas.user_schema import UserCreate
from src.transactions.unit_of_work import UnitOfWork

logger = logging.getLogger("auth")


class AuthService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], jwt_handler: JWTHandler):
        self.uow_factory = uow_factory
        self.jwt_handler = jwt_handler

    async def auth_user(self, credents: OAuth2PasswordRequestForm) -> dict[str, str]:
        async with self.uow_factory() as uow:
            user = await uow.users.get_user_with_username(username=credents.username)

            if not user:
                logger.warning(
                    "User not found",
                    extra={"username": credents.username},
                )

                raise NotFoundException("User not found.")

            if not verify_password(credents.password, user.password):
                logger.warning(
                    "Invalid credentials",
                    extra={"username": credents.username},
                )

                raise UnauthorizedException("Invalid credentials.")

            if not user.is_active:
                logger.warning(
                    "Inactive user login attempt",
                    extra={"user_id": str(user.id)},
                )
                
                raise UnauthorizedException("User is inactive.")

        user_id_str = str(user.id)
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

        access_token = self.jwt_handler.create_access_token(
            subject=user_id_str,
            role=user.role,
            expires_delta=access_token_expires,
        )

        refresh_token = self.jwt_handler.create_refresh_token(
            subject=user_id_str,
        )

        logger.info(
            "User login success",
            extra={"user_id": user_id_str},
        )

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "role": user.role,
        }
    
    async def refresh_token(self, refresh_token: str) -> dict[str, str]:
        try:
            payload = self.jwt_handler.decode_token(refresh_token)

        except JWTError:
            logger.warning(
                "Invalid or expired refresh token",
                exc_info=True,
            )

            raise UnauthorizedException("Token expired.")

        if payload.get("token_type") != "refresh":
            logger.warning("Invalid token type")

            raise UnauthorizedException("Invalid token type.")

        subject = payload.get("sub")

        if not subject:
            raise UnauthorizedException("Invalid token payload.")

        try:
            user_id = UUID(str(subject))

        except (ValueError, TypeError):
            logger.warning(
                "Invalid UUID in refresh token subject",
                extra={"sub": subject},
            )

            raise UnauthorizedException("Invalid token payload.")

        async with self.uow_factory() as uow:
            user = await uow.users.get(user_id)

            if not user:
                logger.warning(
                    "User not found for refresh token",
                    extra={"user_id": str(user_id)},
                )

                raise NotFoundException("User not found.")

            if not user.is_active:
                logger.warning(
                    "Inactive user refresh token attempt",
                    extra={"user_id": str(user.id)},
                )

                raise UnauthorizedException("User is inactive.")

        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

        access_token = self.jwt_handler.create_access_token(
            subject=str(user.id),
            role=user.role,
            expires_delta=access_token_expires,
        )

        logger.info(
            "Refresh token success",
            extra={"user_id": str(user.id)},
        )

        return {
            "access_token": access_token,
            "token_type": "bearer",
        }
    
    async def add_new_user(self, user: UserCreate) -> dict[str, str]:
        try:
            async with self.uow_factory() as uow:
                existing_user= await uow.users.get_user_with_username(username=user.username)

                if existing_user:
                    logger.warning(
                        "User already exists",
                        extra={"username": user.username}
                    )
                    raise BadRequestException("The user already exists.")

                
                hashed_password = hash_password(user.password)
                
                new_user = await uow.users.create(
                    username=user.username,
                    password=hashed_password,
                    role=user.role,
                    phone_number=user.phone_number
                )     

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Database insert error: {e}",
                exc_info=True,
                extra={"username": user.username}
            )

            raise DatabaseException("Database error") from e

        logger.info(
            "User inserted in db",
            extra={"username": str(new_user.id)}
        )
        
        return {"detail": "The user has been successfully registered"}  
    