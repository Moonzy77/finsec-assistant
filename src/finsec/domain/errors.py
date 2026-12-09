from __future__ import annotations

class DomainError(Exception):
    def __init__(self, code: str, message_ru: str, record_no: int | None = None,
                 field: str | None = None, details_safe: dict[str, int | str] | None = None):
        super().__init__(message_ru)
        self.code = code
        self.message_ru = message_ru
        self.record_no = record_no
        self.field = field
        self.details_safe = details_safe or {}
