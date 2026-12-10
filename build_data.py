#!/usr/bin/env python3
"""產生 events.json：大台北（北北基桃）近期活動。

資料來源
  1. 文化部「藝文活動」開放資料（全台，篩出北北基桃）
  2. 新北市政府「活動訊息」開放資料
  3. 活動通 Accupass：民間、企業、品牌舉辦的台北活動（讀取活動頁公開的 schema.org 資料）
  4. 台北世貿／南港展覽館展覽檔期表：企業與公協會主辦的展覽
  5. 各場地官網（venue_sources.py）：華山、松菸、北流、小巨蛋、TICC、Legacy、Zepp、花博公園
  6. 民眾投稿：Google 表單回應試算表（config.json 的 sheet_csv_url），自動上架並顯示投稿者名稱
  7. markets.json：手動整理的固定市集（每週重複）
  另外 venues.json 是熱門場地清單：用來在活動通搜尋，以及網頁的「場地」篩選

用法：python3 build_data.py                    # 全部重抓（每天一次）
      python3 build_data.py --submissions-only # 只更新投稿：以線上的 events.json 為底，換上最新投稿（每小時）
"""
import csv, hashlib, html, io, json, re, os, time, urllib.parse, urllib.request
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import venue_sources  # noqa: E402  同資料夾的場地官網抓取
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
CULTURE = "https://cloud.culture.tw/frontsite/trans/SearchShowAction.do?method=doFindTypeJ&category=all"
NTPC = "https://data.ntpc.gov.tw/api/datasets/029e3fc2-1927-4534-8702-da7323be969b/json?size=2000"
HORIZON_DAYS = 120
UA = "Mozilla/5.0 (compatible; taipei-events-builder; +https://github.com/champion0110/taipei-events)"
ACCUPASS_KEYWORDS = ["", "音樂", "展覽", "市集", "親子", "講座", "工作坊", "手作", "派對", "運動", "路跑", "戶外",
                     "美食", "品酒", "咖啡", "讀書會", "電影", "藝術", "設計", "科技", "創業", "免費", "瑜珈", "攝影",
                     "寵物", "動漫", "遊戲", "脫口秀", "交友", "導覽",
                     "聖誕", "跨年", "演唱會", "爵士", "古典", "獨立音樂", "電音", "劇場", "舞蹈", "親子活動", "親子共學",
                     "研討會", "論壇", "講堂", "健行", "登山", "露營", "烘焙", "料理", "花藝", "香氛", "陶藝", "繪畫",
                     "插畫", "書法", "茶", "啤酒", "威士忌", "桌遊", "密室", "AI", "行銷", "投資", "理財", "職涯",
                     "語言交換", "英文", "日文", "冥想", "身心靈", "公益", "志工", "永續", "貓", "快閃店", "藝文",
                     "板橋", "新莊", "信義區", "中山區", "大安區", "松山區", "內湖", "南港", "士林", "淡水", "桃園"]
# 熱門場地也拿來搜尋（場地清單與網頁的「場地」篩選共用 venues.json）
ACCUPASS_MAX_EVENTS = 1800   # 每天最多讀幾個活動頁
ACCUPASS_WORKERS = 4        # 同時連線數，保持小數字避免造成對方負擔
ACCUPASS_DELAY = 0.3
TWTC = "https://www.twtc.com.tw/exhibition?p=home"
TWTC_HALLS = {"世貿一館": "臺北市信義區信義路五段5號", "南港展覽館1館": "臺北市南港區經貿二路1號",
              "南港展覽館2館": "臺北市南港區經貿二路2號"}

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

def get_html(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"})
    return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore")

def strip_tags(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def iso(s):
    """'2026-12-09T20:00:00+08:00' -> datetime（台灣時間，去掉時區）"""
    return datetime.strptime(s[:16], "%Y-%m-%dT%H:%M")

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
    for pat, c in ((r"親子|兒童|童書|故事|說故事|繪本|孩子|小朋友", "4"), (r"電影|影展|放映", "8"),
                   (r"演唱|音樂會|音樂|合唱|樂團|爵士|DJ|派對|Live", "1"), (r"戲劇|劇團|舞蹈|表演|脫口秀|即興", "2"),
                   (r"講座|課程|工作坊|研習|讀書會|導覽|分享會|論壇|體驗|手作|DIY", "7"), (r"展覽|特展|展出|博覽會|展$", "6")):
        if re.search(pat, text):
            return c
    return default

CONFIG = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))

def norm_title(t):
    return re.sub(r"[\s　\-–—_|｜:：·・,，.。!！?？'\"「」『』《》()（）【】\[\]]", "", (t or "").lower())

