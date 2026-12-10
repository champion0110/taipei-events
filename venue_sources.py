"""各場地官網的活動抓取。

每個函式回傳一串 dict：
  t 標題、st/en 開始結束（datetime）、venue 場地名稱、addr 地址、u 網址、
  cat 類型代碼（可省略，交給標題判斷）、tk 購票（free/paid/""）、price 票價文字、src 來源名稱

官網改版時，對應的函式可能抓不到東西；build_data.py 會個別捕捉錯誤，不影響其他來源。
"""
import html, re, urllib.parse
from datetime import datetime, timedelta

ALLDAY = (0, 0, 23, 59)


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def day(y, m, d, end=False):
    return datetime(int(y), int(m), int(d), 23 if end else 0, 59 if end else 0)


def huashan(get):
    url = "https://www.huashan1914.com/exhibition"
    page = get(url)
    out = []
    for card in re.findall(r'<article class="exhi-card">(.*?)</article>', page, re.S):
        href = re.search(r'href="(/exhibition/[^"]+)"', card)
        title = re.search(r'alt="([^"]*)"', card)
        when = re.search(r"<time>(.*?)</time>", card, re.S)
        hall = re.search(r'exhi-card__content-venue-text">(.*?)</span>', card, re.S)
        if not (href and title and when):
            continue
        d = re.findall(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", when.group(1))
        if not d:
            continue
        out.append({"t": text(title.group(1)), "st": day(*d[0]), "en": day(*d[-1], end=True),
                    "venue": "華山1914文化創意產業園區" + (" " + text(hall.group(1)) if hall else ""),
                    "addr": "臺北市中正區八德路一段1號",
                    "u": "https://www.huashan1914.com" + urllib.parse.quote(html.unescape(href.group(1))),
                    "src": "華山1914官網"})
    return out


def songshan(get):
    page = get("https://www.songshanculturalpark.org/exhibition")
    out, seen = [], set()
    for href, title, when in re.findall(
            r'<a href="(/exhibition/activity/[^"]+)">\s*<img[^>]*>\s*<p class="title">(.*?)</p>\s*'
            r'<p class="date[^"]*">(.*?)</p>', page, re.S):
        d = re.findall(r"(\d{4})-(\d{1,2})-(\d{1,2})", when)
        t = text(title)
        if not d or href in seen or "展演攻略" in t:
            continue
        seen.add(href)
        out.append({"t": t, "st": day(*d[0]), "en": day(*d[-1], end=True),
                    "venue": "松山文創園區", "addr": "臺北市信義區光復南路133號",
                    "u": "https://www.songshanculturalpark.org" + href, "src": "松山文創園區官網"})
    return out


def tmc(get):
    page = get("https://tmc.taipei/")
    sec = page[page.find('class="event-section"'):]
    out = []
    for href, body in re.findall(r'<a href="(https://www\.tmc\.taipei/[^"]+)" class="c-card-clip-wrap"[^>]*>(.*?)</a>',
                                 sec, re.S):
        title = re.search(r'c-card-clip__title">(.*?)</h3>', body, re.S)
        tag = re.search(r'c-tag[^"]*">(.*?)</span>', body, re.S)
        when = re.findall(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", body)
        loc = re.search(r'class="location">(.*?)</span>', body, re.S)
        if not (title and when):
            continue
        t = text(title.group(1))
        out.append({"t": t, "st": day(*when[0]), "en": day(*when[-1], end=True),
                    "venue": "臺北流行音樂中心" + (" " + text(loc.group(1)) if loc else ""),
                    "addr": "臺北市南港區市民大道八段99號", "u": href, "src": "臺北流行音樂中心官網",
                    "cat": "17" if tag and "演唱" in tag.group(1) else None})
    return out


def arena(get):
    base = "https://www.arena.taipei/"
    page = get(base)
    out = []
    for href, title in re.findall(r'<a href="(News_Content\.aspx\?[^"]+)"\s+class="div" title="([^"]+)"', page):
        title = html.unescape(title)
        m = re.match(r"(\d{4})/(\d{1,2})/(\d{1,2})(.*?)《(.+)》", title)
        if not m:
            continue
        y, rest = int(m.group(1)), m.group(1) + "/" + m.group(2) + "/" + m.group(3) + m.group(4)
        dates = re.findall(r"(?:(\d{4})/)?(\d{1,2})/(\d{1,2})", rest)
        u = base + html.unescape(href)
        for yy, mm, dd in dates:
            yy = int(yy) if yy else (y + 1 if int(mm) < int(m.group(2)) else y)
            out.append({"t": m.group(5).strip(), "st": day(yy, mm, dd), "en": day(yy, mm, dd, end=True),
                        "venue": "臺北小巨蛋", "addr": "臺北市松山區南京東路四段2號", "u": u,
                        "src": "臺北小巨蛋官網", "tk": "paid", "cat": "17" if "演唱會" in title else None})
    return out


def ticc(get):
    base = "https://www.ticc.com.tw/wSite/"
    page = get(base + "mp?mp=1")
    out = []
    for href, title, when in re.findall(
            r'<div class="info_card">\s*<a href="([^"]+)">\s*<h3 class="title">(.*?)</h3>.*?<time>(.*?)</time>',
            page, re.S):
        d = re.findall(r"(\d{4})/(\d{1,2})/(\d{1,2})", when)
        if not d:
            continue
        out.append({"t": text(title), "st": day(*d[0]), "en": day(*d[-1], end=True),
                    "venue": "臺北國際會議中心（TICC）", "addr": "臺北市信義區信義路五段1號",
                    "u": base + html.unescape(href), "src": "TICC官網"})
    return out


def legacy(get):
    base = "https://www.legacy.com.tw"
    page = get(base + "/page/topic")
    halls = {"taipei": ("Legacy Taipei（華山中5A館）", "臺北市中正區八德路一段1號"),
             "great": ("Legacy TERA（臺北流行音樂中心）", "臺北市南港區市民大道八段99號")}
    out = []
    for li in re.findall(r"<li>(.*?)</li>", page, re.S):
        m = re.search(r'program_list_date"><a href="(/article/page/([a-z_]+)/\d+)">(\d{4})-(\d{2})-(\d{2})', li)
        t = re.search(r'program_list_text"[^>]*><a [^>]*>(.*?)</a>', li, re.S)
        if not (m and t) or m.group(2) not in halls:
            continue
        name, addr = halls[m.group(2)]
        out.append({"t": text(t.group(1)), "st": day(*m.group(3, 4, 5)), "en": day(*m.group(3, 4, 5), end=True),
                    "venue": name, "addr": addr, "u": base + m.group(1), "src": "Legacy官網", "tk": "paid",
                    "cat": "1"})
    return out


def zepp(get):
    page = get("https://www.zepp.co.jp/hall/newtaipei/schedule/")
    out = []
    for href, body in re.findall(r'<a class="sch-content[^"]*" href="([^"]+)">(.*?)</a>', page, re.S):
        y = re.search(r'date__year">(\d{4})', body)
        md = re.search(r'date__month">(\d{1,2})\.(\d{1,2})', body)
        title = re.search(r'text__ttl">(.*?)</h3>', body, re.S)
        performer = re.search(r'text__performer">(.*?)</h2>', body, re.S)
        start = re.search(r'date__start">(\d{1,2}):(\d{2})', body)
        if not (y and md and (title or performer)):
            continue
        st = datetime(int(y.group(1)), int(md.group(1)), int(md.group(2)),
                      int(start.group(1)) if start else 0, int(start.group(2)) if start else 0)
        en = st + timedelta(hours=2) if start else st.replace(hour=23, minute=59)
        out.append({"t": text(title.group(1) if title else performer.group(1)), "st": st, "en": en,
                    "venue": "Zepp New Taipei（宏匯廣場8樓）", "addr": "新北市新莊區新北大道四段3號",
                    "u": html.unescape(href), "src": "Zepp官網", "tk": "paid", "cat": "17"})
    return out


def expopark(get):
    base = "https://www.expopark.taipei/"
    page = get(base)
    out = []
    for href, body in re.findall(r'<div class="event-list"[^>]*>.*?<a\s+href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        title = re.search(r'figcaption"><span>(.*?)</span>(?:<b>(.*?)</b>)?', body, re.S)
        when = re.findall(r"(\d{2,3})-(\d{1,2})-(\d{1,2})", body)
        loc = re.search(r'info_list_location">(.*?)</i>', body, re.S)
        if not (title and when):
            continue
        y = lambda r: int(r) + 1911  # 民國年
        kind = text(title.group(2) or "")
        out.append({"t": text(title.group(1)),
                    "st": day(y(when[0][0]), when[0][1], when[0][2]),
                    "en": day(y(when[-1][0]), when[-1][1], when[-1][2], end=True),
                    "venue": "花博公園" + (" " + text(loc.group(1)) if loc else ""), "addr": "臺北市中山區玉門街1號",
                    "u": base + html.unescape(href), "src": "花博公園官網",
                    "tk": "free" if "ticket_free" in body or "自由入場" in body else "",
                    "price": "自由入場" if "自由入場" in body else "",
                    "cat": "market" if "市集" in kind or "市集" in title.group(1) else None})
    return out


# iNDIEVOX：獨立音樂與 Live House 售票平台。列表只有日期，場地、時間、票價寫在節目介紹的文字裡，
# 只收能確認在大台北的場次。
TAIPEI_LIVEHOUSES = ["the wall", "這牆", "河岸留言", "女巫店", "revolver", "pipe", "corner house", "海邊的卡夫卡",
                     "月見ル君想フ", "legacy", "凝聚力", "a room", "sappho", "也門", "台北流行音樂中心", "臺北流行音樂中心",
                     "zepp new taipei", "華山", "松山文創", "三創", "小巨蛋", "大巨蛋"]
CITY_RE = re.compile(r"(臺北|台北|新北|基隆|桃園)(市)?")
OTHER_CITY_RE = re.compile(r"台中|臺中|taichung|高雄|kaohsiung|台南|臺南|tainan|新竹|苗栗|彰化|南投|雲林|嘉義|屏東|宜蘭|花蓮|台東|臺東|澎湖|金門|馬祖")


def indievox(get):
    page = get("https://www.indievox.com/activity/list")
    out = []
    for href, alt, when in re.findall(
            r'<a href="(https://www\.indievox\.com/activity/detail/[A-Za-z0-9_]+)">.*?alt="([^"]*)".*?'
            r'<div class="date">(.*?)</div>', page, re.S):
        dates = re.findall(r"(\d{4})/(\d{1,2})/(\d{1,2})", when)
        if not dates:
            continue
        try:
            detail = get(href)
        except Exception:
            continue
        body = detail[detail.find("節目介紹"):detail.find("end: 節目介紹")] or detail
        t = html.unescape(re.sub(r"[ \t\xa0]+", " ", re.sub(r"<br ?/?>|</p>|</li>|</span>", "\n", body)))
        t = re.sub(r"<[^>]+>", "", t)
        lines = [x.strip() for x in t.split("\n") if x.strip()]
        title = text(alt)
        # 場地：「地點｜名稱（地址）」
        venue, addr = "", ""
        for ln in lines:
            m = re.search(r"(?:演出)?(?:地點|場地)\s*[｜|:：]\s*(.+)", ln)
            if m:
                v = m.group(1).strip()
                a = re.search(r"[（(]\s*(.+?)\s*[)）]", v)
                venue = re.sub(r"\s*[（(].*$", "", v)[:60]
                if a:
                    addr = a.group(1)
                if addr or venue:
                    break
        hay = (addr + venue).lower()
        if OTHER_CITY_RE.search(hay) or OTHER_CITY_RE.search(re.sub(r".*[-－—–]\s*", "", title)[:8]):
            continue  # 台中、高雄等外縣市場次
        if CITY_RE.search(addr):
            pass
        elif any(k in hay for k in TAIPEI_LIVEHOUSES) or (not venue and CITY_RE.search(title)):
            addr = addr or "台北市"
        else:
            continue  # 判斷不出在大台北，不收
        # 日期：單日用列表日期；巡演（日期區間）要在介紹裡找到台北場的日期
        if len(dates) == 1 or dates[0] == dates[-1]:
            y, mo, d = dates[0]
        else:
            m = None
            for ln in lines:
                if CITY_RE.search(ln):
                    m = re.search(r"(\d{1,2})[./月](\d{1,2})", ln)
                    if m:
                        break
            if not m:
                continue
            mo, d = m.group(1), m.group(2)
            y = dates[0][0] if int(mo) >= int(dates[0][1]) else dates[-1][0]
        hh = mm = None
        for ln in lines:
            if re.search(r"時間", ln):
                m = re.search(r"(\d{1,2})[:：](\d{2})\s*(?:開演|演出|開始)", ln) or re.search(r"(\d{1,2})[:：](\d{2})", ln)
                if m:
                    hh, mm = int(m.group(1)), int(m.group(2))
                    break
        try:
            st = datetime(int(y), int(mo), int(d), hh or 0, mm or 0)
        except ValueError:
            continue
        en = st + timedelta(hours=2) if hh is not None else st.replace(hour=23, minute=59)
        price = next((re.sub(r"^.*?票價\s*[｜|:：]\s*", "", ln)[:40] for ln in lines if "票價" in ln), "")
        free = bool(re.search(r"免費|自由入場", price))
        out.append({"t": title, "st": st, "en": en, "venue": venue or "（見活動頁）", "addr": addr, "u": href,
                    "src": "iNDIEVOX", "tk": "free" if free else "paid", "price": price, "cat": "1"})
    return out


ALL = [("華山1914", huashan), ("松山文創園區", songshan), ("臺北流行音樂中心", tmc), ("臺北小巨蛋", arena),
       ("TICC", ticc), ("Legacy", legacy), ("Zepp New Taipei", zepp), ("花博公園", expopark), ("iNDIEVOX", indievox)]
