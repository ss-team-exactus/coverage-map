#!/usr/bin/env python3
"""Build the coverage map. Usage: MAP_PASSWORD=... python3 build.py [config.json] ["as of" text] [--force]

Input : data/techs.csv  (approx_address, ir_capable, status, n) aggregated, no names
        data/manual_locations.csv (approx_address, lat, lng) for places the lookup misses
Config: config.json (or a client file passed as argv[1])
Output: index.html (encrypted, published by GitHub Pages), build/report.txt (local only)
"""
import os, base64, re, csv, json, sys, datetime, pathlib, collections
import zipcodes, us

ROOT = pathlib.Path(__file__).parent
args = [a for a in sys.argv[1:] if not a.startswith("--")]
sys.argv = [sys.argv[0]] + args + [a for a in sys.argv[1:] if a.startswith("--")]
cfg = json.loads((ROOT / (args[0] if args else "config.json")).read_text())
from zoneinfo import ZoneInfo
_now = datetime.datetime.now(ZoneInfo("America/New_York"))
as_of = args[1] if len(args) > 1 else _now.strftime("%b %-d, %Y, %-I:%M %p ") + _now.tzname()
FORCE = "--force" in sys.argv

BLOCKED = {"name", "full name", "email", "phone", "home address", "street"}

def norm(city):
    c = re.sub(r"^ST\.?\s", "SAINT ", city.upper().strip())
    return re.sub(r"[^A-Z0-9]+", " ", c).strip()

def city_index():
    idx = collections.defaultdict(list)
    for z in zipcodes.list_all():
        if z["lat"] and z["zip_code_type"] == "STANDARD":
            idx[(norm(z["city"]), z["state"])].append((float(z["lat"]), float(z["long"])))
            for alt in z.get("acceptable_cities") or []:
                idx[(norm(alt), z["state"])].append((float(z["lat"]), float(z["long"])))
    return {k: (round(sum(p[0] for p in v) / len(v), 3), round(sum(p[1] for p in v) / len(v), 3)) for k, v in idx.items()}

def read_csv(name):
    p = ROOT / "data" / name
    return list(csv.DictReader(p.open())) if p.exists() else []

rows = read_csv("techs.csv")
assert rows and not (set(k.lower() for k in rows[0]) & BLOCKED), "input has personal fields or is empty"
manual = {r["approx_address"].strip().upper(): (float(r["lat"]), float(r["lng"])) for r in read_csv("manual_locations.csv")}
idx = city_index()

std, thr, unmatched, skipped = collections.Counter(), collections.Counter(), collections.Counter(), 0
coords = {}
covered = set()
for r in rows:
    if r["status"] not in cfg["statuses"]:
        continue
    n = int(r["n"])
    addr = (r["approx_address"] or "").strip()
    if not addr:
        skipped += n
        continue
    key = addr.upper()
    if key in manual:
        coords[addr] = manual[key]
        label = addr
    else:
        parts = [p.strip() for p in addr.split(",")]
        st = us.states.lookup(parts[1].split()[0]) if len(parts) >= 2 and parts[1] else None
        if st is None and len(parts) >= 2:
            st = us.states.lookup(re.sub(r"[^A-Za-z ]", "", parts[1]).strip())
        hit = idx.get((norm(parts[0]), st.abbr)) if st else None
        if not hit:
            unmatched[addr] += n
            continue
        label = f"{parts[0].strip()}, {st.abbr}"
        covered.add(st.name)
        coords[label] = hit
    std[label] += n
    if (r["ir_capable"] or "").strip().lower() == "yes":
        thr[label] += n

def pts(counter):
    return [{"label": a, "lat": coords[a][0], "lng": coords[a][1], "n": n} for a, n in sorted(counter.items())]

data = {"config": cfg, "as_of": as_of, "standard": pts(std), "thermal": pts(thr),
        "covered_states": sorted(covered),
        "totals": {"states": len(covered), "standard": sum(std.values()), "thermal": sum(thr.values())}}

basemap = (ROOT / "vendor/states-10m.json").read_text()
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
pw = os.environ.get("MAP_PASSWORD")
assert pw, "set MAP_PASSWORD"
salt, iv, it = os.urandom(16), os.urandom(12), 310000
key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())
ct = AESGCM(key).encrypt(iv, json.dumps(data, separators=(",", ":")).encode(), None)
enc = lambda x: base64.b64encode(x).decode()
payload = {"salt": enc(salt), "iv": enc(iv), "iter": it, "ct": enc(ct)}
html = (ROOT / "src/template.html").read_text()
html = (html.replace("{{TITLE}}", cfg["title"]).replace("{{SUBTITLE}}", cfg.get("subtitle",""))
            .replace("{{DATA}}", json.dumps(payload))
            .replace("{{BASEMAP}}", basemap))
def previous_total():
    old = ROOT / "index.html"
    if not old.exists():
        return None
    m = re.search(r'id="coverage-data" type="application/json">(.*?)</script>', old.read_text(), re.S)
    try:
        e = json.loads(m.group(1)); d = lambda x: base64.b64decode(x)
        k = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=d(e["salt"]), iterations=e["iter"]).derive(pw.encode())
        return json.loads(AESGCM(k).decrypt(d(e["iv"]), d(e["ct"]), None))["totals"]["standard"]
    except Exception:
        return None

prev, new = previous_total(), data["totals"]["standard"]
(ROOT / "build").mkdir(exist_ok=True)
if prev and abs(new - prev) / prev > 0.20 and not FORCE:
    sys.exit(f"ABORT: technician count changed {prev} -> {new} (over 20%). Check the pull, rerun with --force if real.")
(ROOT / "index.html").write_text(html)

total_in = sum(int(r["n"]) for r in rows if r["status"] in cfg["statuses"])
report = [f"as_of: {as_of}", f"previous total: {prev}", f"statuses: {cfg['statuses']}",
          f"technicians in scope: {total_in}", f"mapped: {data['totals']['standard']} at {len(std)} locations",
          f"states covered: {len(covered)}", f"thermal (IR drone = Yes): {data['totals']['thermal']}",
          f"no approximate address: {skipped}", f"address not matched: {sum(unmatched.values())}"]
report += [f"  - {a} ({n})" for a, n in unmatched.most_common()]
(ROOT / "build/report.txt").write_text("\n".join(report) + "\n")
print("\n".join(report))
