"""Fetch permitted sources, store history in SQLite, export site/data.json."""
import json, os, re, sqlite3, urllib.request
from datetime import datetime, timedelta, timezone, date
from html.parser import HTMLParser

NOW = datetime.now(timezone.utc).isoformat(timespec="seconds")
UA = "IPOGMPDashboard/1.0 (+https://github.com/%s)" % os.getenv("GITHUB_REPOSITORY", "local")
SOURCES = {  # id: (name, url, disabled reason or None)
 "ipogyani": ("IPO Gyani","https://ipogyani.com/","No API or reuse permission found. Ask for written permission."),
 "ipo360": ("IPO360","https://www.ipo360.in/ipo","Terms forbid reproduction without written consent."),
 "ipoguru": ("IPO Guru","https://www.ipoguru.in/",None),
 "ipowiz": ("IPOwiz","https://www.ipowiz.in/ipo-grey-market-premium-live-ipo-gmp","Terms forbid scraping."),
 "nifty20": ("Nifty20","https://nifty20.com/ipo-gmp/","Terms page could not be checked. Ask for permission."),
 "theipolist": ("The IPO List","https://theipolist.in/ipo-gmp",None),
}

def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")

ALIASES = {"sagardefence": "sagardefenceengineering", "oravelstaysoyo": "oyo", "oravelstays": "oyo"}
def key(name):
    s = re.sub(r"\b(ipo|limited|ltd|india|sme|the)\b", " ", name.lower().replace("&", " and "))
    k = re.sub(r"[^a-z0-9]", "", s)
    return ALIASES.get(k, k)

def num(v):
    try: return float(str(v).replace(",", "").replace("−", "-"))
    except ValueError: return None

def ipoguru():
    k = os.getenv("IPOGURU_API_KEY")
    if not k: raise RuntimeError("IPOGURU_API_KEY is not set")
    j = json.loads(get("https://www.ipoguru.in/api/v2/ipos?months=3", {"X-API-KEY": k}))
    for x in j["data"]:
        g = x.get("gmp") or {}
        yield dict(name=x.get("display_name") or x["name"], gmp=num(g.get("price")),
                   updated=g.get("updated_at"), status="Listed" if x.get("is_listed") else x.get("status"),
                   open=x.get("open_date"), close=x.get("close_date"), price=num(x.get("price_max")))

