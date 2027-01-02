#!/usr/bin/env python3
"""Build docs/prayer.ics from the timetable at emca.org.uk/prayer-time/.

python3 update.py            read the website (what GitHub runs every day)
python3 update.py --offline  use the saved copies in data/
If the website is down or looks wrong, that month's saved copy in data/ is used
and the run is marked failed so GitHub emails the owner. Odd-looking Jama'ah times are published as "(to confirm)".
"""
import calendar, json, re, sys, time, urllib.request
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

# ---------- SETTINGS TO CHECK WITH THE MOSQUE ----------
CAL_NAME = "EMCA Prayer Times"
CAL_COLOUR = "#07B0BC"                # Apple Calendar uses this; Google and Outlook pick their own
EVENTS_AT = "adhan"                  # "adhan" (when the prayer begins) or "jamaah". Jummah is always the khutbah
LOCATION = "EMCA, 283-291 Wandsworth Road, London SW8 2ND"   # "" to leave it out
GEO = ("51.477812", "-0.129335")      # map pin for the address above
DIRECTIONS = "https://adamsamyheba.github.io/emca-prayer-times/#directions"
CAL_DESC = "Unofficial. Times from emca.org.uk. Check with the mosque for changes."
# Jummah: (khutbah starts, prayer starts). "" = prayer time not known.
# Prayer times are from the mosque's January 2027 timetable.
JUMMAH_WINTER = [("12:15", "12:30"), ("13:00", "13:15")]
# Jama'ah times from the mosque's printed timetable, used instead of the website
# where the two differ: (first day, last day, prayer, time).
CORRECTIONS = [(date(2027, 1, 17), date(2027, 1, 31), "dhuhr", "12:30")]
JUMMAH_SUMMER = []                   # clocks-forward months: not known yet
# Expected Ramadan dates (moon-dependent). Add a year to RAMADAN_CONFIRMED once
# the website shows that year's Ramadan times.
RAMADAN = [(date(2027, 2, 8), date(2027, 3, 9)), (date(2028, 1, 28), date(2028, 2, 26))]
RAMADAN_CONFIRMED = set()            # e.g. {2027}
# The site's Isha Jama'ah jumps in mid-February, close to when Ramadan 2026 began.
ISHA_TO_CONFIRM = (date(2027, 2, 14), date(2027, 3, 28))
DAYS_AHEAD = 60
RETRY_WAIT = 20                      # seconds between tries if the website is slow
# -------------------------------------------------------

ROOT = Path(__file__).resolve().parent
SITE = "https://emca.org.uk/prayer-time/"
LONDON, UTC = ZoneInfo("Europe/London"), ZoneInfo("UTC")
COLS = ["fajr", "fajr_j", "sunrise", "dhuhr", "dhuhr_j", "asr", "asr_j",
        "maghrib", "maghrib_j", "isha", "isha_j"]
BEGINS = ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]
SUN = ["sunrise", "dhuhr", "maghrib"]   # set by the sun, so a given date barely changes
JAMAAH = ["fajr_j", "dhuhr_j", "asr_j", "isha_j"]
NAMES = [("fajr", "Fajr"), ("dhuhr", "Dhuhr"), ("asr", "Asr"),
         ("maghrib", "Maghrib"), ("isha", "Isha")]


def mins(s):
    h, m = map(int, s.split(":"))
    if h > 23 or m > 59:
        raise ValueError(f"bad time {s}")
    return h * 60 + m


def hhmm(n):
    return f"{n // 60:02d}:{n % 60:02d}"


