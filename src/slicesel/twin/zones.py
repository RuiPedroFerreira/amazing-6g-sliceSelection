"""Zonas com nome (conjuntos de células) e mapeamento de texto → área.

A grelha de Milan tem 100 × 100 células: id − 1 = linha × 100 + coluna, com a
linha 0 a sul e a coluna 0 a oeste.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

GRID_SIDE = 100


@dataclass(frozen=True)
class Zone:
    name: str
    landmark: str
    center_cell: int
    size: int
    synonyms: tuple[str, ...]
    source: str

    @property
    def cells(self) -> tuple[int, ...]:
        return block(self.center_cell, self.size)


@dataclass(frozen=True)
class ResolvedArea:
    cells: tuple[int, ...]
    zone: str | None
    assumed: bool


def block(center_cell: int, size: int) -> tuple[int, ...]:
    """Bloco size × size de células centrado em center_cell."""
    if size < 1 or size % 2 == 0:
        raise ValueError(f"o lado do bloco tem de ser ímpar: {size}")
    row, col = divmod(center_cell - 1, GRID_SIDE)
    half = size // 2
    if not (half <= row < GRID_SIDE - half and half <= col < GRID_SIDE - half):
        raise ValueError(f"o bloco {size}×{size} em {center_cell} sai da grelha")
    return tuple(
        (r * GRID_SIDE + c) + 1
        for r in range(row - half, row + half + 1)
        for c in range(col - half, col + half + 1)
    )


@cache
def _config() -> dict:
    return json.loads((files(__package__) / "zones.json").read_text(encoding="utf-8"))


@cache
def load_zones() -> tuple[Zone, ...]:
    config = _config()
    return tuple(
        Zone(
            name=z["name"],
            landmark=z["landmark"],
            center_cell=z["center_cell"],
            size=z["size"],
            synonyms=tuple(z["synonyms"]),
            source=config["source"],
        )
        for z in config["zones"]
    )


@cache
def scenario_area() -> tuple[int, ...]:
    """Área do cenário por omissão: união das zonas."""
    return tuple(sorted({c for zone in load_zones() for c in zone.cells}))


def resolve_area(text: str) -> ResolvedArea:
    """Resolve named coverage, giving longer overlapping aliases precedence."""
    lowered = text.lower()
    aliases = {phrase: zone for zone in load_zones() for phrase in zone.synonyms}
    phrases = sorted((*aliases, *_config()["scenario_area_synonyms"]), key=len, reverse=True)
    pattern = r"(?<![\w-])(?:" + "|".join(map(re.escape, phrases)) + r")(?![\w-])"
    zones = {}
    citywide = False
    last_end = 0
    for hit in re.finditer(pattern, lowered):
        context = lowered[last_end:hit.start()]
        if re.search(r"\b(?:not|except|excluding|outside|instead of|or|without)\s+(?:(?:in|at|around|the)\s+)*$", context):
            raise ValueError("Clarify which areas must be included in the service coverage.")
        zone = aliases.get(hit.group())
        if zone is None:
            citywide = True
        else:
            zones[zone.name] = zone
        last_end = hit.end()
    if citywide or not zones:
        return ResolvedArea(scenario_area(), None, not citywide)
    cells = tuple(sorted({c for zone in zones.values() for c in zone.cells}))
    return ResolvedArea(cells, next(iter(zones)) if len(zones) == 1 else None, False)
