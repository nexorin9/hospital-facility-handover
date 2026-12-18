"""取数适配层：把院内各种取数形态归一为同一内部结构 :class:`Episode`。"""

from __future__ import annotations

from .file_drop import IngestError, read_duty_log_xlsx

__all__ = ["IngestError", "read_duty_log_xlsx"]
