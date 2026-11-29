"""Mirror public github.day editions into Markdown."""
import html
import re
from datetime import date, datetime, timedelta, timezone
from os import environ
from pathlib import Path
from subprocess import check_output

from bs4 import BeautifulSoup

SITE = "https://github.day"
ARCHIVE = Path("archive")
LABELS = {
    "zh": ("GitHub 热门", "增长最快", "新收录亮点"),
    "en": ("GitHub Trending", "Fastest growing", "New listing highlights"),
}


def page(path):
    data = check_output(["curl", "--fail", "--silent", "--show-error", "--retry", "3",
                         "--max-time", "45", SITE + path])
    return BeautifulSoup(data, "html.parser", from_encoding="utf-8")


def plain(text):
    # Source prose stays plain text even if it contains HTML or Markdown.
    return re.sub(r"([\\\x60*_\[\]#|~])", r"\\\1", html.escape(text, quote=False))


def report(day, lang):
    zh = lang == "zh"
    prefix = "/zh" if zh else ""
    path = f"{prefix}/daily/{day}"
    doc = page(path)
    article = doc.select_one("article")
    canonical = doc.select_one('link[rel="canonical"]')
    if not article or not canonical or canonical.get("href") != SITE + path:
        raise ValueError(f"Missing dated report at {path}")

    editorial_title = "当日解读" if zh else "Today’s edition"
    heading = article.find("h2", string=editorial_title)
    if heading:
        paragraphs = [p.get_text(" ", strip=True) for p in heading.parent.select("p")]
    else:
        heading_text = article.select_one("header h1 + div")
        paragraphs = [heading_text.get_text(" ", strip=True)] if heading_text else []
        editorial_title = "当日摘要" if zh else "Daily summary"
    if not any(paragraphs):
        raise ValueError(f"Missing editorial and summary at {path}")
    title = "每日热门" if zh else "Daily digest"
    text = [f"## {day} · {title}", f"[{'当期原文' if zh else 'Source edition'}]({SITE}{path})",
            f"### {editorial_title}", *map(plain, paragraphs)]
    signatures = []
    metrics = ("当期 Star", "实测单日新增 Star", "收录时页面所列 Star") if zh else (
        "Trending period stars", "Measured daily star gain", "Stars shown in the edition")
    for index, label in enumerate(LABELS[lang]):
        heading = article.find("h2", string=label)
        card = heading.find_parent(attrs={"data-slot": "card"}) if heading else None
        if not card:
            raise ValueError(f"Missing section {label} at {path}")
        rows = card.select("ol > li")[:10]
        text.append(f"### {label}")
        if not rows:
            if card.find("ol") or not card.get_text(" ", strip=True):
                raise ValueError(f"Unexpected empty list in {label}")
            empty = card.select_one('[data-slot="card-content"]') or heading.parent.find_next_sibling()
            if not empty or not empty.get_text(strip=True):
                raise ValueError(f"Missing empty-state message in {label}")
            text.append(plain(empty.get_text(" ", strip=True)))
            signatures.append([])
            continue
        table = [f"| # | {'项目' if zh else 'Project'} | {metrics[index]} | GitHub |",
                 "| ---: | --- | ---: | --- |"]
        signature = []
        for rank, row in enumerate(rows, 1):
            name = row.select_one("h3[title]")["title"]
            href = row.select_one("h3 a[href]")["href"]
            if not re.fullmatch(r"[\w.-]+/[\w.-]+", name, re.ASCII) or not re.fullmatch(
                    prefix + r"/resources/[\w.%-]+", href):
                raise ValueError(f"Unexpected repository link in {label}")
            metric = row.select_one("span[title]" if index < 2 else "span[aria-label$=' Stars']")
            value = metric.get_text(strip=True) if metric else "—"
            if value != "—" and not re.fullmatch(r"[+\-−]?[\d,]+", value):
                raise ValueError(f"Unexpected star count for {name}")
            signature.append((name, value))
            table.append(f"| {rank} | [{plain(name)}]({SITE}{href}) | {value} | "
                         f"[{'原仓库' if zh else 'Repository'}](https://github.com/{name}) |")
        if len({name.lower() for name, _ in signature}) != len(rows):
            raise ValueError(f"Duplicate repository in {label}")
        signatures.append(signature)
        text.append("\n".join(table))
    return "\n\n".join(text) + "\n", signatures


def main():
    latest_link = page("/zh/daily").select_one('h2 a[href^="/zh/daily/"]')
    latest = date.fromisoformat(latest_link["href"].removeprefix("/zh/daily/"))
    # At 01 UTC the new UTC day is still accumulating observations.
    day = min(latest, datetime.now(timezone.utc).date() - timedelta(days=1)) \
        if environ.get("GITHUB_EVENT_NAME") == "schedule" else latest
    zh, zh_rows = report(day, "zh")
    en, en_rows = report(day, "en")
    if zh_rows != en_rows or not any(zh_rows):
        raise ValueError(f"Check the public rankings for {day} before publishing")

    archive = ARCHIVE / f"{day:%Y/%m}/{day}.md"
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text(f"# 每日 GitHub 热门中文解读\n\n{zh}\n---\n\n{en}", encoding="utf-8")
    if any(p.stem > day.isoformat() for p in ARCHIVE.glob("*/*/*.md")):
        return
    intro_zh = ("[开源序（github.day）](https://github.day/zh) 每日独立整理 GitHub 热门项目、"
                "实测 Star 增长和新收录项目。")
    intro_en = ("[github.day](https://github.day/zh) independently publishes daily GitHub "
                "trending projects, measured star gains and new catalog entries.")
    Path("README.md").write_text(
        f"# 每日 GitHub 热门中文解读\n\n{intro_zh}\n\n[English](README.en.md) · "
        f"[本期存档]({archive}) · [历史归档](archive/)\n\n{zh}", encoding="utf-8")
    Path("README.en.md").write_text(
        f"# Daily GitHub Trends\n\n{intro_en}\n\n[简体中文](README.md) · "
        f"[Permalink]({archive}) · [Archive](archive/)\n\n{en}", encoding="utf-8")
    print(f"{day}: {', '.join(str(len(rows)) for rows in zh_rows)} projects by section")


if __name__ == "__main__":
    main()
