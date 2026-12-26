"""Semantic adjacency-list + spatial cluster parser for tldraw board shapes."""

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CanvasShape:
    """Normalized representation of a tldraw shape or arrow binding."""

    id: str
    kind: str
    label: str
    x: float
    y: float
    w: float = 0.0
    h: float = 0.0
    from_id: str | None = None
    to_id: str | None = None


@dataclass(frozen=True, slots=True)
class CanvasSummary:
    """Compact semantic graph extracted from raw whiteboard geometry."""

    nodes: tuple[str, ...]
    edges: tuple[tuple[str, str, str], ...]
    clusters: tuple[tuple[str, ...], ...]

    def to_prompt_summary(self) -> str:
        """Render a concise token-efficient board description for LLM context."""
        parts: list[str] = []
        if self.nodes:
            parts.append("Nodes: " + ", ".join(self.nodes))
        if self.edges:
            edge_strs = [f"[{s}] --({lbl or 'links'})--> [{d}]" for s, lbl, d in self.edges]
            parts.append("Edges: " + "; ".join(edge_strs))
        if self.clusters:
            cluster_strs = [
                "{" + ", ".join(group) + "}" for group in self.clusters if len(group) > 1
            ]
            if cluster_strs:
                parts.append("Spatial Groups: " + " | ".join(cluster_strs))
        return "\n".join(parts) if parts else "(Blank canvas)"


class _DisjointSet:
    def __init__(self, items: Sequence[str]) -> None:
        self.parent = {item: item for item in items}

    def find(self, x: str) -> str:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _center(shape: CanvasShape) -> tuple[float, float]:
    return (shape.x + shape.w / 2.0, shape.y + shape.h / 2.0)


def extract_canvas_graph(
    shapes: Sequence[CanvasShape],
    cluster_distance: float = 240.0,
) -> CanvasSummary:
    """Convert raw shapes and arrows into nodes, directed edges, and spatial clusters."""
    node_shapes = [s for s in shapes if s.kind != "arrow"]
    arrow_shapes = [s for s in shapes if s.kind == "arrow"]

    label_by_id: dict[str, str] = {}
    ordered_nodes: list[str] = []
    for shape in node_shapes:
        label = shape.label.strip() or f"{shape.kind}:{shape.id[:6]}"
        label_by_id[shape.id] = label
        ordered_nodes.append(label)

    edges: list[tuple[str, str, str]] = []
    for arrow in arrow_shapes:
        if arrow.from_id in label_by_id and arrow.to_id in label_by_id:
            edges.append(
                (label_by_id[arrow.from_id], arrow.label.strip(), label_by_id[arrow.to_id])
            )

    if not node_shapes:
        return CanvasSummary(nodes=(), edges=tuple(edges), clusters=())

    cell_size = max(1.0, cluster_distance)
    grid: dict[tuple[int, int], list[CanvasShape]] = defaultdict(list)
    dsu = _DisjointSet([s.id for s in node_shapes])

    for shape in node_shapes:
        cx, cy = _center(shape)
        cell = (math.floor(cx / cell_size), math.floor(cy / cell_size))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for neighbor in grid.get((cell[0] + dx, cell[1] + dy), ()):
                    nx, ny = _center(neighbor)
                    if math.hypot(cx - nx, cy - ny) <= cluster_distance:
                        dsu.union(shape.id, neighbor.id)
        grid[cell].append(shape)

    grouped: dict[str, list[str]] = defaultdict(list)
    for shape in node_shapes:
        grouped[dsu.find(shape.id)].append(label_by_id[shape.id])

    clusters = tuple(tuple(group) for group in grouped.values())
    return CanvasSummary(
        nodes=tuple(ordered_nodes),
        edges=tuple(edges),
        clusters=clusters,
    )
