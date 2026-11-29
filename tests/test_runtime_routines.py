"""Routines and the day/night clock (D1 task 5), with a fake clock: the
engine is driven by tick(now) so every step is exact."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.top.libs.contracts import simapi as contract
from src.top.libs.runtime import NODE_LOCK, Runtime
from src.top.libs.runtime import routines as R
from src.top.libs.simapi.errors import ApiError
from tests.test_runtime_netops import build


class Clock(object):
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(data=None):
    rt, net = build(data)
    clock = Clock()
    rt._now = clock
    rt.clock['t0'] = clock.t
    return rt, net, clock


def step(rt, clock, seconds, dt=0.5):
    """Advance the fake time in engine ticks."""
    n = int(round(seconds / dt))
    for _ in range(n):
        clock.t += dt
        rt.tick()


class Basics(unittest.TestCase):
    def setUp(self):
        self.p = patch.object(R, '_planner', lambda: None)
        self.p.start()
        self.addCleanup(self.p.stop)
        self.rt, self.net, self.clock = make()
        self.sta2 = self.net.stations[1]            # at (40, 60, 0)
        self.rt.start()
        self.rt.stop()                               # engine thread off

    def test_create_and_view(self):
        name = self.rt.create_routine(station='sta2', play='manual',
                                      waypoints=[{'x': 50, 'y': 60},
                                                 [50, 70, 0]])
        self.assertEqual(name, 'sta2-routine')
        r = self.rt.get_routine(station='sta2')
        self.assertEqual(r['state'], 'waiting')
        self.assertEqual(r['path'], [[40.0, 60.0, 0.0], [50.0, 60.0, 0.0],
                                     [50.0, 70.0, 0.0]])  # approach included
        self.assertEqual(r['length_m'], 20.0)
        self.assertEqual(r['planner'], 'straight')
        self.assertIsNone(self.rt.get_routine(station='sta1'))
        self.assertEqual(self.rt.get_stats(device='sta2')['routine']['state'],
                         'waiting')

    def test_walks_at_its_speed(self):
        self.rt.create_routine(station='sta2', waypoints=[[50, 60]],
                               speed_mps=2.0)        # play start: now
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'running')
        step(self.rt, self.clock, 2.0)
        self.assertEqual(self.sta2.position, [44.0, 60.0, 0.0])
        self.assertAlmostEqual(self.rt.get_routine(station='sta2')['progress'],
                               0.4)
        step(self.rt, self.clock, 4.0)
        self.assertEqual(self.sta2.position, [50.0, 60.0, 0.0])
        r = self.rt.get_routine(station='sta2')
        self.assertEqual((r['state'], r['laps'], r['progress']),
                         ('done', 1, 1.0))

    def test_pause_at_a_waypoint(self):
        self.rt.create_routine(station='sta2', speed_mps=1.0,
                               waypoints=[{'x': 40, 'y': 60, 'pause_s': 3},
                                          {'x': 42, 'y': 60}])
        step(self.rt, self.clock, 2.0)
        self.assertEqual(self.sta2.position[0], 40.0)      # still waiting
        step(self.rt, self.clock, 2.0)
        self.assertEqual(self.sta2.position[0], 41.0)

    def test_loop_goes_round(self):
        self.rt.create_routine(station='sta2', play='loop', speed_mps=1.0,
                               waypoints=[[40, 60], [42, 60]])
        r = self.rt.get_routine(station='sta2')
        self.assertEqual(r['path'][-1], [40.0, 60.0, 0.0])   # closing leg
        step(self.rt, self.clock, 5.0)                       # 4 m lap + 1 m
        r = self.rt.get_routine(station='sta2')
        self.assertEqual((r['state'], r['laps']), ('running', 1))
        self.assertEqual(self.sta2.position, [41.0, 60.0, 0.0])

    def test_after(self):
        self.rt.create_routine(station='sta2', play='after', after_s=3,
                               waypoints=[[45, 60]])
        r = self.rt.get_routine(station='sta2')
        self.assertEqual((r['state'], r['next_start']),
                         ('scheduled', {'in_s': 3.0}))
        step(self.rt, self.clock, 2.5)
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'scheduled')
        step(self.rt, self.clock, 1.0)
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'running')

    def test_stop_and_start(self):
        for s in ('sta1', 'sta2', 'sta3'):
            self.rt.create_routine(station=s, play='loop',
                                   waypoints=[[0, 0], [1, 1]])
        self.assertEqual(self.rt.stop_routine(station='sta2'), ['sta2'])
        self.assertEqual(self.rt.stop_routine(), ['sta1', 'sta3'])
        self.assertEqual(self.rt.stop_routine(), [])
        before = self.sta2.position
        step(self.rt, self.clock, 2)
        self.assertEqual(self.sta2.position, before)        # not moving
        self.assertEqual(self.rt.start_routine(), ['sta1', 'sta2', 'sta3'])
        with self.assertRaises(ApiError):
            self.rt.start_routine(station='h1')

    def test_take_control(self):
        self.rt.create_routine(station='sta2', play='loop',
                               waypoints=[[0, 0], [1, 1]])
        self.assertTrue(self.rt.take_control(station='sta2'))
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'stopped')
        self.assertTrue(self.rt.get_stats(device='sta2')['controlled'])
        self.assertEqual(self.rt.start_routine(), [])        # skipped
        self.assertEqual(self.rt.start_routine(station='sta2'), ['sta2'])
        self.assertTrue(self.rt.release_control(station='sta2'))
        self.assertFalse(self.rt.release_control(station='sta2'))

    def test_bad_input(self):
        for kw in ({'waypoints': []}, {'waypoints': [{'y': 1}]},
                   {'waypoints': [[1, 1]], 'play': 'sometimes'},
                   {'waypoints': [[1, 1]], 'speed_mps': 0},
                   {'waypoints': [[1, 1]], 'play': 'clock'},
                   {'waypoints': [[1, 1]], 'play': 'clock',
                    'start_at': '25:00'}):
            with self.assertRaises(ApiError, msg=kw) as cm:
                self.rt.create_routine(station='sta2', **kw)
            self.assertEqual(cm.exception.code, -32602, kw)
        with self.assertRaises(ApiError) as cm:
            self.rt.create_routine(station='ap1', waypoints=[[1, 1]])
        self.assertEqual(cm.exception.code, contract.E_NO_DEVICE)

    def test_busy_station_or_lock_skips_the_move_but_keeps_time(self):
        self.rt.create_routine(station='sta2', waypoints=[[50, 60]],
                               speed_mps=1.0)
        self.sta2.waiting = True
        step(self.rt, self.clock, 2)
        self.assertEqual(self.sta2.position, [40.0, 60.0, 0.0])
        self.sta2.waiting = False
        step(self.rt, self.clock, 0.5)
        self.assertEqual(self.sta2.position, [42.5, 60.0, 0.0])  # caught up
        import threading
        held, release = threading.Event(), threading.Event()

        def hold():
            with NODE_LOCK:
                held.set()
                release.wait(5)
        t = threading.Thread(target=hold)
        t.start()
        held.wait(5)
        step(self.rt, self.clock, 1)
        self.assertEqual(self.sta2.position, [42.5, 60.0, 0.0])
        release.set()
        t.join(5)
        step(self.rt, self.clock, 0.5)
        self.assertEqual(self.sta2.position, [44.0, 60.0, 0.0])

    def test_refresh_pauses_routines(self):
        self.rt.create_routine(station='sta2', waypoints=[[50, 60]],
                               speed_mps=1.0)
        step(self.rt, self.clock, 1)
        orig = self.rt._check_ips

        def slow(*a):                    # time passes during the refresh
            self.clock.t += 10
            self.assertEqual(self.rt.tick(), [])          # paused
            return orig(*a)
        self.rt._check_ips = slow
        out = self.rt.refresh_network()
        self.assertIn('routine:sta2 (paused)', out['stopped'])
        step(self.rt, self.clock, 0.5)
        self.assertEqual(self.sta2.position, [41.5, 60.0, 0.0])  # no jump
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'running')


class Planning(unittest.TestCase):
    def test_legs_go_through_the_planner(self):
        calls = []

        def plan(a, b, walls):
            calls.append((a, b))
            mid = ((a[0] + b[0]) / 2, a[1] + 5, 0.0)
            return [a, mid, b]
        with patch.object(R, '_planner', lambda: plan):
            rt, net, clock = make()
            rt.create_routine(station='sta2', play='manual',
                              waypoints=[[50, 60], [60, 60]])
            r = rt.get_routine(station='sta2')
            self.assertEqual(r['planner'], 'routes.plan_path')
            self.assertEqual(len(r['path']), 5)
            self.assertEqual(len(calls), 2)
            rt.create_routine(station='sta2', play='manual', plan=False,
                              waypoints=[[50, 60], [60, 60]])
            self.assertEqual(len(rt.get_routine(station='sta2')['path']), 3)

    def test_no_path(self):
        with patch.object(R, '_planner', lambda: (lambda a, b, w: [])):
            rt, net, clock = make()
            with self.assertRaises(ApiError) as cm:
                rt.create_routine(station='sta2', waypoints=[[90, 90]])
            self.assertIn('no wall-free path', cm.exception.message)

    def test_routines_of_the_topology(self):
        data = {'routines': [
            {'name': 'walk', 'station': 'sta3', 'play': 'start',
             'waypoints': [{'x': 95, 'y': 55}, {'x': 95, 'y': 65}],
             'speed_mps': 2},
            {'station': 'nobody', 'waypoints': [{'x': 0, 'y': 0}]}]}
        with patch.object(R, '_planner', lambda: None):
            rt, net, clock = make(data)
        self.assertEqual(rt.get_routine(station='sta3')['state'], 'waiting')
        rt.start()
        rt.stop()
        r = rt.get_routine(station='sta3')
        self.assertEqual((r['name'], r['state'], r['planner']),
                         ('walk', 'running', 'given'))


class DayNight(unittest.TestCase):
    def setUp(self):
        self.p = patch.object(R, '_planner', lambda: None)
        self.p.start()
        self.addCleanup(self.p.stop)
        self.rt, self.net, self.clock = make(
            {'daynight': {'enabled': True, 'start': '19:59', 'speed': 60,
                          'day_from': '07:00', 'night_from': '20:00'}})
        self.rt.start()
        self.rt.stop()

    def test_clock_runs_and_turns_night(self):
        self.assertEqual(self.rt.get_clock(), {
            'enabled': True, 'time': '19:59:00', 'day': 1, 'phase': 'day',
            'speed': 60.0})
        self.clock.t += 2                                  # 2 min simulated
        c = self.rt.get_clock()
        self.assertEqual((c['time'], c['phase']), ('20:01:00', 'night'))
        self.clock.t += 4 * 3600 / 60                      # +4 h
        self.assertEqual(self.rt.get_clock()['day'], 2)
        self.assertEqual(self.rt.get_measures(device='sta1',
                                              kinds=['position'])[0]['time'],
                         '00:01:00')

    def test_disabled_clock(self):
        rt, net, clock = make()
        self.assertEqual(rt.get_clock(), {'enabled': False, 'time': None,
                                          'day': None, 'phase': None,
                                          'speed': 60.0})
        c = rt.set_clock(time='06:30', speed=120)          # turns it on
        self.assertEqual((c['enabled'], c['time'], c['speed'], c['phase']),
                         (True, '06:30:00', 120.0, 'night'))

    def test_set_clock_stops_traffic_and_routines_then_schedules(self):
        self.rt.create_routine(station='sta1', play='loop',
                               waypoints=[[0, 0], [1, 1]])
        self.rt.create_routine(station='sta2', play='clock', start_at='08:00',
                               repeat_days=True, waypoints=[[41, 60]],
                               speed_mps=1.0)
        self.assertEqual(self.rt.get_routine(station='sta2')['next_start'],
                         {'clock': '08:00:00', 'day': 2})
        self.rt.procs = {500: (100, ['ping', 'h1'])}
        c = self.rt.set_clock(time='07:59')
        self.assertEqual(c['stopped_traffic'], ['sta1:ping(500)'])
        self.assertEqual(self.rt.get_routine(station='sta1')['state'],
                         'stopped')
        r = self.rt.get_routine(station='sta2')
        self.assertEqual((r['state'], r['next_start']),
                         ('scheduled', {'clock': '08:00:00', 'day': 1}))
        step(self.rt, self.clock, 0.5)                     # 07:59:30
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'scheduled')
        step(self.rt, self.clock, 1.0)                     # 08:00:30
        self.assertEqual(self.rt.get_routine(station='sta2')['state'],
                         'running')
        step(self.rt, self.clock, 1.5)                     # walked 1 m: done
        r = self.rt.get_routine(station='sta2')
        self.assertEqual((r['state'], r['next_start'], r['laps']),
                         ('scheduled', {'clock': '08:00:00', 'day': 2}, 1))

    def test_waypoint_at_waits_for_the_clock(self):
        self.rt.set_clock(time='10:00')
        self.rt.create_routine(station='sta2', speed_mps=1.0, waypoints=[
            {'x': 40, 'y': 60, 'at': '10:05'}, {'x': 42, 'y': 60}])
        step(self.rt, self.clock, 4.0)                     # 10:04
        self.assertEqual(self.sta2().position[0], 40.0)
        step(self.rt, self.clock, 2.0)                     # 10:06
        self.assertGreater(self.sta2().position[0], 40.0)

    def sta2(self):
        return self.net.stations[1]

    def test_bad_times(self):
        for t in ('8', '24:00', 'noon', '12:60'):
            with self.assertRaises(ApiError):
                self.rt.set_clock(time=t)
        with self.assertRaises(ApiError):
            self.rt.set_clock(time='08:00', speed=0)


class Viewer(unittest.TestCase):
    def test_viewer_gets_clock_and_paths(self):
        from tests.helpers import gui
        with patch.object(R, '_planner', lambda: None):
            rt, net, clock = make({'daynight': {'enabled': True}})
            rt.create_routine(station='sta2', play='manual',
                              waypoints=[[50, 60]])
        w = gui.WifiGUI(SimpleNamespace(aps=[], stations=[], cars=[],
                                        switches=[], hosts=[],
                                        controllers=[], links=[]))
        w.runtime = rt
        data = w._data()
        self.assertEqual(data['clock']['time'], '08:00:00')
        self.assertEqual(data['routes']['sta2']['path'][-1],
                         [50.0, 60.0, 0.0])


class ContractNames(unittest.TestCase):
    def test_methods(self):
        for name in R.Routines.ROUTINES_API:
            self.assertTrue(hasattr(contract.Simulation, name), name)
            self.assertIn(name, Runtime.API)


if __name__ == '__main__':
    unittest.main()
