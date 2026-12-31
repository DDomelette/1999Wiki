"""从同一灰机快照生成正式档案或独立的领域核对稿。"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.corpus.core.manifest import require_empty
from src.huiji_rag.source import resolve_raw_snapshot


def build_characters(root, out, args):
    from scripts.build_huiji_character_corpus import build

    build(root, out, args.build_name or out.name, args.date.isoformat(),
          media_locations=args.media_index, selected_ids=args.ids, compare_to=args.compare_to,
          incremental_from=args.incremental_from)


def build_psychubes(root, out, args):
    from src.corpus.media_index import parse_roots
    from src.corpus.psychube_dossier import build_dossiers

    build_dossiers(root, out, args.build_name or out.name, args.date.isoformat(),
                   selected_ids=args.ids, media_locations=args.media_index, media_roots=parse_roots(args.media_root),
                   preview_har=args.preview_har, include_materials=args.include_materials)


def review_psychubes(root, out, args):
    from src.corpus.psychube_review import build_review

    build_review(root, out, args.build_name or out.name, args.date.isoformat())


def review_timeline(root, out, args):
    from src.corpus.timeline_review import build_review

    build_review(root, out, args.build_name or out.name, args.date.isoformat())


def review_materials(root, out, args):
    from src.corpus.material_review import build_review

    build_review(root, out, args.build_name or out.name, args.date.isoformat(),
                 characters=args.characters, psychubes=args.psychubes, capture_plan=args.capture_plan,
                 image_hars=args.material_har)


# Only complete domains participate in --all. Reviews are always opt-in.
BUILDERS = {"character": build_characters}
REVIEWS = {"psychube": review_psychubes, "timeline": review_timeline, "material": review_materials}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True, help="固定快照或采集根目录")
    parser.add_argument("--output-dir", type=Path, required=True, help="新建的批次目录或空目录")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--domain", choices=sorted(BUILDERS.keys() | REVIEWS.keys()))
    target.add_argument("--all", action="store_true", help="完整档案领域 " + ", ".join(BUILDERS))
    parser.add_argument("--review", action="store_true", help="仅核对来源与规则，支持 " + ", ".join(REVIEWS))
    parser.add_argument("--id", type=int, dest="ids", action="append", help="指定角色或心相编号，可重复")
    parser.add_argument("--include-materials", action="store_true", help="额外生成心相引用的独立材料档案")
    parser.add_argument("--media-index", type=Path, help="媒体位置索引")
    parser.add_argument("--media-root", action="append", default=[], metavar="NAME=DIR",
                        help="按位置索引的逻辑根目录生成心相 Markdown 离线图片，可重复")
    parser.add_argument("--preview-har", type=Path, help="用已保存的心相页 HAR 补充离线预览")
    material = parser.add_argument_group("材料清单核对")
    material.add_argument("--characters", type=Path, help="同一快照的完整角色批次")
    material.add_argument("--psychubes", type=Path, help="同一快照的完整心相批次")
    material.add_argument("--capture-plan", type=Path, help="已核对页面的 capture-plan.json")
    material.add_argument("--material-har", type=Path, action="append", default=[], help="补核主图的本地 HAR，可重复")
    baseline = parser.add_mutually_exclusive_group()
    baseline.add_argument("--compare-to", type=Path, help="全量生成后与相同范围的角色档案批次对比")
    baseline.add_argument("--incremental-from", type=Path, help="从同范围的已校验角色批次复用未变的解析结果并对比")
    parser.add_argument("--build-name")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    args = parser.parse_args(argv)
    if args.domain == "material" and args.review:
        if not args.characters or not args.psychubes or not args.capture_plan:
            parser.error("材料核对需要 --characters、--psychubes 和 --capture-plan")
    elif args.characters or args.psychubes or args.capture_plan or args.material_har:
        parser.error("材料清单参数仅用于 --domain material --review")
    if args.include_materials and (args.domain != "psychube" or args.review):
        parser.error("--include-materials 仅用于心相档案")
    if args.preview_har and (args.domain != "psychube" or args.review):
        parser.error("--preview-har 仅用于心相档案")
    if args.media_root and (args.domain != "psychube" or args.review or not args.media_index):
        parser.error("--media-root 仅用于心相档案，须同时指定 --media-index")
    if args.review:
        if args.domain not in REVIEWS or args.ids or args.media_index or args.compare_to or args.incremental_from:
            parser.error("核对模式仅支持 " + "、".join(REVIEWS) + "，不接收档案参数")
        jobs = {args.domain: REVIEWS[args.domain]}
    elif args.all:
        if args.ids:
            parser.error("指定 --id 时请使用 --domain character 或 --domain psychube")
        jobs = BUILDERS
    elif args.domain == "psychube":
        if args.compare_to or args.incremental_from:
            parser.error("批次比对仅支持角色。")
        jobs = {"psychube": build_psychubes}
    elif args.domain not in BUILDERS:
        parser.error(f"{args.domain} 尚未接入完整档案，请显式使用 --review")
    else:
        jobs = {args.domain: BUILDERS[args.domain]}
    try:
        root = resolve_raw_snapshot(args.raw_root)
        out = args.output_dir.resolve()
        if out.is_relative_to(root):
            raise ValueError("请将加工结果保存在原始快照之外")
        require_empty(out)
        for domain, run in jobs.items():
            destination = out if len(jobs) == 1 else out / domain
            print(f"{root.name} · {domain} · {destination}", flush=True)
            run(root, destination, args)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
