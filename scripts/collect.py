"""提取三个豆瓣电影公开条目的字段；读取原站摘要，默认用固定版本 HTML 补充简介与短评。"""
import argparse
import json
import re
import subprocess
import time
from datetime import date
from pathlib import Path
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ("https://raw.githubusercontent.com/aaamqrx/doban-data/"
           "4592522246ef7faa3a97412fab21da764ffe77e8/html_cache/")
PAGES = {"1291543": "action/1291543_功夫.html",
         "1307914": "crime/1307914_无间道.html",
         "1418019": "costume/1418019_大闹天宫.html"}


def clean(text):
    return " ".join(text.split())


def public_metadata(subject):
    url = f"https://movie.douban.com/j/subject_abstract?subject_id={subject}"
    # curl 默认不跟随跳转；显式核对状态，验证页不会被当成数据。
    result = subprocess.run(["curl", "--silent", "--show-error", "--max-time", "25",
                             "--write-out", "\\n%{http_code}", url], capture_output=True, check=True)
    payload, status = result.stdout.rsplit(b"\n", 1)
    if status != b"200":
        raise ValueError(f"HTTP {status.decode()}，停止读取 {url}")
    item = json.loads(payload)["subject"]
    if str(item["id"]) != subject or item["subtype"] != "Movie":
        raise ValueError("摘要接口条目身份不匹配")
    return url, item


def extract(html, subject, fetched_url):
    page = BeautifulSoup(html, "html.parser")
    origin = f"https://movie.douban.com/subject/{subject}/"
    identity = page.find("meta", property="og:url")
    if identity is None or identity.get("content", "").rstrip("/") != origin.rstrip("/"):
        raise ValueError(f"{subject} 页面身份校验失败")

    def texts(selector):
        return list(dict.fromkeys(clean(node.get_text(" ", strip=True))
                                  for node in page.select(selector)))

    year = re.search(r"\d{4}", texts("h1 .year")[0])
    summary = texts('[property="v:summary"]')[0]
    comments = []
    for item in page.select("#hot-comments .comment-item[data-cid]"):
        body = item.select_one(".short")
        if body and body.get_text(strip=True):
            line = clean(body.get_text(strip=True))
            comments.append({"source_id": int(item["data-cid"]),
                             "excerpt": line[:30] + ("…" if len(line) > 30 else ""),
                             "fetched_url": fetched_url})
        if len(comments) == 2:
            break
    row = dict(id=int(subject), title=clean(page.title.get_text().split("(豆瓣)")[0]),
               year=int(year.group()), directors=" / ".join(texts('[rel="v:directedBy"]')),
               tags=texts('[property="v:genre"]'), synopsis=summary[:80] + ("…" if len(summary) > 80 else ""),
               source_score=float(texts('[property="v:average"]')[0]), source_url=origin,
               fetched_url=fetched_url, retrieved_on=date.today().isoformat(), comments=comments)
    if not all(row.values()) or not 0 < row["source_score"] <= 10:
        raise ValueError(f"{subject} 缺少必填字段或评分无效")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="尝试从豆瓣原站读取")
    parser.add_argument("--output", type=Path, default=ROOT / "data/movies.json")
    args = parser.parse_args()
    rows = []
    for subject, filename in PAGES.items():
        url = (f"https://movie.douban.com/subject/{subject}/" if args.live
               else ARCHIVE + quote(filename))
        response = requests.get(url, timeout=25, allow_redirects=False)
        if response.status_code != 200:
            raise SystemExit(f"HTTP {response.status_code}，停止读取 {url}")
        row = extract(response.content.decode("utf-8"), subject, url)
        meta_url, meta = public_metadata(subject)
        if row["title"] not in meta["title"]:
            raise ValueError(f"{subject} 摘要与详情页片名不一致")
        row.update(year=int(meta["release_year"]), directors=" / ".join(meta["directors"]),
                   tags=list(dict.fromkeys(meta["types"])), source_score=float(meta["rate"]),
                   metadata_url=meta_url)
        if not row["tags"] or not row["directors"] or not 0 <= row["source_score"] <= 10:
            raise ValueError(f"{subject} 摘要字段不完整")
        featured = clean((meta.get("short_comment") or {}).get("content", ""))
        for comment in row["comments"]:
            if featured.startswith(comment["excerpt"].removesuffix("…")):
                comment["fetched_url"] = meta_url
        rows.append(row)
        time.sleep(1)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(row["id"], row["title"], row["year"], row["directors"], row["tags"],
              row["source_score"], len(row["comments"]))


if __name__ == "__main__":
    main()
