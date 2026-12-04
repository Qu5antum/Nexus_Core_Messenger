import time
from fastapi import HTTPException, Request, status
import redis.asyncio as aioredis


import time
from fastapi import HTTPException, Request, status
import redis.asyncio as aioredis


class RateLimiter:
    def __init__(
        self,
        redis: aioredis.Redis,
        max_requests: int,
        window_seconds: int,
        prefix: str = "rl",
    ):
        self.redis = redis
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.prefix = prefix

    async def check(self, request: Request, identifier: str | None = None) -> None:
        key_id = identifier or (request.client.host if request.client else "unknown")
        window = int(time.time()) // self.window_seconds
        key = f"{self.prefix}:{request.url.path}:{key_id}:{window}"

        current = await self.redis.incr(key)
        if current == 1:
            await self.redis.expire(key, self.window_seconds)

        if current > self.max_requests:
            ttl = await self.redis.ttl(key)
            retry_after = ttl if ttl > 0 else self.window_seconds
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

    async def close(self) -> None:
        await self.redis.aclose()