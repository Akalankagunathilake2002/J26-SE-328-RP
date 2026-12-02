from fastapi import HTTPException


class StructuredHTTPException(HTTPException):
    """HTTPException carrying extra top-level structured JSON fields alongside detail."""

    def __init__(self, status_code: int, detail: str, extra: dict | None = None):
        super().__init__(status_code=status_code, detail=detail)
        self.extra = extra or {}
