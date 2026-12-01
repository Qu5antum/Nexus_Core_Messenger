from .base_exception import BaseAppException


class AccessDeniedException(BaseAppException):
    def __init__(self, message, status_code = 403):
        super().__init__(message, status_code)