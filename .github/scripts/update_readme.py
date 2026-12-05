#!/usr/bin/env python3
"""Scan image folders in the repository and update the README gallery block."""

from __future__ import annotations

import argparse
import html
import struct
import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

START_MARKER = "<!-- GALLERY:START -->"
END_MARKER = "<!-- GALLERY:END -->"

IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".avif",
    ".bmp",
    ".ico",
}

FORMAT_ALIASES = {
    ".jpeg": "JPG",
    ".jpg": "JPG",
    ".png": "PNG",
    ".gif": "GIF",
    ".webp": "WEBP",
    ".svg": "SVG",
    ".avif": "AVIF",
    ".bmp": "BMP",
    ".ico": "ICO",
}

ROOT_COLLECTION_KEY = "."
ROOT_COLLECTION_LABEL = "根目录"


@dataclass(frozen=True)
class ImageItem:
    collection: str
    rel_path: str
    name: str
    size: int
    fmt: str
    thumb_width: int


def detect_png_size(path: Path) -> tuple[int, int] | None:
    if path.suffix.lower() != ".png":
        return None
    try:
        with path.open("rb") as fh:
            header = fh.read(24)
        if len(header) == 24 and header[:8] == b"\x89PNG\r\n\x1a\n":
            width, height = struct.unpack(">II", header[16:24])
            if width > 0 and height > 0:
                return width, height
    except OSError:
        pass
    return None


def compute_thumb_width(path: Path, max_w: int = 240, max_h: int = 160) -> int:
    dims = detect_png_size(path)
    if dims is None:
        return max_w
    width, height = dims
    capped_by_height = max(80, int(max_h * width / height))
    return max(40, min(width, max_w, capped_by_height))


def shorten_name(name: str, max_len: int = 28) -> str:
    if len(name) <= max_len:
        return name
    stem = Path(name).stem
    suffix = Path(name).suffix
    keep = max_len - len(suffix) - 1
    if keep <= 6:
        return name[: max_len - 1] + "…"
    head = keep - 4
    return f"{stem[:head]}…{stem[-4:]}{suffix}"


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kb = num_bytes / 1024
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024
    if mb < 1024:
        return f"{mb:.2f} MB"
    return f"{mb / 1024:.2f} GB"


def is_hidden(parts: tuple[str, ...]) -> bool:
    return any(part.startswith(".") for part in parts)


def collect_images(repo_root: Path) -> dict[str, list[ImageItem]]:
    collections: dict[str, list[ImageItem]] = {}

    for path in sorted(repo_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_root)
        if is_hidden(rel.parts):
            continue
        ext = path.suffix.lower()
        if ext not in IMAGE_EXTENSIONS:
            continue

        collection = rel.parts[0] if len(rel.parts) > 1 else ROOT_COLLECTION_KEY
        item = ImageItem(
            collection=collection,
            rel_path=rel.as_posix(),
            name=path.name,
            size=path.stat().st_size,
            fmt=FORMAT_ALIASES.get(ext, ext.lstrip(".").upper()),
            thumb_width=compute_thumb_width(path),
        )
        collections.setdefault(collection, []).append(item)

    sorted_keys = sorted(
        collections.keys(),
        key=lambda k: (k == ROOT_COLLECTION_KEY, k.lower()),
    )
    return {
        k: sorted(collections[k], key=lambda item: item.rel_path.lower())
        for k in sorted_keys
    }


