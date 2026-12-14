#!/usr/bin/env python3
"""Lấy tin từ các nguồn RSS và ghi ra news.json cho trang Bản tin.

Chỉ dùng thư viện có sẵn của Python 3 (không cần cài gì thêm).

Chạy thử trên máy:
    python3 scripts/fetch_news.py            # lấy tin thật, ghi news.json
    python3 scripts/fetch_news.py --dry-run  # chỉ in ra, không ghi tệp

Muốn thêm hay bớt báo: sửa danh sách FEEDS ngay bên dưới.
"""
import argparse
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. DANH SÁCH NGUỒN TIN
#    lang: "vi" hoặc "en"
#    topic: "tech" công nghệ, "ai", "econ" kinh tế, "stock" chứng khoán,
#           "sci" khoa học, "mind" tâm lý, "philo" triết học và suy ngẫm
#    src: tên báo hiện trên trang (khớp bảng SRC trong index.html để có
#    huy hiệu màu; tên mới vẫn chạy, chỉ hiện huy hiệu xám)
#    Phần thứ năm (không bắt buộc): (số ngày tối đa, số tin tối đa) cho báo
#    ra bài thưa như tạp chí. Báo nào lỗi thì tự bỏ qua, không hỏng cả trang.
# ---------------------------------------------------------------------------
SLOW = (21, 5)      # tạp chí ra bài thưa: lấy bài trong 3 tuần, tối đa 5 bài
FEEDS = [
    # Tiếng Việt
    ("vi", "tech", "VnExpress Số hóa", "https://vnexpress.net/rss/so-hoa.rss"),
    ("vi", "tech", "Tuổi Trẻ Nhịp sống số", "https://tuoitre.vn/rss/nhip-song-so.rss"),
    ("vi", "econ", "VnExpress Kinh doanh", "https://vnexpress.net/rss/kinh-doanh.rss"),
    ("vi", "econ", "Tuổi Trẻ Kinh doanh", "https://tuoitre.vn/rss/kinh-doanh.rss"),
    ("vi", "econ", "VnEconomy", "https://vneconomy.vn/tin-moi.rss"),
    ("vi", "stock", "CafeF Chứng khoán", "https://cafef.vn/thi-truong-chung-khoan.rss"),
    ("vi", "sci", "VnExpress Khoa học", "https://vnexpress.net/rss/khoa-hoc.rss"),
    ("vi", "sci", "Tuổi Trẻ Khoa học", "https://tuoitre.vn/rss/khoa-hoc.rss"),
    # Tiếng Anh
    ("en", "ai", "TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("en", "tech", "MIT Technology Review", "https://www.technologyreview.com/feed/"),
    ("en", "tech", "The Verge", "https://www.theverge.com/rss/index.xml"),
    ("en", "tech", "Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
    ("en", "econ", "NPR Business", "https://feeds.npr.org/1006/rss.xml"),
    ("en", "sci", "ScienceDaily", "https://www.sciencedaily.com/rss/top/science.xml"),
    ("en", "sci", "Quanta Magazine", "https://www.quantamagazine.org/feed/", (14, 8)),
    ("en", "mind", "PsyPost", "https://www.psypost.org/feed/"),
    ("en", "mind", "Greater Good", "https://greatergood.berkeley.edu/site/rss/articles", SLOW),
    ("en", "mind", "Psyche", "https://psyche.co/feed", SLOW),
    ("en", "philo", "Aeon", "https://aeon.co/feed.rss", SLOW),
    ("en", "philo", "The Marginalian", "https://www.themarginalian.org/feed/", SLOW),
]

MAX_PER_FEED = 12          # số tin tối đa mỗi báo
MAX_AGE_DAYS = 4           # bỏ tin cũ hơn số ngày này
VN_TZ = timezone(timedelta(hours=7))

# Tin có các cụm từ này trong tiêu đề sẽ bị bỏ (bài quảng cáo, PR...).
SKIP_WORDS = ["Phở Đệ Nhất", "Ngày của Phở"]

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "media": "http://search.yahoo.com/mrss/",
    "content": "http://purl.org/rss/1.0/modules/content/",
}
IMG_IN_HTML = re.compile(r'<img[^>]+src=["\'](https://[^"\']+)["\']', re.I)
TAGS = re.compile(r"<[^>]+>")


def clean(text):
    """Bỏ thẻ HTML, giải mã &amp; ..., gộp khoảng trắng."""
    text = html.unescape(TAGS.sub(" ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def parse_date(text):
    text = (text or "").strip()
    if not text:
        return None
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            d = parse(text.replace("Z", "+00:00") if parse is datetime.fromisoformat else text)
            return d if d.tzinfo else d.replace(tzinfo=VN_TZ)
        except (TypeError, ValueError, IndexError):
            pass
    for fmt in ("%m/%d/%Y %I:%M:%S %p",):  # kiểu ngày của Tuổi Trẻ
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=VN_TZ)
        except ValueError:
            pass
    return None


def first_image(node):
    """Tìm ảnh của bài: media:content, media:thumbnail, enclosure, rồi ảnh trong mô tả."""
    for tag in ("media:content", "media:thumbnail"):
        for m in node.findall(tag, NS):
            url = m.get("url", "")
            if url.startswith("https://") and m.get("medium", "image") == "image":
                return url
    for enc in node.findall("enclosure"):
        if enc.get("type", "").startswith("image/") and enc.get("url", "").startswith("https://"):
            return enc.get("url")
    for tag in ("description", "content:encoded", "atom:summary", "atom:content"):
        el = node.find(tag, NS)
        if el is not None and el.text:
            m = IMG_IN_HTML.search(el.text)
            if m:
                return html.unescape(m.group(1))
    return None


def short(text, limit=320):
    """Đoạn mở đầu của bài: bỏ HTML, cắt gọn ở chỗ hết câu hoặc hết từ."""
    text = clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > limit // 2 else cut[:cut.rfind(" ")] + "…"


def parse_feed(xml_bytes):
    """Trả về danh sách (title, link, date, img, desc) từ RSS 2.0 hoặc Atom."""
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.iter("item"):  # RSS 2.0
        out.append((clean(it.findtext("title")), (it.findtext("link") or "").strip(),
                    parse_date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")),
                    first_image(it), short(it.findtext("description"))))
    for it in root.iter("{http://www.w3.org/2005/Atom}entry"):  # Atom
        link = ""
        for l in it.findall("atom:link", NS):
            if l.get("rel", "alternate") == "alternate":
                link = l.get("href", "")
                break
        out.append((clean(it.findtext("atom:title", "", NS)), link,
                    parse_date(it.findtext("atom:published", "", NS) or it.findtext("atom:updated", "", NS)),
                    first_image(it), short(it.findtext("atom:summary", "", NS))))
    return out


STOP = set("""the a an of to in on for and or is are was be with by at from as that this it its
new how why what says after over into about will can has have more than up out not your you
và của là có cho các những được trong với một này đã khi người từ đến không theo tại về như để
ra sẽ thì đang năm ngày nhiều hơn vào trên sau lại cũng""".split())
WORD = re.compile(r"[\w']+", re.U)


def words_of(title):
    return {w for w in WORD.findall(title.lower()) if len(w) > 1 and w not in STOP}


def merge_same_story(items):
    """Gộp các tin trùng (cùng một chuyện, khác báo). Tin chính là tin có ảnh,
    các báo còn lại ghi vào trường "also" để trang hiện "+N báo"."""
    groups = []                                   # mỗi nhóm: [bộ từ, các tin]
    for it in items:
        ws = words_of(it["title"])
        for g in groups:
            first = g[1][0]
            if first["lang"] != it["lang"] or len(ws) < 4 or any(x["src"] == it["src"] for x in g[1]):
                continue
            same = ws & g[0]
            if len(same) >= 4 and len(same) / len(ws | g[0]) >= 0.45:
                g[1].append(it)
                break
        else:
            groups.append([ws, [it]])
    out = []
    for _, group in groups:
        main = next((x for x in group if x.get("img") and x.get("desc")), None) or \
            next((x for x in group if x.get("img")), group[0])
        main = dict(main)
        others = [x for x in group if x["link"] != main["link"]]
        if others:
            main["date"] = max(x["date"] for x in group)
            if not main.get("desc"):
                main["desc"] = next((x["desc"] for x in others if x.get("desc")), None) or ""
                if not main["desc"]:
                    del main["desc"]
            main["also"] = [{"src": x["src"], "title": x["title"], "link": x["link"]} for x in others]
        out.append(main)
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ban-tin RSS reader)"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "news.json"))
    ap.add_argument("--dry-run", action="store_true", help="chỉ in ra, không ghi tệp")
    ap.add_argument("--offline", help="đọc RSS từ thư mục này thay vì tải mạng (để thử)")
    args = ap.parse_args()

    now = datetime.now(VN_TZ)
    oldest = now - timedelta(days=60)   # chỉ để xếp tin thiếu ngày
    items, seen, failed = [], set(), []

    for i, (lang, topic, src, url, *opt) in enumerate(FEEDS):
        age, cap = opt[0] if opt else (MAX_AGE_DAYS, MAX_PER_FEED)
        too_old = now - timedelta(days=age)
        try:
            data = (Path(args.offline) / f"{i}.xml").read_bytes() if args.offline else download(url)
            rows = parse_feed(data)
        except Exception as e:  # một báo lỗi thì bỏ qua báo đó, các báo khác vẫn chạy
            failed.append(f"{src}: {type(e).__name__}: {e}")
            continue
        kept = 0
        for title, link, date, img, desc in sorted(rows, key=lambda r: r[2] or oldest, reverse=True):
            if kept >= cap:
                break
            if not title or not link.startswith("https://") or link in seen:
                continue
            if date is None or date < too_old or date > now + timedelta(hours=2):
                continue
            if any(w.lower() in title.lower() for w in SKIP_WORDS):
                continue
            seen.add(link)
            item = {"lang": lang, "topic": topic, "src": src, "title": title[:300],
                    "link": link, "date": date.astimezone(VN_TZ).isoformat()}
            if img:
                item["img"] = img
            if desc and desc != title:
                item["desc"] = desc
            items.append(item)
            kept += 1
        print(f"{src}: {kept} tin", file=sys.stderr)

    for f in failed:
        print("LỖI " + f, file=sys.stderr)
    if not items:
        sys.exit("Không lấy được tin nào, giữ nguyên news.json cũ.")

    items.sort(key=lambda x: x["date"], reverse=True)
    items = merge_same_story(items)
    data = {"updated": now.replace(microsecond=0).isoformat(), "items": items}
    if args.dry_run:
        print(json.dumps(data, ensure_ascii=False, indent=1)[:3000])
        return
    Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"Đã ghi {len(items)} tin vào {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