def parse_when(s, end=False):
    """看得懂 2026-12-20 14:00、2026/12/20 下午 2:00:00、2026/12/20 2:00:00 PM、只有日期。"""
    s = s or ""
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:\D*?(\d{1,2})[:：](\d{2}))?", s)
    if not m:
        return None
    y, mo, d, hh, mm = m.groups()
    try:
        if hh is None:
            return datetime(int(y), int(mo), int(d), 23 if end else 0, 59 if end else 0)
        h = int(hh)
        if re.search(r"下午|晚上|PM|pm", s) and h < 12:
            h += 12
        elif re.search(r"上午|凌晨|AM|am", s) and h == 12:
            h = 0
        return datetime(int(y), int(mo), int(d), h, int(mm))
    except ValueError:
        return None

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

    def accupass(self):
        def polite(url):
            try:
                return get_html(url)
            except Exception:
                return ""
            finally:
                time.sleep(ACCUPASS_DELAY)
        venue_kw = [k for v in json.load(open(os.path.join(HERE, "venues.json"), encoding="utf-8")) for k in v["search"]]
        searches = ["https://www.accupass.com/search?" + urllib.parse.urlencode({"q": kw, "l": "taipei"})
                    for kw in ACCUPASS_KEYWORDS + venue_kw]
        ids = []
        with ThreadPoolExecutor(ACCUPASS_WORKERS) as pool:
            for page in pool.map(polite, searches):
                for i in re.findall(r"/event/(\d{10,})", page):
                    if i not in ids:
                        ids.append(i)
        print(f"活動通：搜尋到 {len(ids)} 個活動，讀取前 {min(len(ids), ACCUPASS_MAX_EVENTS)} 個", flush=True)
        ids = ids[:ACCUPASS_MAX_EVENTS]
        with ThreadPoolExecutor(ACCUPASS_WORKERS) as pool:
            pages = list(pool.map(polite, [f"https://www.accupass.com/event/{i}" for i in ids]))
        seen_titles = {norm_title(e["t"]) for e in self.events}
        for i, page in zip(ids, pages):
            url = f"https://www.accupass.com/event/{i}"
            ev = None
            for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
                try:
                    d = json.loads(block)
                except ValueError:
                    continue
                for x in d if isinstance(d, list) else [d]:
                    if isinstance(x, dict) and x.get("@type") == "Event":
                        ev = x
            if not ev or "Online" in (ev.get("eventAttendanceMode") or ""):
                continue
            loc = ev.get("location") or {}
            if isinstance(loc, list):
                loc = loc[0] if loc else {}
            addr = loc.get("address") or ""
            if isinstance(addr, dict):
                addr = (addr.get("addressRegion") or "") + (addr.get("addressLocality") or "") + (addr.get("streetAddress") or "")
            area, dist = area_of(addr)
            if not area:
                continue
            try:
                st, en = iso(ev["startDate"]), iso(ev.get("endDate") or ev["startDate"])
            except (KeyError, ValueError):
                continue
            en = max(en, st)
            if not self.in_window(st, en) or (en - st).days > 200:
                continue
            title = strip_tags(ev.get("name"))
            if not title or norm_title(title) in seen_titles:
                continue
            seen_titles.add(norm_title(title))
            desc = strip_tags(ev.get("description"))
            org = ev.get("organizer") or {}
            org = (org[0] if isinstance(org, list) and org else org) if not isinstance(org, dict) else org
            offers = ev.get("offers") or []
            offers = offers if isinstance(offers, list) else [offers]
            prices = [float(o.get("price")) for o in offers if isinstance(o, dict) and str(o.get("price", "")).replace(".", "", 1).isdigit()]
            if prices and max(prices) == 0:
                tk = "free"
            elif prices:
                tk = "paid"
            else:
                full = title + " " + desc
                if re.search(r"免費(入場|參加|參與|報名|活動)|免報名費|不收費", full):
                    tk = "free"
                elif re.search(r"(NT\$|NTD|\$|＄)\s?\d|\d[\d,]*\s?元|票價|早鳥|報名費|費用[:：｜|]\s?\d", full):
                    tk = "paid"
                else:
                    tk = ""
            price = ("免費" if tk == "free" else (f"{int(min(prices))} 元起" if prices else ""))
            v = self.venue(strip_tags(loc.get("name")) or addr, addr, area, dist, None, None)
            self.add(id="acc-" + i, t=title, c=guess_cat(title + " " + desc[:80], "15"),
                     s=[[st.strftime("%Y-%m-%dT%H:%M"), en.strftime("%Y-%m-%dT%H:%M"), v, price]],
                     u=url, src="活動通", unit=strip_tags(org.get("name") if isinstance(org, dict) else ""),
                     desc=desc[:160], hit=0, tk=tk)

    def twtc(self):
        first = get_html(TWTC)
        pages = [(self.today.year, first)]
        # 下一季的檔期表要用 ASP.NET 的表單送出取得
        q = (self.today.month - 1) // 3 + 1
        nxt = [(self.today.year + (q + k - 1) // 4, (q + k - 1) % 4 + 1) for k in (1, 2)]
        hidden = dict(re.findall(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', first))
        for y, m in nxt:
            data = {**{k: html.unescape(v) for k, v in hidden.items()}, "__EVENTTARGET": "ctl00$body$ddlMoth",
                    "__EVENTARGUMENT": "", "ctl00$body$ddlYear": str(y), "ctl00$body$ddlMoth": str(m)}
            try:
                pages.append((y, get_html(TWTC, data)))
            except Exception as ex:
                print(f"[警告] 世貿 {y} Q{m} 失敗：{ex}")
            time.sleep(1)
        seen = set()
        for year, page in pages:
            m = re.search(r'id="body_lblcontent1">(.*?)</span>', page, re.S)
            if not m:
                continue
            for row in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.S):
                cells = re.findall(r"<td>(.*?)</td>", row, re.S)
                if len(cells) < 5:
                    continue
                hall = strip_tags(cells[4])
                if hall not in TWTC_HALLS:
                    continue  # 略過臺中會展中心
                dm = re.findall(r"(\d{1,2})/(\d{1,2})", cells[0])
                if not dm:
                    continue
                try:
                    st = datetime(year, int(dm[0][0]), int(dm[0][1]))
                    e2 = dm[-1]
                    en = datetime(year + (1 if int(e2[0]) < int(dm[0][0]) else 0), int(e2[0]), int(e2[1]), 23, 59)
                except ValueError:
                    continue
                head = cells[1].split("<br")[0]
                link = re.search(r'<a href="([^"]+)"', head)
                title = strip_tags(head)
                if not title:
                    continue
                more = re.search(r'href="(exhibition_more\.aspx[^"]+)"', cells[1])
                url = link.group(1).strip() if link and link.group(1).startswith("http") else (
                    "https://www.twtc.com.tw/" + html.unescape(more.group(1)) if more else TWTC)
                if (title, st) in seen or not self.in_window(st, en):
                    continue
                seen.add((title, st))
                v = self.venue(hall, TWTC_HALLS[hall], *area_of(TWTC_HALLS[hall]), None, None)
                self.add(id="twtc-" + hashlib.md5(f"{st:%Y%m%d}{title}".encode()).hexdigest()[:10], t=title,
                         c="market" if MARKET_RE.search(title) else "6",
                         s=[[st.strftime("%Y-%m-%dT%H:%M"), en.strftime("%Y-%m-%dT%H:%M"), v, ""]],
                         u=url, src="台北世貿／南港展覽館", unit=strip_tags(cells[2].replace("<br />", "、")),
                         desc="", hit=0, tk="")

    def official(self):
        """各場地官網。同名活動合併成多場次；已經有的活動（標題相同）就略過。"""
        have = {norm_title(e["t"]) for e in self.events}
        def get(url):
            try:
                return get_html(url)
            finally:
                time.sleep(1)
        for name, fn in venue_sources.ALL:
            try:
                items = fn(get)
            except Exception as ex:
                print(f"[警告] {name} 官網失敗：{ex}", flush=True)
                continue
            groups = {}
            for x in items:
                en = max(x["en"], x["st"])
                if not x["t"] or not self.in_window(x["st"], en) or (en - x["st"]).days > 400:
                    continue
                groups.setdefault((x["t"], x["venue"]), []).append(x)
            added = 0
            for (title, venue), xs in groups.items():
                if norm_title(title) in have:
                    continue
                have.add(norm_title(title))
                x = xs[0]
                area, dist = area_of(x["addr"])
                v = self.venue(venue, x["addr"], area or "台北市", dist, None, None)
                sess = sorted({(y["st"].strftime("%Y-%m-%dT%H:%M"), max(y["en"], y["st"]).strftime("%Y-%m-%dT%H:%M"))
                               for y in xs})
                self.add(id="v-" + hashlib.md5(f"{x['src']}{title}".encode()).hexdigest()[:10], t=title,
                         c=x.get("cat") or guess_cat(title, "6"),
                         s=[[a, b, v, x.get("price", "")] for a, b in sess], u=x["u"], src=x["src"], unit="",
                         desc="", hit=0, tk=x.get("tk", ""))
                added += 1
            print(f"  {name}：{added} 個", flush=True)

    def submissions(self):
        """Google 表單投稿：讀取回應試算表「發布到網路」的 CSV。投稿自動上架，並顯示投稿者名稱。
        試算表裡如果加一欄「下架」並填任何字，那一筆就不會出現。"""
        url = os.environ.get("SHEET_CSV_URL") or CONFIG.get("sheet_csv_url", "")
        if not url:
            print("  （尚未設定 Google 表單回應的 CSV 網址，略過）", flush=True)
            return
        req = urllib.request.Request(url, headers={"User-Agent": "taipei-events-builder"})
        raw = urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig", "ignore")
        rows = list(csv.reader(io.StringIO(raw)))
        if not rows:
            return
        head = rows[0]
        def col(*keys):
            for i, h in enumerate(head):
                if any(k.lower() in h.lower() for k in keys):
                    return i
            return None
        C = {k: col(*v) for k, v in {
            "ts": ("時間戳記", "timestamp"), "by": ("投稿者",), "title": ("活動名稱",), "start": ("開始",),
            "end": ("結束",), "venue": ("地點名稱", "場地名稱"), "addr": ("地址",), "area": ("地區", "縣市"),
            "cat": ("類型",), "tk": ("購票",), "price": ("票價",), "url": ("網址", "連結"), "org": ("主辦",),
            "desc": ("簡介", "介紹"), "off": ("下架",)}.items()}
        if C["title"] is None or C["start"] is None:
            raise ValueError("試算表找不到「活動名稱」或「開始時間」欄位，請檢查表單題目名稱")
        cats = {"音樂": "1", "戲劇": "2", "舞蹈": "2", "展覽": "6", "親子": "4", "講座": "7", "課程": "7",
                "電影": "8", "市集": "market"}
        seen = set()
        for n, r in enumerate(rows[1:], start=2):
            g = lambda k: (r[C[k]].strip() if C[k] is not None and C[k] < len(r) else "")
            title = g("title")
            if not title or g("off"):
                continue
            st, en = parse_when(g("start")), parse_when(g("end"), end=True)
            if not st:
                print(f"  [略過] 試算表第 {n} 列：開始時間看不懂（{g('start')[:30]}）", flush=True)
                continue
            if en is None:  # 沒填結束時間：有開始時刻就算兩小時，只有日期就算整天
                en = st.replace(hour=23, minute=59) if (st.hour, st.minute) == (0, 0) else st + timedelta(hours=2)
            en = max(en, st)
            if not self.in_window(st, en) or (en - st).days > 200:
                continue
            key = (norm_title(title), st.date())
            if key in seen:  # 同一活動重複投稿，只留第一筆
                continue
            seen.add(key)
            addr = g("addr")
            area, dist = area_of(addr)
            if not area:
                area = next((a for a in ("台北市", "新北市", "基隆市", "桃園市") if a[:2] in g("area")), "台北市")
            v = self.venue(g("venue")[:60] or addr[:60], addr[:80], area, dist, None, None)
            link = g("url")
            tkv = g("tk")
            tk = "free" if "免費" in tkv else ("paid" if re.search(r"購票|付費|收費", tkv) else "")
            self.add(id="sub-" + hashlib.md5(f"{g('ts')}{title}".encode()).hexdigest()[:10], t=title[:120],
                     c=next((c for k, c in cats.items() if k in g("cat")), guess_cat(title, "15")),
                     s=[[st.strftime("%Y-%m-%dT%H:%M"), en.strftime("%Y-%m-%dT%H:%M"), v, g("price")[:40]]],
                     u=link if re.match(r"https?://\S+$", link) else "", src="民眾投稿",
                     unit=g("org")[:60], by=(g("by") or "未具名")[:30],
                     desc=re.sub(r"\s+", " ", g("desc"))[:160], hit=0, tk=tk)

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

PLACES = json.load(open(os.path.join(HERE, "venues.json"), encoding="utf-8"))

def dedupe(b):
    """不同來源（或同一來源重複登錄）的同一個活動只留一筆：標題相同、第一場同一天就算重複，保留較早加入的來源。"""
    seen, out, drop = set(), [], 0
    for e in b.events:
        k = (norm_title(e["t"]), e["s"][0][0][:10])
        if k in seen:
            drop += 1
            continue
        seen.add(k)
        out.append(e)
    b.events = out
    print(f"去除重複：{drop} 筆")

def write(b):
    dedupe(b)
    norm = lambda x: (x or "").lower().replace("臺", "台").replace(" ", "")
    for v in b.venues:  # 標記每個場地屬於哪些熱門場地（網頁「場地」篩選用）
        hay = norm(v["n"] + v["a"])
        v["p"] = [i for i, p in enumerate(PLACES) if any(norm(m) in hay for m in p["match"])]
    data = {"updated": datetime.now().strftime("%Y-%m-%d %H:%M"), "places": [p["name"] for p in PLACES],
            "form_url": CONFIG.get("form_url", ""), "venues": b.venues, "events": b.events}
    with open(os.path.join(HERE, "events.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"共 {len(b.events)} 個活動、{len(b.venues)} 個場地")

def set_output(changed):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"changed={'true' if changed else 'false'}\n")

def main_full():
    b = Builder()
    for name, step in (("文化部", b.culture), ("新北市", b.ntpc), ("場地官網", b.official),
                       ("民眾投稿", b.submissions), ("活動通", b.accupass),
                       ("世貿／南港展覽館", b.twtc), ("市集", b.markets)):
        n = len(b.events)
        try:
            step()
        except Exception as ex:  # 一個來源壞掉不影響其他來源
            print(f"[警告] {name} 失敗：{ex}")
        print(f"{name}：{len(b.events) - n} 個活動", flush=True)
    if len(b.events) < 50:
        raise SystemExit("活動數量異常偏少，不輸出，保留舊資料")
    keep_previous_if_dropped(b)
    write(b)
    set_output(True)

def bucket(ev_id):
    """依 id 前綴分辨來源；文化部的 id 沒有前綴。"""
    for pre in ("ntpc-", "v-", "sub-", "acc-", "twtc-", "mkt-"):
        if ev_id.startswith(pre):
            return pre
    return "culture"

def keep_previous_if_dropped(b):
    """某個來源這次抓到的數量比線上少一半以上（對方網站暫時出錯），就沿用線上那個來源的舊資料。"""
    try:
        req = urllib.request.Request(CONFIG["site_url"].rstrip("/") + "/events.json",
                                     headers={"User-Agent": "taipei-events-builder", "Cache-Control": "no-cache"})
        live = json.load(urllib.request.urlopen(req, timeout=60))
    except Exception as ex:
        print(f"[提醒] 讀不到線上資料，略過來源數量檢查：{ex}")
        return
    old, new = {}, {}
    for e in live.get("events", []):
        old.setdefault(bucket(e["id"]), []).append(e)
    for e in b.events:
        new[bucket(e["id"])] = new.get(bucket(e["id"]), 0) + 1
    today = b.today.isoformat()
    for k, evs in old.items():
        if k == "sub-" or len(evs) < 20 or new.get(k, 0) >= len(evs) / 2:
            continue
        print(f"[警告] 來源 {k} 只抓到 {new.get(k, 0)} 個（線上有 {len(evs)} 個），沿用線上舊資料")
        b.events = [e for e in b.events if bucket(e["id"]) != k]
        for e in evs:
            sess = []
            for st, en, vi, price in e["s"]:
                if en[:10] < today:
                    continue
                v = live["venues"][vi]
                sess.append([st, en, b.venue(v["n"], v["a"], v["c"], v["d"], v.get("lat"), v.get("lng")), price])
            if sess:
                b.events.append({**e, "s": sess})

def main_submissions_only():
    site = CONFIG["site_url"].rstrip("/") + "/events.json"
    req = urllib.request.Request(site, headers={"User-Agent": "taipei-events-builder", "Cache-Control": "no-cache"})
    live = json.load(urllib.request.urlopen(req, timeout=60))
    if len(live.get("events", [])) < 50:
        raise SystemExit("線上資料異常，不更新")
    b = Builder()
    b.venues = live["venues"]
    b.vidx = {(v["n"], v["a"]): i for i, v in enumerate(b.venues)}
    old = [e for e in live["events"] if e["id"].startswith("sub-")]
    b.events = [e for e in live["events"] if not e["id"].startswith("sub-")]
    b.submissions()
    new = [e for e in b.events if e["id"].startswith("sub-")]
    strip = lambda es: sorted(json.dumps({k: v for k, v in e.items()}, ensure_ascii=False, sort_keys=True) for e in es)
    if strip(old) == strip(new) and live.get("form_url", "") == CONFIG.get("form_url", ""):
        print(f"投稿沒有變動（{len(new)} 筆），不需要重新部署")
        set_output(False)
        return
    print(f"投稿：{len(old)} → {len(new)} 筆")
    write(b)
    set_output(True)

if __name__ == "__main__":
    if "--submissions-only" in sys.argv:
        main_submissions_only()
    else:
        main_full()
