"""Heatmaps of the simulator API (D1 task 8): heatmap_load / enable / list /
clear. A heatmap is a static viewer layer (schema.Heatmap); hidden ones are
not drawn at all. Data comes as a dict, a JSON string, CSV text
(x,y[,z],value[,radius] with a header) or a path to a .json / .csv file.
"""
import csv
import io
import json
import os
import threading

try:
    from ..simapi.errors import ApiError
except ImportError:                     # libs/ on sys.path
    from simapi.errors import ApiError

COLORMAPS = ('rdylgn', 'viridis', 'heat')
E_PARAMS = -32602


def _bad(msg):
    return ApiError(E_PARAMS, 'heatmap: %s' % msg)


def _points_from_csv(text):
    rows = list(csv.reader(io.StringIO(text.strip())))
    if not rows:
        raise _bad('empty CSV')
    head = [h.strip().lower() for h in rows[0]]
    if 'x' not in head or 'y' not in head or 'value' not in head:
        raise _bad('CSV header needs x, y and value (got %s)' % ','.join(head))
    out = []
    for r in rows[1:]:
        if not r or not ''.join(r).strip():
            continue
        d = dict(zip(head, r))
        try:
            p = {'x': float(d['x']), 'y': float(d['y']),
                 'z': float(d.get('z') or 0), 'value': float(d['value'])}
            if d.get('radius'):
                p['radius'] = float(d['radius'])
        except ValueError:
            raise _bad('not a number in row %s' % ','.join(r))
        out.append(p)
    return {'points': out}


def parse_heatmap(data, fmt='json', name=None):
    """-> a clean schema.Heatmap dict (vmin / vmax filled in)."""
    if isinstance(data, str) and data.strip() and not data.lstrip().startswith(
            ('{', 'x', 'X')) and os.path.isfile(data):
        path = data
        with open(path) as fh:
            data = fh.read()
        fmt = 'csv' if path.lower().endswith('.csv') else 'json'
        name = name or os.path.splitext(os.path.basename(path))[0]
    if isinstance(data, str):
        if fmt == 'csv':
            data = _points_from_csv(data)
        else:
            try:
                data = json.loads(data)
            except ValueError as e:
                raise _bad('invalid JSON: %s' % e)
    if not isinstance(data, dict):
        raise _bad('expected an object with "points"')
    pts = []
    for i, p in enumerate(data.get('points') or []):
        try:
            q = {'x': float(p['x']), 'y': float(p['y']),
                 'z': float(p.get('z') or 0), 'value': float(p['value']),
                 'radius': float(p.get('radius') or 3.0)}
        except (KeyError, TypeError, ValueError):
            raise _bad('point %d needs numeric x, y and value' % i)
        pts.append(q)
    if not pts:
        raise _bad('no points')
    vals = [p['value'] for p in pts]
    h = {'name': str(name or data.get('name') or 'heatmap'),
         'metric': str(data.get('metric') or 'value'),
         'vmin': float(data['vmin']) if data.get('vmin') is not None
         else min(vals),
         'vmax': float(data['vmax']) if data.get('vmax') is not None
         else max(vals),
         'colormap': data.get('colormap') if data.get('colormap') in COLORMAPS
         else 'rdylgn',
         'mode': '3d' if data.get('mode') == '3d' else '2d',
         'points': pts}
    if h['vmax'] <= h['vmin']:
        h['vmax'] = h['vmin'] + 1.0
    return h


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


_STOPS = {'rdylgn': ((215, 48, 39), (254, 224, 139), (26, 152, 80)),
          'viridis': ((68, 1, 84), (33, 145, 140), (253, 231, 37)),
          'heat': ((255, 255, 178), (253, 141, 60), (189, 0, 38))}


def color(h, value):
    """'#rrggbb' of a value through the heatmap's colormap."""
    t = (value - h['vmin']) / (h['vmax'] - h['vmin'])
    t = min(1.0, max(0.0, t))
    s = _STOPS.get(h.get('colormap'), _STOPS['rdylgn'])
    c = _lerp(s[0], s[1], t * 2) if t < 0.5 else _lerp(s[1], s[2], t * 2 - 1)
    return '#%02x%02x%02x' % c


class Heatmaps(object):
    HEATMAP_API = ('heatmap_load', 'heatmap_enable', 'heatmap_list',
                   'heatmap_clear')
    HEATMAP_DIRECT = HEATMAP_API          # Python state only, no shell

    def _init_heatmaps(self):
        self._hlock = threading.Lock()
        self.heatmaps = {}                # name -> heatmap (+ 'enabled')
        for h in self.data.get('heatmaps') or []:
            try:
                self.heatmap_load(h)
            except ApiError as e:
                print('*** simapi: topology heatmap skipped: %s' % e)

    def heatmap_load(self, data, fmt='json', name=None):
        """data: a schema.Heatmap dict, a JSON string, CSV text, or a path
        to a .json / .csv file. Shown at once; returns the heatmap name."""
        h = parse_heatmap(data, fmt, name)
        with self._hlock:
            h['enabled'] = True
            self.heatmaps[h['name']] = h
        return h['name']

    def heatmap_enable(self, enabled=True, name=None):
        """Show or hide one heatmap (name) or all of them (no name)."""
        with self._hlock:
            if name is not None and name not in self.heatmaps:
                raise _bad('no heatmap named %r' % name)
            for n, h in self.heatmaps.items():
                if name is None or n == name:
                    h['enabled'] = bool(enabled)
        return bool(enabled)

    def heatmap_list(self):
        with self._hlock:
            return sorted(self.heatmaps)

    def heatmap_clear(self, name=None):
        with self._hlock:
            if name is None:
                self.heatmaps.clear()
            else:
                self.heatmaps.pop(name, None)

    def viewer_state(self):
        state = super(Heatmaps, self).viewer_state()
        with self._hlock:
            state['heatmaps'] = [dict(h, points=[dict(p, color=color(h, p[
                'value'])) for p in h['points']])
                for h in self.heatmaps.values() if h['enabled']]
        return state
