"""Wall geometry and wall attenuation, shared by the editor (custom_edit.py),
the viewer (custom_gui.py) and the running simulation.

Pure math except apply_walls() / update_active_wall(), which talk to
Mininet-WiFi. No Tkinter here.
"""
import math


def wall_corners(w):
    """Footprint corners (x, y), counter-clockwise."""
    a = math.radians(float(w['rotation']))
    ca, sa = math.cos(a), math.sin(a)
    L, T = float(w['length']) / 2, float(w['thickness']) / 2
    return [(w['x'] + lx * ca - ly * sa, w['y'] + lx * sa + ly * ca)
            for lx, ly in ((-L, -T), (L, -T), (L, T), (-L, T))]


def wall_db(w):
    """Attenuation of one wall (dB), thickness multiplier included."""
    loss = float(w.get('loss') or 0)
    if w.get('material', 'custom') == 'custom':
        return loss
    k = float(w.get('thick_mult') or 0)
    ref = float(w.get('ref_thickness') or 0)
    if not k or ref <= 0:
        return loss
    return max(0.0, loss * (1 + k * (float(w['thickness']) / ref - 1)))


def wall_crossed(w, a, b):
    """(t0, t1) part of the segment a -> b (x, y, z) inside the wall, or
    None. Height 0 = 2D wall (any height). Pure math, also used at run
    time."""
    ang = math.radians(float(w['rotation']))
    ca, sa = math.cos(ang), math.sin(ang)

    def local(p):
        dx, dy = p[0] - w['x'], p[1] - w['y']
        return dx * ca + dy * sa, -dx * sa + dy * ca
    (ax, ay), (bx, by) = local(a), local(b)
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    L, T = float(w['length']) / 2, float(w['thickness']) / 2
    for p, q in ((-dx, ax + L), (dx, L - ax), (-dy, ay + T), (dy, T - ay)):
        if abs(p) < 1e-12:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
        if t0 > t1:
            return None
    h = float(w.get('height') or 0)
    if h <= 0:
        return (t0, t1)
    za = a[2] + (b[2] - a[2]) * t0
    zb = a[2] + (b[2] - a[2]) * t1
    base = float(w.get('z') or 0)
    if max(za, zb) >= base and min(za, zb) <= base + h:
        return (t0, t1)
    return None


def wall_loss(walls, a, b):
    """(total dB, walls counted) between two points. Walls that overlap
    along the path (same stretch of the path inside both) are counted once,
    with the highest loss, so overlapping walls never double the loss."""
    segs = []
    for w in walls or []:
        iv = wall_crossed(w, a, b)
        if iv:
            segs.append((iv[0], iv[1], wall_db(w), w))
    segs.sort(key=lambda s: s[0])
    total, hit, cur = 0.0, [], None
    for s in segs:
        if cur is not None and s[0] < cur[1] - 1e-6:
            cur[1] = max(cur[1], s[1])
            if s[2] > cur[2]:
                cur[2], cur[3] = s[2], s[3]
            continue
        if cur is not None:
            total += cur[2]
            hit.append(cur[3])
        cur = [s[0], s[1], s[2], s[3]]
    if cur is not None:
        total += cur[2]
        hit.append(cur[3])
    return total, hit


def wall_contains_point(w, p, eps=1e-6):
    """True when point p (x, y, z) is inside the wall's volume
    (flat 2D walls: inside the footprint, any height)."""
    a = math.radians(float(w['rotation']))
    dx, dy = p[0] - w['x'], p[1] - w['y']
    lx = dx * math.cos(a) + dy * math.sin(a)
    ly = -dx * math.sin(a) + dy * math.cos(a)
    if abs(lx) >= float(w['length']) / 2 - eps or \
            abs(ly) >= float(w['thickness']) / 2 - eps:
        return False
    h = float(w.get('height') or 0)
    if h <= 0:
        return True
    z0 = float(w.get('z') or 0)
    return z0 - eps <= p[2] <= z0 + h + eps


def wall_zrange(w):
    h = float(w.get('height') or 0)
    if h <= 0:                                   # flat 2D wall: any height
        return (-1e9, 1e9)
    z = float(w.get('z') or 0)
    return (z, z + h)


def _poly_overlap(A, B, eps=0.005):
    """Convex polygons overlap by more than eps (touching is fine)."""
    for P in (A, B):
        for i in range(len(P)):
            x1, y1 = P[i]
            x2, y2 = P[(i + 1) % len(P)]
            nx, ny = y1 - y2, x2 - x1
            L = math.hypot(nx, ny)
            if L < 1e-12:
                continue
            nx, ny = nx / L, ny / L
            pa = [x * nx + y * ny for x, y in A]
            pb = [x * nx + y * ny for x, y in B]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= eps:
                return False
    return True


def walls_overlap(w1, w2, eps=0.005):
    za, zb = wall_zrange(w1), wall_zrange(w2)
    if min(za[1], zb[1]) - max(za[0], zb[0]) <= eps:
        return False
    return _poly_overlap(wall_corners(w1), wall_corners(w2), eps)


def apply_walls(walls):
    """Make Mininet-WiFi subtract wall losses from its RSSI.

    Mininet-WiFi computes RSSI in PropagationModel.__init__; this wraps it
    once. The walls in effect live in PropagationModel.project_walls, so
    calling again (also with an empty list) replaces them, and
    update_active_wall() can move one while the network runs.
    Effective without wmediumd (tc mode) and with wmediumd in its default
    SNR mode. In interference mode wmediumd computes signals itself (C
    code), so walls cannot be applied there."""
    from mn_wifi.propagationModels import PropagationModel as PM
    if getattr(PM, 'project_walls', None) is None:
        PM.project_walls = []
    PM.project_walls[:] = [dict(w) for w in walls or []]
    if getattr(PM.__init__, 'project_walls_hook', False):
        return
    orig = getattr(PM.__init__, '_orig', PM.__init__)

    def pos(node):
        try:
            return [float(v) for v in node.getxyz()]
        except Exception:
            return [float(v) for v in node.position]

    def __init__(self, intf, apintf, dist=0):
        orig(self, intf, apintf, dist)
        if not PM.project_walls:
            return
        try:
            loss = wall_loss(PM.project_walls, pos(intf.node),
                             pos(apintf.node))[0]
            if loss:
                self.rssi = self.rssi - loss
        except Exception:
            pass
    __init__._orig = orig
    __init__.project_walls_hook = True
    PM.__init__ = __init__


def active_walls():
    """The walls Mininet-WiFi currently applies ([] when none / no
    Mininet-WiFi)."""
    try:
        from mn_wifi.propagationModels import PropagationModel as PM
    except ImportError:
        return []
    return getattr(PM, 'project_walls', None) or []


def update_active_wall(name, **changes):
    """Change one applied wall (e.g. x / y after a drag in the viewer).
    True when a wall with that name is applied."""
    for w in active_walls():
        if w.get('name') == name:
            w.update(changes)
            return True
    return False
