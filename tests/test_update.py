import sys, unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import update as u

def march():
    base = [294, 315, 390, 737, 765, 912, 930, 1074, 1082, 1157, 1200]
    return {d: dict(zip(u.COLS, [x + (60 if d >= 29 else 0) for x in base])) for d in range(1, 32)}
def october():
    base = [360, 375, 450, 770, 810, 920, 945, 1075, 1083, 1160, 1185]
    return {d: dict(zip(u.COLS, [x - (60 if d >= 25 else 0) for x in base])) for d in range(1, 32)}

class T(unittest.TestCase):
    def test_clock_fix(self):
        m = march(); u.check(m, 2027, 3)
        self.assertEqual(u.fix_clocks(m, 2027, 3), [date(2027, 3, 28)])
        self.assertEqual(m[28], m[29])
        o = october(); self.assertEqual([d.day for d in u.fix_clocks(o, 2027, 10)], list(range(25, 31)))
        self.assertEqual(o[30], o[24]); u.check(o, 2027, 10)
        self.assertEqual(u.fix_clocks(march(), 2026, 3), [])
        s = march(); self.assertEqual([d.day for d in u.fix_clocks(s, 2030, 3)], [29, 30])
        self.assertEqual(s[30], s[28])
    def test_html(self):
        row = lambda d: f"<tr class=x><td>{d:02d}</td>" + "".join(f"<td><span>{u.hhmm(300+i*60)}</span></td>" for i in range(11)) + "</tr>"
        h = "<h3>« December Prayer Times for January February »</h3><table>" + "".join(map(row, range(1, 32))) + "</table>"
        rows = u.parse_html(h, 2027, 1); u.check(rows, 2027, 1)
        with self.assertRaises(ValueError): u.parse_html(h, 2027, 2)
        del rows[4]
        with self.assertRaises(ValueError): u.check(rows, 2027, 1)
    def test_odd_jamaah(self):
        m = march(); self.assertEqual(u.odd_jamaah(m), set())
        m[9]["isha_j"] = 1380
        self.assertEqual(u.odd_jamaah(m), {(9, "isha")})
if __name__ == "__main__": unittest.main()
