from __future__ import annotations

import math
import random

from . import draw, theme

PALETTE = {
    "dark": {
        "small": ("#FFFFFF", "#EAF2FF", "#C8DAF0"),
        "big": ("#FFFFFF", "#F4F9FF", "#D6E5F7"),
        "ground": "#E9F2FF",
        "edge": "#BFD4EC",
        "wire": "#1B2637",
    },
    "gray": {
        "small": ("#FFFFFF", "#F2F2F2", "#D6D6D6"),
        "big": ("#FFFFFF", "#F7F7F7", "#DCDCDC"),
        "ground": "#EFEFEF",
        "edge": "#C8C8C8",
        "wire": "#343A44",
    },
    "light": {
        "small": ("#FFFFFF", "#7C8CA0", "#A6B4C4"),
        "big": ("#FFFFFF", "#8797AB", "#B2BFCe"),
        "ground": "#F5F8FC",
        "edge": "#D5DEE9",
        "wire": "#8A9099",
    },
}

BULB_COLORS = ("#FF4D4D", "#FFC44D", "#4DFF8B", "#4DA6FF", "#C77DFF", "#FF7AD9")

BIG_COUNT = 22
SMALL_COUNT = 90
GROUND_H = 40


class Snow:
    """Зимний слой лаунчера: крупные хлопья, снежный край внизу и лёгкая дымка."""

    def __init__(self, app, width: int, height: int, seed: int = 7):
        self.app = app
        self.cv = app.canvas
        self.width = width
        self.height = height
        self.rng = random.Random(seed)
        self.layer = "snow"
        self.flakes: list[dict] = []
        self.tick_id = None
        self.running = False
        self._palette()

    def _palette(self) -> None:
        conf = PALETTE.get(theme.CURRENT, PALETTE["dark"])
        self.small_colors = conf["small"]
        self.big_colors = conf["big"]
        self.ground_color = conf["ground"]
        self.edge_color = conf["edge"]

    def _new_flake(self, big: bool, y=None) -> dict:
        if big:
            r = self.rng.uniform(3.0, 5.5)
            speed = self.rng.uniform(1.4, 2.8)
        else:
            r = self.rng.uniform(0.7, 1.7)
            speed = self.rng.uniform(0.35, 1.1)
        return {
            "x": self.rng.uniform(0, self.width),
            "y": self.rng.uniform(-40, self.height - GROUND_H) if y is None else y,
            "r": r,
            "speed": speed,
            "drift": self.rng.uniform(-0.4, 0.4),
            "phase": self.rng.uniform(0, math.tau),
            "sway": self.rng.uniform(0.3, 1.1),
            "color": self.rng.choice(self.big_colors if big else self.small_colors),
            "big": big,
            "id": None,
            "halo": None,
        }

    def _spawn(self) -> None:
        self.flakes = [self._new_flake(True) for _ in range(BIG_COUNT)]
        self.flakes += [self._new_flake(False) for _ in range(SMALL_COUNT)]

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        if not self.flakes:
            self._spawn()
        self._draw_drift()
        self._draw_ground()
        for flake in self.flakes:
            self._create_item(flake)
        self._loop()

    def _create_item(self, flake: dict) -> None:
        r = flake["r"]
        x, y = flake["x"], flake["y"]
        if flake["big"]:
            flake["halo"] = self.cv.create_oval(
                x - r * 2, y - r * 2, x + r * 2, y + r * 2,
                fill=draw.mix(theme.BG_BOTTOM, flake["color"], 0.14), outline="",
                tags=(self.layer,),
            )
        flake["id"] = self.cv.create_oval(
            x - r, y - r, x + r, y + r, fill=flake["color"], outline="", tags=(self.layer,)
        )

    def _draw_drift(self) -> None:
        """Полоса холодного тумана у нижнего края окна: создаёт зимнюю глубину."""
        bottom = self.height
        for step in range(8):
            t = step / 8
            y = bottom - 22 + step * 3
            color = draw.mix(theme.BG_BOTTOM, self.ground_color, 0.03 + t * 0.04)
            self.cv.create_line(0, y, self.width, y, fill=color, width=4,
                                tags=(self.layer, "snow_drift"))

    def _draw_ground(self) -> None:
        """Тонкая кромка снега у самого низа: не перекрывает кнопки."""
        cv = self.cv
        base = self.height - 10
        span = 12
        pts: list[float] = [0, base]
        for i in range(span + 1):
            x = self.width * i / span
            y = base + 4 * math.sin(i * 1.7) + 2 * math.cos(i * 2.9)
            pts.extend((x, y))
        pts.extend((self.width, self.height, 0, self.height))
        cv.create_polygon(pts, fill=self.ground_color, outline="",
                          tags=(self.layer, "snow_ground"))
        edge = pts[: len(pts) - 4]
        cv.create_line(edge, fill=self.edge_color, width=1.5, smooth=True,
                       tags=(self.layer, "snow_edge"))

    def stop(self) -> None:
        self.running = False
        if self.tick_id is not None:
            try:
                self.app.after_cancel(self.tick_id)
            except Exception:
                pass
            self.tick_id = None
        self.cv.delete(self.layer)

    def rebuild(self) -> None:
        was = self.running
        self.stop()
        self._palette()
        if was:
            self.start()

    def _loop(self) -> None:
        if not self.running:
            return
        bottom = self.height - GROUND_H + 2
        for flake in self.flakes:
            flake["y"] += flake["speed"]
            flake["phase"] += 0.035 if flake["big"] else 0.015
            flake["x"] += math.sin(flake["phase"]) * flake["sway"] * 0.9 + flake["drift"] * 0.6
            if flake["y"] > bottom:
                flake["y"] = self.rng.uniform(-30, -8)
                flake["x"] = self.rng.uniform(-10, self.width + 10)
            if flake["x"] < -16:
                flake["x"] = self.width + 14
            elif flake["x"] > self.width + 16:
                flake["x"] = -14
            self._move(flake)
        self._lower_flakes()
        self.tick_id = self.app.after(30, self._loop)

    def _move(self, flake: dict) -> None:
        r = flake["r"]
        x, y = flake["x"], flake["y"]
        try:
            if flake["id"] is not None:
                self.cv.coords(flake["id"], x - r, y - r, x + r, y + r)
            if flake["halo"] is not None:
                rr = r * 2
                self.cv.coords(flake["halo"], x - rr, y - rr, x + rr, y + rr)
        except Exception:
            flake["id"] = None
            flake["halo"] = None

    def _lower_flakes(self) -> None:
        """Хлопья остаются над фоном, но под панелями и текстом, чтобы не мешать читать."""
        try:
            self.cv.tag_raise(self.layer, "bg_glow")
        except Exception:
            pass


