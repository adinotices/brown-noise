"""Tests for Brown Noise. All of them are silent."""
import array
import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import brown_noise as b

HERE = os.path.dirname(os.path.abspath(__file__))


def power(samples, hz):
    """Average strength around one frequency (Goertzel over short blocks)."""
    n, total, blocks = 960, 0.0, 0
    k = 2 * math.cos(2 * math.pi * hz / b.RATE)
    for at in range(0, len(samples) - n, n):
        s1 = s2 = 0.0
        for i in range(n):
            window = 0.5 - 0.5 * math.cos(2 * math.pi * i / n)
            s1, s2 = samples[at + i] * window + k * s1 - s2, s1
        total += s1 * s1 + s2 * s2 - k * s1 * s2
        blocks += 1
    return 10 * math.log10(total / blocks)


class Sound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = b.loop(4, 1, random.Random(1))
        cls.both = array.array("h", cls.data)
        cls.left = cls.both[0::2]

    def test_length_and_no_clipping(self):
        self.assertEqual(len(self.data), 4 * b.RATE * 4)
        self.assertLess(b.peak(self.data), 32767)

    def test_colour(self):
        p = {hz: power(self.left, hz) for hz in (300, 1200, 4000, 8000)}
        # Brown noise falls 6 dB per octave; above 2000 Hz the filter takes 12 more.
        self.assertAlmostEqual(p[300] - p[1200], 12, delta=2.5)
        self.assertAlmostEqual(p[4000] - p[8000], 18, delta=3)

    def test_loop_with_a_high_peak_is_made_again(self):
        loud, fine = (array.array("h", [v, 5]).tobytes() for v in (16500, -16383))
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, XDG_CACHE_HOME=d), \
                mock.patch.object(b, "loop", side_effect=[loud, loud, fine]):
            b.make_loop()
            with open(b.loop_file(), "rb") as f:
                self.assertEqual(f.read(), fine)

    def test_no_seam(self):
        steps = [abs(self.left[i + 1] - self.left[i]) for i in range(len(self.left) - 1)]
        self.assertLessEqual(abs(self.left[0] - self.left[-1]), max(steps))

    def test_sides_differ(self):
        self.assertNotEqual(self.left, self.both[1::2])


class Volume(unittest.TestCase):
    def test_gain(self):
        self.assertAlmostEqual(b.gain(0) * b.HEADROOM, 1)
        self.assertAlmostEqual(b.gain(-20) * b.HEADROOM, 0.1)

    def test_remembered(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, XDG_CONFIG_HOME=d):
            self.assertEqual(b.load_volume(), b.USUAL)
            b.save_volume(-31)
            self.assertEqual(b.load_volume(), -31)
            for bad in ("", "loud", "40", "-99"):
                with open(b.settings_file(), "w") as f:
                    f.write(bad)
                self.assertEqual(b.load_volume(), b.USUAL)


@unittest.skipUnless(os.environ.get("WAYLAND_DISPLAY"), "needs a desktop")
class Window(unittest.TestCase):
    def test_play_change_and_stop(self):
        p = subprocess.run([sys.executable, os.path.join(HERE, "tools", "preview.py"), "test"],
                           capture_output=True, text=True, timeout=50)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("all good", p.stdout)


if __name__ == "__main__":
    unittest.main()
