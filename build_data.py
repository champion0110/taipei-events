#!/usr/bin/env python3
"""產生 events.json：大台北（北北基桃）近期活動。

資料來源
  1. 文化部「藝文活動」開放資料（全台，篩出北北基桃）
  2. 新北市政府「活動訊息」開放資料
  3. markets.json：手動整理的固定市集（每週重複）

用法：python3 build_data.py
"""
import json, re, os, urllib.request
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
CULTURE = "https://cloud.culture.tw/frontsite/trans/SearchShowAction.do?method=doFindTypeJ&category=all"
NTPC = "https://data.ntpc.gov.tw/api/datasets/029e3fc2-1927-4534-8702-da7323be969b/json?size=2000"
HORIZON_DAYS = 120

TPE_DIST = "中正 大同 中山 松山 大安 萬華 信義 士林 北投 內湖 南港 文山".split()
NTPC_DIST = ("板橋 三重 中和 永和 新莊 新店 土城 蘆洲 汐止 樹林 鶯歌 三峽 淡水 瑞芳 五股 泰山 林口 "
             "深坑 石碇 坪林 三芝 石門 八里 平溪 雙溪 貢寮 金山 萬里 烏來").split()
CITIES = {"臺北市": "台北市", "台北市": "台北市", "新北市": "新北市", "基隆市": "基隆市", "桃園市": "桃園市"}
TICKET_SITES = ("opentix", "kktix", "tixcraft", "ticket.com.tw", "ibon", "famiticket", "udnfunlife",
                "accupass", "era.com.tw", "ticketplus", "jkface", "indievox", "beclass")
MARKET_RE = re.compile(r"市集|農夫市|農民市|創意市|跳蚤|擺攤|小農")

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "taipei-events-builder", "Accept": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=90))

def area_of(addr, lat=None, lng=None):
    a = re.sub(r"^\d{3,6}", "", (addr or "").strip().replace(" ", ""))
    a = re.sub(r"^(台灣|臺灣)", "", a)
    for k, v in CITIES.items():
        if a.startswith(k):
            m = re.match(r"(\S{1,3}?[區市鎮鄉])", a[len(k):])
            return v, (m.group(1) if m else "")
    m = re.match(r"(\S{2})區", a)
    if m and m.group(1) in TPE_DIST and not (lat and lat < 24.95):
        return "台北市", m.group(1) + "區"
    if m and m.group(1) in NTPC_DIST:
        return "新北市", m.group(1) + "區"
    if any(a.startswith(c) for c in ("臺", "台", "高", "新竹", "苗", "彰", "南投", "雲", "嘉", "屏", "宜", "花", "澎", "金門", "連江")):
        return None, ""
    if lat and lng and 24.95 <= lat <= 25.30 and 121.40 <= lng <= 121.80:
        return "大台北", ""
    return None, ""

def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None

def is_free(p):
    return bool(re.search(r"免費|免票|自由入場|自由參加|免報名費|^0元?$", p or ""))

def guess_cat(text, default="15"):
    if MARKET_RE.search(text):
        return "market"
    for pat, c in ((r"親子|兒童|童書|故事|說故事|繪本", "4"), (r"電影|影展|放映", "8"),
                   (r"演唱|音樂會|音樂|合唱|樂團", "1"), (r"戲劇|劇團|舞蹈|表演", "2"),
                   (r"講座|課程|工作坊|研習|讀書會|導覽", "7"), (r"展覽|特展|展出|展$", "6")):
        if re.search(pat, text):
            return c
    return default

