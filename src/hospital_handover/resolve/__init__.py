"""设施实体归一：把院内的各种叫法归到同一个设施主键。"""

from __future__ import annotations

from .aliases import facility_id_for, facility_key, normalize_mention

__all__ = ["facility_id_for", "facility_key", "normalize_mention"]