def garland(cv, x0: int, x1: int, y: int, sag: float = 12.0, spacing: int = 24,
            colors=BULB_COLORS, wire=None, tags="gar"):
    """Гирлянда по заголовку: провод провисает, лампочки светятся."""
    wire = wire or PALETTE.get(theme.CURRENT, PALETTE["dark"])["wire"]
    mids = 10
    pts: list[float] = []
    span = max(1, x1 - x0)
    for i in range(mids + 1):
        t = i / mids
        pts.extend((x0 + span * t, y + math.sin(math.pi * t) * sag))
    cv.create_line(pts, fill=wire, width=2.0, smooth=True, tags=(tags, "gar_wire"))

    bulbs = []
    count = max(1, int(span // spacing))
    for i in range(count + 1):
        t = i / count
        px = x0 + span * t
        py = y + math.sin(math.pi * t) * sag
        color = colors[i % len(colors)]
        cv.create_line(px, py, px, py + 4, fill=wire, width=1.4, tags=(tags, "gar_sock"))
        cv.create_oval(px - 4, py + 2, px + 4, py + 10, fill="#2A3140", outline="",
                       tags=(tags, "gar_cap"))
        halo = cv.create_oval(px - 11, py + 1, px + 11, py + 23,
                              fill=draw.mix(theme.TITLEBAR, color, 0.24), outline="",
                              tags=(tags, "gar_halo"))
        bulb = cv.create_oval(px - 5, py + 7, px + 5, py + 17, fill=color, outline="",
                              tags=(tags, "gar_bulb"))
        bulbs.append({"halo": halo, "bulb": bulb, "color": color, "phase": i * 0.7})
    return bulbs
