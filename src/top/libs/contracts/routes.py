"""Contract: walls-aware path planning (routine generator).

Implemented by D2 in src/top/libs/routes.py. Used by the editor's routine
generator (D2) and by the simulator's simapi.create_routine(plan=True) (D1).
Pure Python, no Tk, no Mininet: importable everywhere, including compiled.

Walls are the dicts of the topology "walls" section (walls.py geometry).
A path never crosses a wall footprint that blocks the station's height
(walls.wall_crossed) and keeps `clearance` metres from wall corners.
"""
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Point = Tuple[float, float, float]


def plan_path(start: Point, goal: Point, walls: Sequence[Dict],
              bounds: Optional[Tuple[float, float, float, float]] = None,
              clearance: float = 0.5, step: float = 0.5) -> List[Point]:
    """Waypoints from start to goal (both included) that avoid walls.
    bounds: (xmin, ymin, xmax, ymax), default the walls' box plus a margin.
    Returns [start, goal] when the straight line is free; [] if no path."""
    raise NotImplementedError


def random_routine(start: Point, walls: Sequence[Dict], legs: int,
                   bounds: Tuple[float, float, float, float],
                   seed: Optional[int] = None,
                   targets: Iterable[Point] = ()) -> List[Point]:
    """A random wall-free walk of `legs` legs (each planned with plan_path),
    optionally visiting `targets` (e.g. AP coverage areas, for roaming)."""
    raise NotImplementedError


def path_length(points: Sequence[Point]) -> float:
    raise NotImplementedError


def sample(points: Sequence[Point], speed_mps: float,
           dt: float) -> List[Point]:
    """Positions every dt seconds along the path at speed_mps (for playback
    and for drawing the path a station will take)."""
    raise NotImplementedError
