"""Учёт времени игры по сборкам.

Пишет одну строку на каждую сессию в ``config.json``:

    "playtime": {"1.20.1-forge-47.4.28": {"total": 4567, "sessions": 3,
                  "last": "2026-12-01 19:20"}}

Время в секундах. Считать по процессу невозможно, если лаунчер закрыли
раньше игры, поэтому сессия стартует при запуске и закрывается при выходе
из игры или при следующем запуске лаунчера.
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from . import paths

KEY = "playtime"
MAX_SECONDS = 12 * 60 * 60
MIN_SAVE = 30


def _bucket(cfg: dict) -> dict:
    raw = cfg.get(KEY)
    return raw if isinstance(raw, dict) else {}


def record(cfg: dict, instance_id: str, seconds: float) -> bool:
    """Добавляет сессию к сборке. Возвращает True, если что-то записано."""
    instance_id = str(instance_id or "")
    value = int(max(0, min(MAX_SECONDS, seconds)))
    if not instance_id or value < MIN_SAVE:
        return False
    bucket = _bucket(cfg)
    item = bucket.get(instance_id)
    if not isinstance(item, dict):
        item = {"total": 0, "sessions": 0}
    item["total"] = int(item.get("total") or 0) + value
    item["sessions"] = int(item.get("sessions") or 0) + 1
    item["last"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    bucket[instance_id] = item
    cfg[KEY] = bucket
    return True


def total(cfg: dict, instance_id: str) -> int:
    item = _bucket(cfg).get(str(instance_id or ""))
    if not isinstance(item, dict):
        return 0
    try:
        return int(item.get("total") or 0)
    except (TypeError, ValueError):
        return 0


def sessions(cfg: dict, instance_id: str) -> int:
    item = _bucket(cfg).get(str(instance_id or ""))
    if not isinstance(item, dict):
        return 0
    try:
        return int(item.get("sessions") or 0)
    except (TypeError, ValueError):
        return 0


def last_played(cfg: dict, instance_id: str) -> str:
    item = _bucket(cfg).get(str(instance_id or ""))
    return str(item.get("last") or "") if isinstance(item, dict) else ""


def grand_total(cfg: dict) -> int:
    return sum(total(cfg, key) for key in _bucket(cfg))


def human(seconds: float) -> str:
    """Короткий вид: 45 мин, 3 ч 20 мин, 1 ч."""
    minutes = int(max(0, seconds) // 60)
    if minutes < 1:
        return "меньше минуты"
    if minutes < 60:
        return f"{minutes} мин"
    hours, rest = divmod(minutes, 60)
    if rest == 0:
        return f"{hours} ч"
    if hours >= 100:
        return f"{hours} ч"
    return f"{hours} ч {rest:02d} мин"


class Session:
    """Открытая сессия: помнит момент старта и сборку."""

    def __init__(self, instance_id: str) -> None:
        self.instance_id = str(instance_id or "")
        self.started = time.monotonic()
        self.stamp = time.time()

    def elapsed(self) -> float:
        return max(0.0, time.monotonic() - self.started)

    def stop(self, cfg: dict) -> int:
        """Закрывает сессию и возвращает записанные секунды."""
        seconds = int(self.elapsed())
        if record(cfg, self.instance_id, seconds):
            paths.save_config(cfg)
            return seconds
        return 0