class Builder:
    def __init__(self):
        self.today = date.today()
        self.horizon = self.today + timedelta(days=HORIZON_DAYS)
        self.venues, self.vidx, self.events = [], {}, []

    def venue(self, name, addr, area, dist, lat, lng):
        key = (name or "", addr or "")
        if key not in self.vidx:
            self.vidx[key] = len(self.venues)
            self.venues.append({"n": key[0] or key[1], "a": key[1], "c": area, "d": dist, "lat": lat, "lng": lng})
        return self.vidx[key]

    def in_window(self, st, en):
        return en.date() >= self.today and st.date() <= self.horizon

    def add(self, **ev):
        ev["s"].sort()
        self.events.append(ev)

    def culture(self):
        for e in fetch(CULTURE):
            sess = []
            for s in e.get("showInfo") or []:
                lat, lng = num(s.get("latitude")), num(s.get("longitude"))
                area, dist = area_of(s.get("location"), lat, lng)
                if not area:
                    continue
                try:
                    st = datetime.strptime(s["time"][:16], "%Y/%m/%d %H:%M")
                    en = datetime.strptime((s.get("endTime") or s["time"])[:16], "%Y/%m/%d %H:%M")
                except (KeyError, ValueError):
                    continue
                en = max(en, st)
                if not self.in_window(st, en):
                    continue
                v = self.venue(s.get("locationName"), s.get("location"), area, dist, lat, lng)
                sess.append([st.strftime("%Y-%m-%dT%H:%M"), en.strftime("%Y-%m-%dT%H:%M"), v, (s.get("price") or "").strip()])
            if not sess:
                continue
            url = e.get("sourceWebPromote") or e.get("webSales") or ""
            prices = [x[3] for x in sess if x[3]]
            if prices and all(is_free(p) for p in prices):
                tk = "free"
            elif prices or any(t in (e.get("webSales") or "").lower() for t in TICKET_SITES):
                tk = "paid"
            else:
                tk = ""
            title = e["title"].strip()
            cat = "market" if MARKET_RE.search(title) else (e.get("category") or "15")
            desc = re.sub(r"\s+", " ", e.get("descriptionFilterHtml") or "").strip()
            self.add(id=e["UID"], t=title, c=cat, s=sess, u=url, src=e.get("sourceWebName") or "文化部藝文活動",
                     unit=e.get("showUnit") or "", desc=desc[:160], hit=e.get("hitRate") or 0, tk=tk)

    def ntpc(self):
        for e in fetch(NTPC):
            try:
                st = datetime.strptime(e["activeDate"], "%m/%d/%Y")
                en = datetime.strptime(e.get("activeEndDate") or e["activeDate"], "%m/%d/%Y")
            except (KeyError, ValueError):
                continue
            en = max(en, st).replace(hour=23, minute=59)
            if not self.in_window(st, en) or (en - st).days > 200:
                continue
            area, dist = area_of(e.get("address"))
            if not area:
                area, dist = "新北市", ""
            if "網站" in (e.get("place") or "") or "線上" in (e.get("place") or ""):
                continue
            v = self.venue(e.get("place"), e.get("address"), area, dist, None, None)
            money = (e.get("money") or "").strip()
            
            title, desc = e["title"].strip(), re.sub(r"\s+", " ", e.get("description") or "").strip()
            tk = "free" if (is_free(money) or re.search(r"免費(入場|參加|參觀|報名)|免費", desc[:300])) else ("paid" if money else "")
            self.add(id="ntpc-" + e["id"], t=title, c=guess_cat(title + " " + desc[:60]),
                     s=[[st.strftime("%Y-%m-%dT%H:%M"), en.strftime("%Y-%m-%dT%H:%M"), v, money]],
                     u=e.get("aboutUrl") or "", src="新北市政府", unit=e.get("author") or "",
                     desc=desc[:160], hit=0, tk=tk)

    def markets(self):
        for m in json.load(open(os.path.join(HERE, "markets.json"), encoding="utf-8")):
            v = self.venue(m["venue"], m["addr"], m["area"], m["dist"], m.get("lat"), m.get("lng"))
            sess, d = [], self.today
            while d <= self.horizon:
                if d.isoweekday() % 7 in m["days"]:
                    sess.append([f"{d}T{m['start']}", f"{d}T{m['end']}", v, m.get("price", "")])
                d += timedelta(days=1)
            if sess:
                self.add(id="mkt-" + m["name"], t=m["name"], c="market", s=sess, u=m.get("url", ""),
                         src="固定市集", unit="", desc=m.get("note", ""), hit=0,
                         tk="free" if is_free(m.get("price", "")) else "")

def main():
    b = Builder()
    for name, step in (("文化部", b.culture), ("新北市", b.ntpc), ("市集", b.markets)):
        n = len(b.events)
        try:
            step()
        except Exception as ex:  # 一個來源壞掉不影響其他來源
            print(f"[警告] {name} 失敗：{ex}")
        print(f"{name}：{len(b.events) - n} 個活動")
    if len(b.events) < 50:
        raise SystemExit("活動數量異常偏少，不輸出，保留舊資料")
    data = {"updated": datetime.now().strftime("%Y-%m-%d %H:%M"), "venues": b.venues, "events": b.events}
    with open(os.path.join(HERE, "events.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"共 {len(b.events)} 個活動、{len(b.venues)} 個場地")

if __name__ == "__main__":
    main()