class Rows(HTMLParser):
    """Collect the text of every table row, whatever the styling."""
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def flush_cell(self):
        if self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
        self.cell = None

    def flush_row(self):
        self.flush_cell()
        if self.row:
            self.rows.append(self.row)
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.flush_row()
            self.row = []
        elif tag in ("td", "th"):
            self.flush_cell()
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.flush_cell()
        elif tag in ("tr", "table"):
            self.flush_row()

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def parse_html(html, year, month):
    if not re.search(rf"Prayer Times for\s+(?:<[^>]+>\s*)*{calendar.month_name[month]}", html, re.I):
        raise ValueError(f"page is not headed {calendar.month_name[month]}")
    p = Rows()
    p.feed(html)
    p.close()
    p.flush_row()
    out = {}
    for r in p.rows:
        text = " ".join(r)
        m = re.fullmatch(r"(\d{1,2})((?:\s+\d{1,2}:\d{2}){11})", text)
        if m:
            day = int(m[1])
            if day in out:
                raise ValueError(f"day {day} appears twice")
            out[day] = dict(zip(COLS, map(mins, m[2].split())))
    return out


def parse_text(text):
    out = {}
    for line in text.splitlines():
        p = line.split()
        if p:
            out[int(p[0])] = dict(zip(COLS, map(mins, p[1:]), strict=True))
    return out


def check(rows, year, month):
    n = calendar.monthrange(year, month)[1]
    # A table reused from a common year may lack 29 Feb; that must be looked at.
    if sorted(rows) != list(range(1, n + 1)):
        raise ValueError(f"{year}-{month:02d}: expected {n} days, got {sorted(rows)}")
    for d, r in rows.items():
        v = [r[c] for c in COLS]
        if any(b < a for a, b in zip(v, v[1:])):
            raise ValueError(f"{year}-{month:02d}-{d:02d}: times out of order {[hhmm(x) for x in v]}")
    jumps = 0
    for d in range(2, n + 1):
        steps = [rows[d][c] - rows[d - 1][c] for c in BEGINS]
        if all(50 <= abs(s) <= 70 for s in steps) and month in (3, 10):
            jumps += 1
        elif any(abs(s) > 12 for s in steps):
            raise ValueError(f"{year}-{month:02d}-{d:02d}: a start time jumps oddly {steps}")
    if month in (3, 10) and jumps != 1:
        raise ValueError(f"{year}-{month:02d}: expected one clock change, saw {jumps}")


def clock_change(year, month):
    n = calendar.monthrange(year, month)[1]
    return next(d for d in range(n, 0, -1) if date(year, month, d).weekday() == 6)


def fix_clocks(rows, year, month):
    """The site reuses one table every year, so its clock change can be days off."""
    if month not in (3, 10):
        return []
    table = next(d for d in range(2, len(rows) + 1)
                 if abs(rows[d]["dhuhr"] - rows[d - 1]["dhuhr"]) >= 50)
    real = clock_change(year, month)
    if table == real:
        return []
    sign = 1 if month == 3 else -1
    if real < table:      # change happens earlier than the table thinks
        days, delta, donor = range(real, table), 60 * sign, dict(rows[table])
    else:                 # change happens later than the table thinks
        days, delta, donor = range(table, real), -60 * sign, dict(rows[table - 1])
    for d in days:
        r, gap = rows[d], rows[d]["maghrib_j"] - rows[d]["maghrib"]
        for c in BEGINS:
            r[c] += delta
        for c in JAMAAH:
            r[c] = donor[c]
        r["maghrib_j"] = r["maghrib"] + gap
    return [date(year, month, d) for d in days]


def odd_jamaah(rows):
    """Days where a Jama'ah is far from both neighbours: probably a typo."""
    odd = set()
    for d in rows:
        near = [rows[n] for n in (d - 1, d + 1) if n in rows]
        for c in JAMAAH:
            if near and all(abs(rows[d][c] - n[c]) > 30 for n in near):
                odd.add((d, c[:-2]))
    return odd


