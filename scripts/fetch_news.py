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
#    lang: "vi" hoặc "en"   topic: "tech" (công nghệ) hoặc "econ" (kinh tế)
#    src: tên báo hiện trên trang (phải khớp bảng SRC trong index.html để có
#    huy hiệu màu; tên mới vẫn chạy, chỉ hiện huy hiệu xám)
# ---------------------------------------------------------------------------
FEEDS = [
    ("vi", "tech", "VnExpress Số hóa", "https://vnexpress.net/rss/so-hoa.rss"),
    ("vi", "tech", "Tuổi Trẻ Nhịp sống số", "https://tuoitre.vn/rss/nhip-song-so.rss"),
    ("vi", "econ", "Tuổi Trẻ Kinh doanh", "https://tuoitre.vn/rss/kinh-doanh.rss"),
    ("vi", "econ", "CafeF Chứng khoán", "https://cafef.vn/thi-truong-chung-khoan.rss"),
    ("en", "tech", "TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("en", "tech", "MIT Technology Review", "https://www.technologyreview.com/feed/"),
    ("en", "econ", "NPR Business", "https://feeds.npr.org/1006/rss.xml"),
    # Có thể thử thêm (máy của Claude không đọc được, máy GitHub thường được):
    # ("en", "tech", "The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    # ("en", "econ", "BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    # ("vi", "econ", "VnExpress Kinh doanh", "https://vnexpress.net/rss/kinh-doanh.rss"),
]

MAX_PER_FEED = 15          # số tin tối đa mỗi báo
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
    oldest = now - timedelta(days=MAX_AGE_DAYS)
    items, seen, failed = [], set(), []

    for i, (lang, topic, src, url) in enumerate(FEEDS):
        try:
            data = (Path(args.offline) / f"{i}.xml").read_bytes() if args.offline else download(url)
            rows = parse_feed(data)
        except Exception as e:  # một báo lỗi thì bỏ qua báo đó, các báo khác vẫn chạy
            failed.append(f"{src}: {type(e).__name__}: {e}")
            continue
        kept = 0
        for title, link, date, img, desc in sorted(rows, key=lambda r: r[2] or oldest, reverse=True):
            if kept >= MAX_PER_FEED:
                break
            if not title or not link.startswith("https://") or link in seen:
                continue
            if date is None or date < oldest or date > now + timedelta(hours=2):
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
    data = {"updated": now.replace(microsecond=0).isoformat(), "items": items}
    if args.dry_run:
        print(json.dumps(data, ensure_ascii=False, indent=1)[:3000])
        return
    Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"Đã ghi {len(items)} tin vào {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