def detect_last_sync_date(repo_root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%cs", "--", ".", ":(exclude)README.md"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        date_str = result.stdout.strip()
        if result.returncode == 0 and date_str:
            return date_str
    except OSError:
        pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def encode_rel_path(rel_path: str) -> str:
    return quote(rel_path, safe="/")


def render_collection_table(collections: dict[str, list[ImageItem]]) -> list[str]:
    lines = [
        "| 目录 | 数量 | 体积 | 格式分布 | 浏览 |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for key, items in collections.items():
        total_size = sum(item.size for item in items)
        counts = Counter(item.fmt for item in items)
        fmt_summary = " · ".join(
            f"{count} {fmt}"
            for fmt, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        )
        if key == ROOT_COLLECTION_KEY:
            label = ROOT_COLLECTION_LABEL
            dir_link = "[根目录](./)"
            browse_link = "[查看](./)"
        else:
            encoded_dir = encode_rel_path(key)
            label = html.escape(key)
            dir_link = f"[{label}](./{encoded_dir})"
            browse_link = f"[进入目录](./{encoded_dir})"
        lines.append(
            f"| {dir_link} | {len(items)} 张 | {format_size(total_size)} | {fmt_summary} | {browse_link} |"
        )
    return lines


def render_gallery_details(
    collections: dict[str, list[ImageItem]],
    owner: str,
    repo: str,
    branch: str,
    columns: int,
    max_preview: int,
) -> list[str]:
    lines: list[str] = []
    col_width = f"{100 // columns}%"

    for key, items in collections.items():
        label = ROOT_COLLECTION_LABEL if key == ROOT_COLLECTION_KEY else html.escape(key)
        shown_items = items[-max_preview:] if max_preview > 0 and len(items) > max_preview else items
        truncated = len(items) - len(shown_items)

        summary_suffix = (
            f"（共 {len(items)} 张，展示后 {len(shown_items)} 张）"
            if truncated > 0
            else f"（{len(items)} 张）"
        )
        lines.append("<details>")
        lines.append(f"<summary><strong>展开缩略图预览 · {label}{summary_suffix}</strong></summary>")
        lines.append("")
        lines.append("<table>")

        for start in range(0, len(shown_items), columns):
            row = shown_items[start : start + columns]
            lines.append("<tr>")
            for item in row:
                encoded = encode_rel_path(item.rel_path)
                escaped_name = html.escape(item.name)
                display_name = html.escape(shorten_name(item.name))
                raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{encoded}"
                cdn_url = f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{encoded}"
                lines.append(
                    f'<td align="center" width="{col_width}" valign="middle">'
                    f'<a href="./{encoded}"><img src="./{encoded}" alt="{escaped_name}" width="{item.thumb_width}"></a><br>'
                    f"<sub><code>{display_name}</code> · {format_size(item.size)}</sub><br>"
                    f'<sub><a href="{raw_url}">Raw</a> · <a href="{cdn_url}">CDN</a></sub>'
                    f"</td>"
                )
            for _ in range(columns - len(row)):
                lines.append(f'<td width="{col_width}"></td>')
            lines.append("</tr>")

        lines.append("</table>")
        if truncated > 0:
            dir_href = "./" if key == ROOT_COLLECTION_KEY else f"./{encode_rel_path(key)}"
            lines.append(
                f'<p align="right"><sub>还有 {truncated} 张未展开 · <a href="{dir_href}">前往目录查看全部</a></sub></p>'
            )
        lines.append("</details>")
        lines.append("")

    if lines and lines[-1] == "":
        lines.pop()
    return lines


def render_block(
    collections: dict[str, list[ImageItem]],
    owner: str,
    repo: str,
    branch: str,
    sync_date: str,
    columns: int = 3,
    max_preview: int = 60,
) -> str:
    total_images = sum(len(items) for items in collections.values())
    total_bytes = sum(item.size for items in collections.values() for item in items)

    if total_images == 0:
        return "\n".join(
            [
                "当前暂无已归档图片。",
                "",
                f'<p align="right"><sub>Auto-synced · {sync_date}</sub></p>',
            ]
        )

    lines: list[str] = [
        f"> 当前收录 **{len(collections)}** 个目录 · **{total_images}** 张图片 · 共 **{format_size(total_bytes)}**",
        "",
    ]
    lines.extend(render_collection_table(collections))
    lines.append("")
    lines.extend(
        render_gallery_details(
            collections=collections,
            owner=owner,
            repo=repo,
            branch=branch,
            columns=columns,
            max_preview=max_preview,
        )
    )
    lines.append("")
    lines.append(f'<p align="right"><sub>Auto-synced · {sync_date}</sub></p>')
    return "\n".join(lines)


def replace_marker_block(readme_text: str, rendered: str) -> str:
    start_idx = readme_text.find(START_MARKER)
    end_idx = readme_text.find(END_MARKER)
    if start_idx == -1 or end_idx == -1 or end_idx < start_idx:
        raise ValueError(f"Missing or invalid markers: {START_MARKER} ... {END_MARKER}")

    before = readme_text[: start_idx + len(START_MARKER)]
    after = readme_text[end_idx:]
    return f"{before}\n{rendered}\n{after}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update README.md gallery index.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root path")
    parser.add_argument("--readme", type=Path, default=Path("README.md"), help="README.md path")
    parser.add_argument("--owner", default="jacktan562688", help="GitHub owner")
    parser.add_argument("--repo", default="My-Pictures", help="GitHub repository name")
    parser.add_argument("--branch", default="main", help="Default branch name")
    parser.add_argument("--columns", type=int, default=3, help="Thumbnail columns per row")
    parser.add_argument(
        "--max-preview",
        type=int,
        default=60,
        help="Max thumbnails shown per folder (0 = unlimited)",
    )
    parser.add_argument("--date", default=None, help="Override sync date (YYYY-MM-DD)")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    repo_root = args.root.resolve()
    readme_path = args.readme if args.readme.is_absolute() else (repo_root / args.readme)

    collections = collect_images(repo_root)
    sync_date = args.date or detect_last_sync_date(repo_root)
    rendered = render_block(
        collections=collections,
        owner=args.owner,
        repo=args.repo,
        branch=args.branch,
        sync_date=sync_date,
        columns=max(1, args.columns),
        max_preview=max(0, args.max_preview),
    )

    original = readme_path.read_text(encoding="utf-8")
    updated = replace_marker_block(original, rendered)
    if updated != original:
        readme_path.write_text(updated, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