def fetch(year, month):
    last = calendar.monthrange(year, month)[1]
    req = urllib.request.Request(
        f"{SITE}?showdate={year}-{month:02d}-{last:02d}",
        headers={"User-Agent": "Mozilla/5.0 (EMCA prayer calendar updater)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", "replace")
        except OSError:
            if attempt == 2:
                raise
            time.sleep(RETRY_WAIT)


def same_sun(new, old, month):
    """Refuse a table for another place or date. An hour's shift is allowed only
    in March and October, when the mosque may correct its clock change."""
    for d in new:
        for c in SUN:
            if d in old:
                gap = abs(new[d][c] - old[d][c])
                if gap > 6 and not (month in (3, 10) and 54 <= gap <= 66):
                    raise ValueError(f"day {d} {c} moved {gap} minutes from the saved copy")


def load(year, month, offline, problems=None):
    f = ROOT / "data" / f"{year}-{month:02d}.txt"
    saved = parse_text(f.read_text()) if f.exists() else {}
    rows, extra = {}, []
    if not offline:
        try:
            rows = parse_html(fetch(year, month), year, month)
            if month == 2 and calendar.isleap(year) and 28 in rows and 29 not in rows:
                rows[29] = dict(rows[28])    # a reused table may have no 29 February
                extra = [date(year, 2, 29)]
            check(rows, year, month)
            same_sun(rows, saved, month)
            f.write_text("".join(f"{d:02d} " + " ".join(hhmm(rows[d][c]) for c in COLS) + "\n"
                                 for d in sorted(rows)))
        except Exception as e:
            if not saved or problems is None:
                raise
            problems.append(f"{year}-{month:02d} used the saved copy: {e}")
            rows, extra = {}, []
    if not rows:
        rows = saved
        check(rows, year, month)
    odd = odd_jamaah(rows)
    fixed = fix_clocks(rows, year, month) + extra
    check(rows, year, month)
    for d, r in rows.items():
        r["odd"] = {k for n, k in odd if n == d}
        for first, last, prayer, at in CORRECTIONS:
            if first <= date(year, month, d) <= last:
                r[prayer + "_j"] = mins(at)
    return {date(year, month, d): r for d, r in rows.items()}, fixed


def esc(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    out, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > 73:
            out.append(cur.decode())
            cur = b" "
        cur += b
    return "\r\n".join(out + [cur.decode()])


def place():
    """Address, map pin and the map card Apple Calendar shows."""
    if not LOCATION:
        return []
    return [f"LOCATION:{esc(LOCATION)}", f"GEO:{GEO[0]};{GEO[1]}",
            f'X-APPLE-STRUCTURED-LOCATION;VALUE=URI;X-ADDRESS="{LOCATION}";'
            f'X-APPLE-RADIUS=70;X-TITLE="{LOCATION}":geo:{GEO[0]},{GEO[1]}']


def event(day, key, at, title, desc, stamp, length=15):
    start = datetime(day.year, day.month, day.day, at // 60, at % 60, tzinfo=LONDON).astimezone(UTC)
    end = start + timedelta(minutes=length)
    return ["BEGIN:VEVENT", f"UID:{day:%Y%m%d}-{key}@emca-prayer-calendar",
            f"DTSTAMP:{stamp}", f"DTSTART:{start:%Y%m%dT%H%M%SZ}", f"DTEND:{end:%Y%m%dT%H%M%SZ}",
            f"SUMMARY:{esc(title)}", f"DESCRIPTION:{esc(desc)}",
            *place(),
            "TRANSP:TRANSPARENT", "END:VEVENT"]


def build(days, fixed, today, jummah_only=False, table=None):
    """The calendar text. If table is given, fill it with what the web page shows."""
    name_ = CAL_NAME.replace("Prayer", "Jummah") if jummah_only else CAL_NAME
    stamp = f"{today:%Y%m%d}T000000Z"
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//EMCA prayer calendar//EN",
           "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{esc(name_)}",
           f"X-APPLE-CALENDAR-COLOR:{CAL_COLOUR}",
           f"X-WR-CALDESC:{esc(CAL_DESC)}",
           "X-WR-TIMEZONE:Europe/London", "REFRESH-INTERVAL;VALUE=DURATION:PT12H",
           "X-PUBLISHED-TTL:PT12H"]
    for day in sorted(days):
        r = days[day]
        ramadan = any(a <= day <= b and a.year not in RAMADAN_CONFIRMED for a, b in RAMADAN)
        tag = " (to confirm)" if ramadan or day in fixed else ""
        note = "\nRamadan times not yet confirmed by the mosque." if ramadan else ""
        if day in fixed:
            note += "\nAdjusted because the website's table does not fit this date; check with the mosque."
        if LOCATION:
            note += f"\nDirections: {DIRECTIONS}"
        note += "\nUnofficial. Source: emca.org.uk"
        shown = []
        if table is not None:
            table[str(day)] = shown
        for key, name in NAMES:
            if jummah_only and not (key == "dhuhr" and day.weekday() == 4):
                continue
            begins = f"{name} begins {hhmm(r[key])}"
            if key == "fajr":
                begins += f"\nSunrise {hhmm(r['sunrise'])}"
            if key == "dhuhr" and day.weekday() == 4:
                noon = datetime(day.year, day.month, day.day, 12, tzinfo=LONDON)
                times = JUMMAH_SUMMER if noon.dst() else JUMMAH_WINTER
                for i, (khutbah, prayer) in enumerate(times, 1):
                    text = f"Khutbah starts {khutbah}\n"
                    if prayer:
                        text += f"Prayer starts {prayer}\n"
                    out += event(day, f"jummah{i}", mins(khutbah), f"Jummah {i} khutbah{tag}",
                                 text + begins + note, stamp, 45)
                    shown.append([f"Jummah {i}", hhmm(r[key]), khutbah, bool(tag)])
                if not times:
                    out += event(day, "jummah1", r["dhuhr"], "Jummah (check time with mosque)",
                                 begins + note, stamp)
                    shown.append(["Jummah", hhmm(r[key]), "", True])
                continue
            unsure = key in r["odd"] or (key == "isha" and day.year not in RAMADAN_CONFIRMED
                                         and ISHA_TO_CONFIRM[0] <= day <= ISHA_TO_CONFIRM[1])
            mark = tag or (" (to confirm)" if unsure else "")
            jamaah = hhmm(r[key + "_j"])
            if EVENTS_AT == "adhan":
                text = (f"Usual Jama'ah {jamaah}, not confirmed for this date" if mark
                        else f"Jama'ah {jamaah}")
                out += event(day, key, r[key], name, f"{text}\n{begins}{note}", stamp)
            else:
                out += event(day, key, r[key + "_j"], f"{name} Jama'ah{mark}", begins + note, stamp)
            shown.append([name, hhmm(r[key]), hhmm(r[key + "_j"]), bool(mark)])
    return "\r\n".join(map(fold, out + ["END:VCALENDAR"])) + "\r\n"


def main(argv):
    offline = "--offline" in argv
    today = datetime.now(LONDON).date()
    end = today + timedelta(days=DAYS_AHEAD)
    days, fixed, problems, problem, y, m = {}, [], [], None, today.year, today.month
    while (y, m) <= (end.year, end.month):
        try:
            got, f = load(y, m, offline, problems)
        except Exception as e:
            if not days:
                raise
            problem = f"Stopped before {y}-{m:02d}: {e}"
            break
        days |= got
        fixed += f
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    days = {d: r for d, r in days.items() if today <= d <= end}
    if problem and len(days) < 14:
        raise ValueError(f"only {len(days)} good days. {problem}")
    table = {}
    (ROOT / "docs" / "prayer.ics").write_bytes(build(days, fixed, today, table=table).encode())
    (ROOT / "docs" / "jummah.ics").write_bytes(build(days, fixed, today, jummah_only=True).encode())
    (ROOT / "docs" / "times.json").write_text(json.dumps(table, separators=(",", ":")) + "\n")
    print(f"Wrote {len(days)} days, {today} to {end}. Adjusted: {[str(d) for d in fixed]}")
    (ROOT / "docs" / "status.json").write_text(json.dumps(
        {"checked": datetime.now(UTC).isoformat(timespec="minutes"),
         "ok": not (problems or problem)}) + "\n")
    problem = "; ".join(problems + ([problem] if problem else []))
    if problem:       # the calendar is saved; exit red so someone looks
        sys.exit(problem)


if __name__ == "__main__":
    main(sys.argv[1:])
