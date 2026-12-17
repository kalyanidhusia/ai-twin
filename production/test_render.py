"""CPU-only unit tests. No identity assets, network, or GPU."""
import unittest
from render import plan, LIMIT, OVERLAP


class Timeline(unittest.TestCase):
    def test_short_and_exact(self):
        for n in (1, 50, 300, 750):
            self.assertEqual(len(plan(n)), 1)

    def test_boundaries_and_coverage(self):
        for total in range(1, 8000):
            clips = plan(total)
            self.assertEqual(clips[0]["start"], 0)
            self.assertEqual(clips[-1]["end"], total)
            self.assertTrue(all(c["frames"] <= LIMIT for c in clips))
            for a, b in zip(clips, clips[1:]):
                self.assertEqual(a["end"]-b["start"], OVERLAP)
                self.assertEqual(a["start"]+a["trim_out"], b["start"]+b["trim_in"])
            self.assertEqual(sum(c["trim_out"]-c["trim_in"] for c in clips), total)

    def test_four_thirty_second_clips(self):
        clips = plan(114*25)
        self.assertEqual(len(clips), 4)
        self.assertTrue(all(c["frames"] == 750 for c in clips))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            plan(0)


if __name__ == "__main__":
    unittest.main()
