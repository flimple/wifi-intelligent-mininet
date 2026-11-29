"""Path planning (src/top/libs/routes.py). Owner: D2."""
import math
import unittest

from src.top.libs import custom_gui as routes
from src.top.libs.custom_gui import wall_crossed


def wall(x, y, length, thickness=0.2, rotation=0, height=0):
    return {'x': x, 'y': y, 'length': length, 'thickness': thickness,
            'rotation': rotation, 'height': height, 'z': 0}


# a wall across the middle with a 2 m gap at the top
WALLS = [wall(5, 3, 6, rotation=90), wall(5, 9.5, 1, rotation=90)]
BOUNDS = (0, 0, 10, 10)


def crosses(path, walls):
    return any(wall_crossed(w, a, b) for a, b in zip(path, path[1:])
               for w in walls)


class RoutesTests(unittest.TestCase):
    def test_straight_line_when_free(self):
        p = routes.plan_path((1, 1, 0), (3, 1, 0), WALLS, BOUNDS)
        self.assertEqual(p, [(1.0, 1.0, 0.0), (3.0, 1.0, 0.0)])

    def test_goes_around_the_wall(self):
        p = routes.plan_path((2, 2, 0), (8, 2, 0), WALLS, BOUNDS)
        self.assertGreater(len(p), 2)
        self.assertEqual(p[0], (2.0, 2.0, 0.0))
        self.assertEqual(p[-1], (8.0, 2.0, 0.0))
        self.assertFalse(crosses(p, WALLS))
        self.assertGreater(routes.path_length(p), 6)

    def test_no_path_when_closed(self):
        closed = [wall(5, 5, 20, rotation=90)]
        self.assertEqual(
            routes.plan_path((2, 5, 0), (8, 5, 0), closed, BOUNDS), [])

    def test_3d_wall_below_the_station_does_not_block(self):
        low = [wall(5, 5, 20, rotation=90, height=0.5)]
        p = routes.plan_path((2, 5, 1.5), (8, 5, 1.5), low, BOUNDS)
        self.assertEqual(len(p), 2)

    def test_random_routine_is_wall_free_and_seeded(self):
        a = routes.random_routine((2, 2, 0), WALLS, 5, BOUNDS, seed=7)
        b = routes.random_routine((2, 2, 0), WALLS, 5, BOUNDS, seed=7)
        self.assertEqual(a, b)
        self.assertGreater(len(a), 5)
        self.assertFalse(crosses(a, WALLS))
        for x, y, _ in a:
            self.assertTrue(0 <= x <= 10 and 0 <= y <= 10)

    def test_random_routine_visits_targets(self):
        r = routes.random_routine((2, 2, 0), WALLS, 1, BOUNDS, seed=1,
                                  targets=[(8, 2)])
        self.assertIn((8.0, 2.0, 0.0), r)

    def test_sample_spacing(self):
        s = routes.sample([(0, 0, 0), (3, 0, 0), (3, 4, 0)], 1.0, 1.0)
        self.assertEqual(len(s), 8)
        for a, b in zip(s, s[1:]):
            self.assertLessEqual(math.dist(a, b), 1.0 + 1e-9)
        self.assertEqual(s[-1], (3.0, 4.0, 0.0))
        self.assertEqual(routes.path_length([(0, 0, 0), (3, 4, 0)]), 5)


if __name__ == '__main__':
    unittest.main()
