"""Build a movable content index, or verify and locate one media ID offline."""
import argparse
from pathlib import Path

from src.corpus.media_index import index_media, read_rows, resolve_local, write_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", default=[], metavar="NAME=DIR", help="媒体目录，可重复")
    parser.add_argument("--media-v3", type=Path, action="append", default=[], help="旧版媒体清单，仅作候选")
    parser.add_argument("--index", type=Path, required=True, help="独立位置表 JSONL")
    parser.add_argument("--find", help="仅按 resource_id 或 media_id 查找并校验，不写索引")
    args = parser.parse_args()
    roots = {}
    for spec in args.root:
        key, _, folder = spec.partition("=")
        if not key or not folder or key in roots or not Path(folder).is_dir():
            parser.error(f"资源目录无效或重复 {spec}")
        roots[key] = Path(folder).resolve()
    if not roots:
        parser.error("请指定 --root NAME=DIR")
    if args.find:
        path = resolve_local(read_rows(args.index), roots, args.find)
        if path is None:
            print("没有可核验的本地文件。若文件已移动，请刷新位置表。")
            return 1
        print(path)
        return 0
    target = args.index.resolve()
    if any(target.is_relative_to(folder) for folder in roots.values()) or target in {
        p.resolve() for p in args.media_v3
    }:
        parser.error("位置表应放在扫描目录外，且不能覆盖输入清单")
    rows = index_media(roots, args.media_v3)
    write_rows(target, rows)
    print(f"共 {len(rows)} 项内容，其中 {sum(bool(r['locations']) for r in rows)} 项有本地副本。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
