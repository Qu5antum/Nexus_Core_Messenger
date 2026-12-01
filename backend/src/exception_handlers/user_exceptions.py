from .base_exception import BaseAppException


class UnauthorizedException(BaseAppException):
    """Called when the user is not authorized."""
    def __init__(self, message: str):
        super().__init__(message, status_code=401)
