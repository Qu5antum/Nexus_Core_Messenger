from .base_exception import BaseAppException


class ForbiddenException(BaseAppException):
    def __init__(
        self,
        message=None,
        status_code=403,
        detail=None,
        code=None,
    ):
        if detail is not None:
            if isinstance(detail, dict):
                message = detail
            else:
                message = {
                    "code": code or "forbidden",
                    "message": detail,
                }

        super().__init__(message, status_code)