class Rows(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.cell=None; self.text=[]
    def handle_starttag(self, t, a):
        if t == "tr": self.rows.append([])
        elif t in ("td","th"): self.cell=[]
        elif self.cell is not None: self.cell.append(" ")
    def handle_endtag(self, t):
        if t in ("td","th") and self.cell is not None and self.rows:
            self.rows[-1].append(" ".join("".join(self.cell).split())); self.cell=None
        elif self.cell is not None: self.cell.append(" ")
    def handle_data(self, d):
        self.text.append(d)
        if self.cell is not None: self.cell.append(d)

NAME_END = re.compile(r"\s+(Mainboard|SME)\b.*$")
def theipolist():
    p = Rows(); p.feed(get(SOURCES["theipolist"][1]))
    m = re.search(r"as it stood at the start of\s*(\d{1,2} \w{3} \d{4})", "".join(p.text))
    stamp = "start of " + m.group(1) if m else None
    found = 0
    for r in p.rows:
        if len(r) != 6 or not re.match(r"(Open|Upcoming|Closed)", r[1]): continue
        # first cell is "<logo letter> <name> Mainboard|SME <status>"
        name = NAME_END.sub("", re.sub(r"^\S\s+(?=\S)", "", r[0])).strip()
        if r[3].startswith("No GMP"): gmp = None
        else:
            g = re.match(r"([+\-−]?)\s*₹\s*([\d,]+(?:\.\d+)?)(?=\s|$)", r[3])
            if not g: continue
            gmp = num(g[2]) * (-1 if g[1] in ("-","−") else 1)
            # cross-check: implied listing minus upper band must equal GMP
            band = re.findall(r"[\d,]+(?:\.\d+)?", r[2]); imp = re.findall(r"[\d,]+(?:\.\d+)?", r[4])
            if band and imp and abs(num(imp[0]) - num(band[-1]) - gmp) > 0.51: continue
        found += 1
        yield dict(name=name, gmp=gmp, updated=stamp, status=r[1].split()[0])
    if not found: raise RuntimeError("Page layout changed: no rows parsed")

def calendar():
    """The IPO List open dataset (dates and status only, no GMP)."""
    j = json.loads(get("https://theipolist.in/data/ipos.json"))
    rows = j if isinstance(j, list) else next(v for v in j.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "slug" in v[0])
    cut = (date.today() - timedelta(days=30)).isoformat()
    for x in rows:
        if (x.get("listing_date") or x.get("close_date") or "9999") < cut: continue
        st = {"coming_soon":"Upcoming"}.get(x["status"], x["status"].title())
        yield dict(name=x["name"], status=st, open=x.get("open_date"), close=x.get("close_date"), price=x.get("price_band_max_inr"))

db = sqlite3.connect("data/gmp.db")
db.executescript("""
CREATE TABLE IF NOT EXISTS ipo(key TEXT PRIMARY KEY, name TEXT, status TEXT, open TEXT, close TEXT, price REAL, seen TEXT);
CREATE TABLE IF NOT EXISTS current(key TEXT, source TEXT, gmp REAL, updated TEXT, fetched TEXT, PRIMARY KEY(key,source));
CREATE TABLE IF NOT EXISTS history(key TEXT, source TEXT, gmp REAL, updated TEXT, fetched TEXT);
CREATE TABLE IF NOT EXISTS health(source TEXT PRIMARY KEY, ok TEXT, error TEXT);
""")

def upsert(x):
    k = key(x["name"])
    db.execute("""INSERT INTO ipo VALUES(?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET
      status=COALESCE(excluded.status,status), open=COALESCE(excluded.open,open),
      close=COALESCE(excluded.close,close), price=COALESCE(excluded.price,price), seen=excluded.seen""",
      (k, x["name"], x.get("status"), x.get("open"), x.get("close"), x.get("price"), NOW))
    return k

def run():
    # later writers win on status: calendar is applied last
    for sid, fn in (("theipolist", theipolist), ("ipoguru", ipoguru)):
        old = db.execute("SELECT ok FROM health WHERE source=?", (sid,)).fetchone()
        try:
            rows = list(fn())
            db.execute("DELETE FROM current WHERE source=?", (sid,))
            for x in rows:
                k = upsert(x)
                if x["gmp"] is None: continue
                db.execute("INSERT OR REPLACE INTO current VALUES(?,?,?,?,?)", (k,sid,x["gmp"],x["updated"],NOW))
                last = db.execute("SELECT gmp,updated FROM history WHERE key=? AND source=? ORDER BY rowid DESC LIMIT 1", (k,sid)).fetchone()
                if last != (x["gmp"], x["updated"]):
                    db.execute("INSERT INTO history VALUES(?,?,?,?,?)", (k,sid,x["gmp"],x["updated"],NOW))
            db.execute("INSERT OR REPLACE INTO health VALUES(?,?,NULL)", (sid,NOW))
        except Exception as e:  # a failed source shows N/A, never old or guessed values
            db.execute("DELETE FROM current WHERE source=?", (sid,))
            db.execute("INSERT OR REPLACE INTO health VALUES(?,?,?)", (sid, old[0] if old else None, str(e)[:200]))
    try:
        for x in calendar(): upsert(x)
    except Exception as e: print("calendar failed:", e)
    db.commit(); export()

def export():
    ipos = []
    cut = (datetime.now(timezone.utc)-timedelta(days=30)).isoformat()
    for k,name,st,o,c,price,seen in db.execute("SELECT * FROM ipo WHERE seen>? ORDER BY COALESCE(open,'9999') DESC", (cut,)).fetchall():
        cur = {s:dict(gmp=g,updated=u,fetched=f) for s,g,u,f in db.execute("SELECT source,gmp,updated,fetched FROM current WHERE key=?", (k,))}
        hist = db.execute("SELECT source,gmp,updated,fetched FROM history WHERE key=? ORDER BY rowid DESC LIMIT 30", (k,)).fetchall()
        ipos.append(dict(name=name,status=st,open=o,close=c,price=price,gmp=cur,history=hist))
    health = {s:dict(ok=o,error=e) for s,o,e in db.execute("SELECT * FROM health")}
    src = [dict(id=i,name=n,url=u,disabled=d,**health.get(i,{})) for i,(n,u,d) in SOURCES.items()]
    ok = [h["ok"] for h in health.values() if h["ok"]]
    json.dump(dict(success=max(ok) if ok else None, sources=src, ipos=ipos), open("site/data.json","w"), ensure_ascii=False)

if __name__ == "__main__": run()
