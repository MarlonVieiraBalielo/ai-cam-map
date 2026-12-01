"""Geometria das zonas. Coordenadas normalizadas preservam o mapa quando a resolução muda."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

Point = tuple[float, float]


@dataclass
class Table:

    id: str
    name: str
    polygon: list[Point] = field(default_factory=list)
    # Número da mesa no cardápio (integração); None = o número do nome.
    mesa: Optional[int] = None

    @property
    def label(self) -> str:
        """Rótulo curto para desenhar no vídeo: 'Mesa 2' -> 'T02'."""
        m = re.search(r"(\d+)", self.name)
        if m:
            return f"T{int(m.group(1)):02d}"
        return self.name[:4].upper()

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "name": self.name,
            "polygon": [[round(x, 5), round(y, 5)] for x, y in self.polygon],
        }
        if self.mesa is not None:
            d["mesa"] = self.mesa
        return d


def point_in_polygon(point: Point, polygon: Sequence[Point]) -> bool:
    """Teste de ponto-em-polígono por ray casting (pontos na borda contam como dentro)."""
    if len(polygon) < 3:
        return False
    x, y = point
    n = len(polygon)

    # Borda: ponto sobre algum segmento conta como dentro.
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
        if abs(cross) < 1e-12 and min(x1, x2) - 1e-12 <= x <= max(x1, x2) + 1e-12 \
                and min(y1, y2) - 1e-12 <= y <= max(y1, y2) + 1e-12:
            return True

    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > y) != (yj > y):
            x_cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_cross:
                inside = not inside
        j = i
    return inside


def foot_point(box: Sequence[float]) -> Point:
    """Centro da base da caixa (x1, y1, x2, y2)."""
    x1, _y1, x2, y2 = box
    return ((x1 + x2) / 2.0, y2)


def centroid(polygon: Iterable[Point]) -> Point:
    pts = list(polygon)
    if not pts:
        return (0.0, 0.0)
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def slugify(name: str, existing: Iterable[str] = ()) -> str:
    """Gera um id único e simples a partir do nome ('Mesa 1' -> 'mesa-1')."""
    # Tira acentos antes ("Balcão" -> "balcao"), senão viram hífen.
    sem_acento = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-") or "mesa"
    taken = set(existing)
    candidate, i = base, 2
    while candidate in taken:
        candidate = f"{base}-{i}"
        i += 1
    return candidate
