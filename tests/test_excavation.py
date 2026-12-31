"""Exercise excavation without sending desktop input or using game tickets."""

import unittest

import numpy as np

from event_script.外傳悲嘆挖掘 import (
    CLAIM, DIGITS, NEXT, OK, YES, Detector, Excavation, View, load, read_count,
)


def counter(number, color=(255, 255, 255)):
    strip = np.full((9, 63, 3), 43, np.uint8)
    text = str(number)
    x = (63 - (7 * len(text) - 2)) // 2
    for digit in text:
        strip[:, x:x+5][DIGITS[int(digit)]] = color
        x += 7
    return strip


class DetectorTests(unittest.TestCase):
    def test_continue_after_ten_tickets_become_nine(self):
        # In the live screenshot the single ticket digit is one pixel left,
        # and the disabled reward button is one pixel lower than in the MP4.
        panel = np.zeros((650, 800, 3), np.uint8)
        panel[21:67, 287:515] = load("title")
        panel[93:115, 543:649] = load("tickets")
        panel[202:211, 130:193] = counter(8)
        panel[230:633, 41:486] = (144, 182, 204)
        panel[230:284, 41:165] = 0
        detector = Detector()
        for dx, dy in [(-1, 0), (0, 1), (-1, 1)]:
            with self.subTest(dx=dx, dy=dy):
                frame = panel.copy()
                frame[101:110, 691+dx:754+dx] = counter(9)
                frame[584+dy:626+dy, 595:715] = load("claimed")
                found = detector.detect(frame)
                self.assertEqual(found, ((0, 0), View(9, 8, "board", False, (199, 257))))
                flow = Excavation()
                flow.step(View(10, 9, "board", cell=(135, 257)))
                self.assertEqual(flow.step(View(10, 9, "spend")), YES)
                self.assertEqual(flow.step(View(9, 8, "result")), OK)
                self.assertEqual(flow.step(found[1]).point, (199, 257))

    def test_counters(self):
        for n in [*range(100), 100, 123, 9999]:
            with self.subTest(n=n):
                self.assertEqual(read_count(counter(n)), n)
        for n in range(4):
            self.assertEqual(read_count(counter(n, (0, 0, 255))), n)
        self.assertIsNone(read_count(np.full((9, 63, 3), 43, np.uint8)))
        self.assertIsNone(read_count(np.full((9, 63, 3), 255, np.uint8)))

    def test_partly_used_board_at_an_offset(self):
        frame = np.zeros((800, 1200, 3), np.uint8)
        panel = frame[90:740, 103:903]
        panel[21:67, 287:515] = load("title")
        panel[93:115, 543:649] = load("tickets")
        panel[584:626, 595:715] = load("claim")
        panel[101:110, 691:754] = counter(2)
        panel[202:211, 130:193] = counter(9)
        panel[230:633, 41:486] = (144, 182, 204)
        panel[230:284, 41:101] = 0
        detector = Detector()
        self.assertEqual(detector.detect(frame),
                         ((103, 90), View(2, 9, "board", True, (135, 257))))
        panel[101:110, 691:754] = counter(0, (0, 0, 255))
        self.assertEqual(detector.detect(frame)[1].tickets, 0)
        panel[101:110] = 0
        self.assertIsNone(detector.detect(frame))


class ExcavationTests(unittest.TestCase):
    def dig(self, flow, tickets, digs):
        board = View(tickets, digs, "board", True, (71, 257))
        self.assertEqual(flow.step(board).point, board.cell)
        self.assertIsNone(flow.step(board))
        prompt = View(tickets, digs, "spend")
        self.assertEqual(flow.step(prompt), YES)
        self.assertIsNone(flow.step(prompt))
        self.assertIsNone(flow.step(View(tickets, digs - 1, "result")))
        result = View(tickets - 1, digs - 1, "result")
        self.assertEqual(flow.step(result), OK)
        self.assertIsNone(flow.step(result))

    def test_exhaustion_at_every_point_including_last_dig(self):
        for total in range(11):
            for claimable in (False, True):
                with self.subTest(total=total, claimable=claimable):
                    flow = Excavation()
                    for i in range(total):
                        self.dig(flow, total - i, 10 - i)
                    empty = View(0, 10 - total, "board", claimable, (135, 257))
                    self.assertEqual(flow.step(empty), CLAIM)
                    self.assertEqual(flow.phase, "done")
                    self.assertIsNone(flow.step(empty))
                    self.assertIsNone(flow.step(View(0, 0, "result")))

    def test_cross_board_and_finish_with_two_tickets(self):
        flow = Excavation()
        self.dig(flow, 3, 1)
        completed = View(2, 0, "board", True)
        self.assertEqual(flow.step(completed), CLAIM)
        self.assertIsNone(flow.step(completed))
        for _ in range(4):
            self.assertEqual(flow.step(View(2, 0, "result")), OK)
        self.assertEqual(flow.step(View(2, 0, "board")), NEXT)
        self.assertIsNone(flow.step(View(2, 0, "board")))
        self.dig(flow, 2, 10)
        self.dig(flow, 1, 9)
        self.assertEqual(flow.step(View(0, 8, "board")), CLAIM)
        self.assertEqual(flow.phase, "done")

    def test_skip_unavailable_intermediate_reward(self):
        flow = Excavation()
        self.assertEqual(flow.step(View(5, 0, "board")), NEXT)
        self.assertIsNone(flow.step(View(5, 0, "board")))

    def test_never_confirm_an_unrequested_spend(self):
        flow = Excavation()
        self.assertIsNone(flow.step(View(1, 1, "spend")))
        flow.step(View(1, 1, "board", cell=(71, 257)))
        self.assertIsNone(flow.step(View(0, 1, "spend")))


if __name__ == "__main__":
    unittest.main()
