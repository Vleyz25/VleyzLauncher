"""Проверка обновлений по последнему релизу GitHub."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from .. import APP_VERSION
from . import net

log = logging.getLogger(__name__)

REPO = "Vleyz25/VleyzLauncher"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE_URL = f"https://github.com/{REPO}/releases/latest"
GITHUB_HOSTS = ("github.com", "githubusercontent.com")


def has_digest(info: dict) -> bool:
    """Есть ли у релиза корректная контрольная сумма SHA256 установщика."""
    digest = str((info or {}).get("digest") or "").strip().lower()
    if not digest.startswith("sha256:"):
        return False
    value = digest.split(":", 1)[1]
    return len(value) == 64 and all(ch in "0123456789abcdef" for ch in value)


def _check_setup_url(url: str) -> str:
    """Оставляет адрес установщика, только если это https на GitHub."""
    if not url:
        return ""
    try:
        return net.validate_url(url, GITHUB_HOSTS)
    except net.DownloadError as exc:
        log.info("адрес установщика отклонён: %s", exc)
        return ""


def release_url(info: dict) -> str:
    """Страница релиза для открытия в браузере."""
    url = str((info or {}).get("url") or "")
    if not url:
        return PAGE_URL
    try:
        return net.validate_url(url, GITHUB_HOSTS)
    except net.DownloadError:
        return PAGE_URL


def _parts(value: str) -> tuple[int, ...]:
    return tuple(int(item) for item in re.findall(r"\d+", str(value))[:3])


def is_newer(latest: str, current: str = APP_VERSION) -> bool:
    """Сравнить версии по числам: 1.10 новее 1.6, строка 'v' не мешает."""
    left = _parts(latest)
    right = _parts(current)
    if not left:
        return False
    width = max(len(left), len(right))
    left += (0,) * (width - len(left))
    right += (0,) * (width - len(right))
    return left > right


_TAG_RE = re.compile(r"/releases/tag/([^/?#\s]+)")


def _latest_tag_from_web() -> str:
    """Узнать тег последнего релиза через страницу releases/latest без API.

    GitHub API без токена ограничен 60 запросами в час на IP; при общей
    сети запросы с разных машин делят один лимит, и обновление не приходит.
    Страница редиректит на тег релиза и не имеет такого лимита.
    """
    try:
        final = net.fetch_final_url(PAGE_URL, timeout=8, retries=1)
    except net.DownloadError as exc:
        log.info("страница релиза недоступна: %s", exc)
        return ""
    found = _TAG_RE.search(final)
    return found.group(1) if found else ""


def _from_api(current: str) -> dict | None:
    data = net.fetch_json(API_URL, timeout=8, retries=1)
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "").strip()
    if not is_newer(tag, current):
        return None
    setup = None
    executables = []
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "")
        if not name.lower().endswith(".exe"):
            continue
        executables.append(asset)
        if "setup" in name.lower():
            setup = asset
            break
    if setup is None and executables:
        setup = executables[0]
    return {
        "version": tag.lstrip("vV") or tag,
        "tag": tag,
        "url": str(data.get("html_url") or PAGE_URL),
        "setup_url": _check_setup_url(str((setup or {}).get("browser_download_url") or "")),
        "setup_size": int((setup or {}).get("size") or 0),
        "digest": str((setup or {}).get("digest") or ""),
        "notes": str(data.get("body") or "").strip()[:700],
        "published_at": str(data.get("published_at") or ""),
    }


def _from_web(current: str) -> dict | None:
    tag = _latest_tag_from_web()
    if not tag or not is_newer(tag, current):
        return None
    version = tag.lstrip("vV") or tag
    return {
        "version": version,
        "tag": tag,
        "url": f"https://github.com/{REPO}/releases/tag/{tag}",
        "setup_url": _check_setup_url(
            f"https://github.com/{REPO}/releases/latest/download/VleyzLauncher-Setup.exe"
        ),
        "setup_size": 0,
        "digest": "",
        "notes": "",
        "published_at": "",
    }


def check(current: str = APP_VERSION) -> dict | None:
    """Вернуть описание нового релиза или None, если обновляться не нужно.

    Сначала GitHub API: он отдаёт размер, SHA256 и заметки релиза.
    Если API ответил ошибкой (обычно лимит 60 запросов в час на общий IP),
    проверяем через страницу releases/latest, у которой лимита нет.
    """
    try:
        return _from_api(current)
    except net.DownloadError as exc:
        log.info("API обновлений не ответил: %s", exc)
    try:
        return _from_web(current)
    except net.DownloadError as exc:
        log.info("проверка обновлений не удалась: %s", exc)
        return None


def download_url(info: dict) -> str:
    return str(info.get("setup_url") or info.get("url") or PAGE_URL)


def download_update(info: dict, dest: Path, on_bytes=None, cancel=None) -> Path:
    """Скачать установщик обновления и проверить его размер и SHA256."""
    url = str(info.get("setup_url") or "")
    if not url:
        raise net.DownloadError("в последнем релизе нет установщика")
    if not has_digest(info):
        raise net.DownloadError(
            "В описании обновления нет контрольной суммы SHA256 установщика — скачивание отменено"
        )
    url = net.validate_url(url, GITHUB_HOSTS)
    dest = Path(dest)
    net.download(
        url,
        dest,
        size=int(info.get("setup_size") or 0) or None,
        on_bytes=on_bytes,
        cancel=cancel,
        allowed_hosts=GITHUB_HOSTS,
    )
    if net.sha256_file(dest) != str(info.get("digest") or "").strip().lower().split(":", 1)[1]:
        dest.unlink(missing_ok=True)
        raise net.DownloadError("SHA256 установщика не совпал")
    return dest


def install_command(setup: Path, target: Path) -> list[str]:
    """Команда тихой установки поверх текущей папки с перезапуском.

    cmd ждёт пару секунд, чтобы лаунчер успел закрыться и отпустил exe.
    """
    inner = (
        f'timeout /t 2 /nobreak >nul & "{setup}" '
        f'--silent --dir "{target}" --no-shortcuts --run'
    )
    return ["cmd", "/c", inner]
