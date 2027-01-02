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
    def test_falls_back_to_saved_copy(self):
        u.RETRY_WAIT = 0
        real = u.fetch
        saved = u.parse_text((u.ROOT / "data" / "2027-01.txt").read_text())
        def page(rows): return "Prayer Times for January<table>" + "".join(
            f"<tr><td>{d:02d}</td>" + "".join(f"<td>{u.hhmm(r[c])}</td>" for c in u.COLS) + "</tr>"
            for d, r in rows.items()) + "</table>"
        shifted = {d: {c: v + 20 for c, v in r.items()} for d, r in saved.items()}
        def down(*a): raise OSError("down")
        try:
            for bad in (down, lambda *a: "<html>Maintenance</html>", lambda *a: page(shifted)):
                u.fetch, problems = bad, []
                days, _ = u.load(2027, 1, False, problems)
                self.assertEqual((len(days), len(problems)), (31, 1))
                self.assertEqual(days[date(2027, 1, 1)]["maghrib"], saved[1]["maghrib"])
            u.fetch, problems = (lambda *a: page(saved)), []
            u.load(2027, 1, False, problems); self.assertEqual(problems, [])
        finally:
            u.fetch = real
    def test_every_day_of_the_year_builds(self):
        days, fixed = {}, []
        for m in range(1, 13):
            d, f = u.load(2027, m, True); days |= d; fixed += f
        self.assertEqual((len(days), len(fixed)), (365, 7))
        self.assertEqual(u.build(days, fixed, date(2027, 1, 1)).count("BEGIN:VEVENT"),
                         365 * 5 + sum(d.weekday() == 4 and not (date(2027, 3, 28) <= d < date(2027, 10, 31)) for d in days))
    def test_jummah_only_and_page_times(self):
        days, fixed = u.load(2027, 1, True); table = {}
        u.build(days, fixed, date(2027, 1, 1), table=table)
        self.assertEqual([x[0] for x in table["2027-01-01"]], ["Fajr", "Jummah 1", "Jummah 2", "Asr", "Maghrib", "Isha"])
        self.assertEqual(table["2027-01-02"][0], ["Fajr", "06:26", "06:45", False])
        j = u.build(days, fixed, date(2027, 1, 1), jummah_only=True)
        self.assertEqual((j.count("BEGIN:VEVENT"), j.count("SUMMARY:Jummah")), (10, 10))
    def test_adhan_events(self):
        d1, f = u.load(2027, 1, True); d2, _ = u.load(2027, 2, True)
        c = u.build(d1 | d2, f, date(2027, 1, 1)).replace("\r\n ", "").split("BEGIN:VEVENT")
        one = lambda k: next(e for e in c if k in e)
        self.assertIn("DTSTART:20270102T062600Z", one("UID:20270102-fajr@"))
        self.assertIn("SUMMARY:Fajr\r\n", one("UID:20270102-fajr@"))
        self.assertIn("Jama'ah 06:45", one("UID:20270102-fajr@"))
        self.assertIn("DTSTART:20270101T121500Z", one("UID:20270101-jummah1@"))
        self.assertIn("not confirmed for this date", one("UID:20270210-isha@"))
    def test_printed_timetable_corrections(self):
        d, _ = u.load(2027, 1, True)
        self.assertEqual({r["dhuhr_j"] for r in d.values()}, {u.mins("12:30")})
if __name__ == "__main__": unittest.main()
