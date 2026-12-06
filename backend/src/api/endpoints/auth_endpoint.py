from fastapi import APIRouter, Depends, Body, Request
from fastapi.security import OAuth2PasswordRequestForm
from typing import Callable

from src.services.auth_service import AuthService
from src.api.schemas.user_schema import UserCreate
from src.auth.jwt_handler import JWTHandler
from src.api.schemas.token_schema import RefreshTokenRequest
from src.redis.rate_limiter import RateLimiter
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory

jwt_handler = JWTHandler()

auth_route = APIRouter(
    prefix="/api/user",
    tags=["Auth"]
)

async def limit_auth(request: Request) -> None:
    limiter: RateLimiter = request.app.state.auth_limiter
    await limiter.check(request)

async def get_auth_service(uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory)):
    return AuthService(uow_factory=uow_factory, jwt_handler=jwt_handler)


@auth_route.post("/register", dependencies=[Depends(limit_auth)], status_code=201)
async def register(
    user: UserCreate = Body(),
    auth_service: AuthService = Depends(get_auth_service),
):
    return await auth_service.add_new_user(user=user)


@auth_route.post("/login", dependencies=[Depends(limit_auth)], status_code=201)
async def login(
    user: OAuth2PasswordRequestForm = Depends(),
    auth_service: AuthService = Depends(get_auth_service)
):
    return await auth_service.auth_user(credents=user)
    

@auth_route.post("/refresh", dependencies=[Depends(limit_auth)], status_code=201)
async def refresh(
    body: RefreshTokenRequest,
    auth_service: AuthService = Depends(get_auth_service)
):
    return await auth_service.refresh_token(refresh_token=body.token)
