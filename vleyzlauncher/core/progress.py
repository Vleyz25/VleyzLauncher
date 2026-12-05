"""Прототип учёта действий игрока в Minecraft.

Источник данных - только файлы игры, ничего не подменяем и не пишем в мир:

* ``saves/<мир>/stats/<uuid>.json`` - счётчики Mojang (добыто блоков, убито
  мобов, скрафчено, пройдено метров и т.д.);
* ``saves/<мир>/advancements/<uuid>.json`` - выполненные достижения.

Модуль умеет собрать сводку по всем мирам сборки, превратить её в список
«событий» (первый блок, первый крафт, первый алмаз) и сохранить снимок в
``<instance>/progress.json``. Дальше на этом можно строить квесты и магазин,
но пока учёт ни к чему не подключён - только сбор данных.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from . import instances

log = logging.getLogger(__name__)

STATS_DIR = "stats"
ADVANCEMENTS_DIR = "advancements"
SNAPSHOT_NAME = "progress.json"
MAX_WORLD_FILES = 200

EVENTS = (
    ("first_block", "Первый добытый блок", "minecraft:mined", 1),
    ("first_craft", "Первый крафт", "minecraft:crafted", 1),
    ("first_kill", "Первый убитый моб", "minecraft:killed", 1),
    ("first_death", "Первая смерть", "minecraft:custom", 0),
    ("first_diamond", "Первый алмаз", "minecraft:mined", 1),
)


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _sum_stats(path: Path) -> dict:
    """Суммирует секции stats по всем видам действий."""
    data = _read_json(path)
    raw = data.get("stats")
    if not isinstance(raw, dict):
        return {}
    totals: dict[str, dict[str, int]] = {}
    for section, values in raw.items():
        if not isinstance(values, dict):
            continue
        bucket: dict[str, int] = {}
        for key, value in values.items():
            try:
                bucket[str(key)] = bucket.get(str(key), 0) + int(value)
            except (TypeError, ValueError):
                continue
        if bucket:
            totals[str(section)] = bucket
    return totals


def _merge(base: dict, extra: dict) -> dict:
    for section, values in extra.items():
        target = base.setdefault(section, {})
        for key, value in values.items():
            target[key] = target.get(key, 0) + value
    return base


def _done_advancements(path: Path) -> list[str]:
    data = _read_json(path)
    done: list[str] = []
    for key, value in data.items():
        if isinstance(value, dict) and value.get("done"):
            done.append(str(key))
    return done


def scan(data_dir: Path, instance_id: str) -> dict:
    """Сводка по всем мирам сборки: счётчики, достижения и события."""
    saves = instances.saves_dir(data_dir, instance_id)
    worlds: list[dict] = []
    totals: dict[str, dict[str, int]] = {}
    achievements: set[str] = set()
    if saves.is_dir():
        for world in sorted(saves.iterdir()):
            if not world.is_dir():
                continue
            stats: dict[str, dict[str, int]] = {}
            stats_dir = world / STATS_DIR
            if stats_dir.is_dir():
                for path in sorted(stats_dir.glob("*.json"))[:MAX_WORLD_FILES]:
                    _merge(stats, _sum_stats(path))
            done: list[str] = []
            adv_dir = world / ADVANCEMENTS_DIR
            if adv_dir.is_dir():
                for path in sorted(adv_dir.glob("*.json"))[:MAX_WORLD_FILES]:
                    done.extend(_done_advancements(path))
            if not stats and not done:
                continue
            _merge(totals, stats)
            achievements.update(done)
            worlds.append({
                "name": world.name,
                "stats": stats,
                "achievements": sorted(set(done)),
            })
    return {
        "worlds": worlds,
        "totals": totals,
        "achievements": sorted(achievements),
        "events": events(totals, achievements),
        "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _nested(totals: dict, section: str, key: str = "") -> int:
    values = totals.get(section) or {}
    if key:
        try:
            return int(values.get(key, 0))
        except (TypeError, ValueError):
            return 0
    return sum(values.values())


def events(totals: dict, achievements: set[str] | list[str] | None = None) -> list[dict]:
    """Превращает счётчики в список понятных действий для квестов."""
    done = set(achievements or ())
    result: list[dict] = []

    mined = _nested(totals, "minecraft:mined")
    crafted = _nested(totals, "minecraft:crafted")
    killed = _nested(totals, "minecraft:killed")
    deaths = _nested(totals, "minecraft:custom", "minecraft:deaths")
    diamonds = _nested(totals, "minecraft:mined", "minecraft:diamond_ore")

    def add(key: str, title: str, value: int, need: int = 1) -> None:
        if value >= need:
            result.append({"id": key, "title": title, "value": value, "done": True})

    add("first_block", "Первый добытый блок", mined)
    add("hundred_blocks", "Сотня блоков", mined, 100)
    add("first_craft", "Первый крафт", crafted)
    add("first_kill", "Первый убитый моб", killed)
    add("first_death", "Первая смерть", deaths)
    add("first_diamond", "Первый алмаз", diamonds)
    add("first_advancement", "Первое достижение", len(done))
    add("ten_advancements", "Десять достижений", len(done), 10)
    return result


def snapshot_path(data_dir: Path, instance_id: str) -> Path:
    return instances.path(data_dir, instance_id) / SNAPSHOT_NAME


def save_snapshot(data_dir: Path, instance_id: str) -> Path | None:
    """Складывает сводку в progress.json рядом со сборкой."""
    data = scan(data_dir, instance_id)
    if not data["worlds"]:
        return None
    target = snapshot_path(data_dir, instance_id)
    try:
        target.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as exc:
        log.warning("снимок прогресса не записан: %s", exc)
        return None
    return target


def diff(previous: dict, current: dict) -> list[dict]:
    """События, которых не было в прошлом снимке."""
    before = {item.get("id") for item in (previous.get("events") or [])}
    return [item for item in (current.get("events") or []) if item.get("id") not in before]
