import re, time, urllib.request, collections
from urllib.parse import urljoin
import update as u
bad = 0
for i in range(15):
    y, m = 2027 + i // 12, i % 12 + 1
    try:
        d, f = u.load(y, m, False)
        odd = sorted((str(k), sorted(r["odd"])) for k, r in d.items() if r["odd"])
        print("OK", y, m, len(d), "adjusted", [str(x) for x in f], "odd", odd)
    except Exception as e:
        bad += 1; print("BAD", y, m, repr(e))
    time.sleep(2)
def get(x):
    return urllib.request.urlopen(urllib.request.Request(x, headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read().decode("utf-8", "replace")
try:
    h = get("https://emca.org.uk/"); c = collections.Counter()
    css = [urljoin("https://emca.org.uk/", x) for x in re.findall(r'href=["\']([^"\']+\.css[^"\']*)', h)]
    for s in [h] + [get(x.replace("&#038;", "&")) for x in css if "emca.org.uk" in x][:25]:
        c.update(x.lower() for x in re.findall(r"#[0-9a-fA-F]{6}\b", s))
    print("COLOURS", c.most_common(30))
    print("ACCENT", sorted(set(re.findall(r"--e-global-color-[\w-]+:\s*#[0-9a-fA-F]+", h + "".join(get(x.replace("&#038;", "&")) for x in css if "elementor/css" in x)))))
    print("LOGO", re.findall(r'<img[^>]+(?:logo)[^>]*>', h, re.I)[:3])
except Exception as e: print("COLOURS failed", repr(e))
print("FAILED MONTHS", bad)
