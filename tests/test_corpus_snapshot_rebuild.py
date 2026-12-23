"""Opt-in regression on the full dossier set. Only a temporary fixture is edited."""
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def make_fixture(target, raw, batch, psych):
    """Keep all pages used by either generation path, with new physical line numbers."""
    by_file = {"data_pages.jsonl": set(), "wikitext.jsonl": set()}
    manifest = read(batch / "manifest.json")
    review = read(psych / "review.json")
    for entry in [*manifest["documents"], *manifest["reference_documents"]]:
        for source in read(batch / entry["entity"])["sources"].values():
            if source["file"] in by_file:
                by_file[source["file"]].add(source["line"])
    for row in read(batch / "audit/source-inventory.json")["records"].values():
        by_file["data_pages.jsonl"].add(row["line"])
    for source in review["sources"].values():
        by_file[source["file"]].add(source["line"])
    wiki_titles = {r["name"] for r in review["records"] if r["kind"] == "psychube"}
    title_pattern = re.compile(rb'"title"\s*:\s*("(?:\\.|[^"\\])*")')

    item = "Data:Item/1/133120.json"
    module = "模块:Equip/Infobox"
    edited = set()
    target.mkdir()
    for file, lines in by_file.items():
        with (raw / file).open("rb") as src, (target / file).open("wb") as dest:
            for number, line in enumerate(src, 1):
                if number not in lines:
                    if file != "wikitext.jsonl" or not (title := title_pattern.search(line)):
                        continue
                    if json.loads(title[1]) not in wiki_titles:
                        continue
                row = json.loads(line)
                if row["title"] == item:
                    value = json.loads(row["content"])
                    value["name"] += "（测试修订）"
                    row["content"] = json.dumps(value, ensure_ascii=False)
                elif row["title"] == module:
                    config = row["content"].splitlines(keepends=True)
                    loc = review["rules"]["5"][-1]["module_line"] - 1
                    # Change just the last currency amount in this one rarity group.
                    before = "".join(config[loc:loc + 5])
                    after = re.sub(r"(scoreCost['\x22\]]+\s*=\s*)(\d+)",
                                   lambda m: m[1] + str(int(m[2]) + 1), before, count=1)
                    assert after != before
                    config[loc:loc + 5] = [after]
                    row["content"] = "".join(config)
                else:
                    dest.write(line)
                    continue
                edited.add(row["title"])
                row["revid"] += 1
                row["content_sha256"] = hashlib.sha256(row["content"].encode()).hexdigest()
                dest.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
    assert edited == {item, module}
    shutil.copyfile(raw / "resources_manifest.jsonl", target / "resources_manifest.jsonl")


@pytest.mark.skipif(not os.getenv("CORPUS_REGRESSION_BASE"), reason="requires local full corpus and media index")
def test_full_snapshot_incremental_matches_clean_build():
    from scripts.build_corpus import main

    batch = Path(os.environ["CORPUS_REGRESSION_BASE"])
    psych = Path(os.environ["CORPUS_REGRESSION_PSYCH"])
    raw = Path(os.environ["CORPUS_REGRESSION_RAW"])
    media = os.environ["CORPUS_REGRESSION_MEDIA"]
    with TemporaryDirectory(prefix="corpus-regression-") as folder:
        test_root = Path(folder)
        snapshot = test_root / "revised"
        make_fixture(snapshot, raw, batch, psych)
        inc, full, preview = test_root / "incremental", test_root / "full", test_root / "review"
        common = ["--raw-root", str(snapshot), "--domain", "character", "--media-index", media]
        main([*common, "--output-dir", str(inc), "--incremental-from", str(batch)])
        plan = read(inc / "audit/rebuild.json")
        assert plan["rebuilt"] == {"character:3120": ["Data:Item/1/133120.json"]}, plan["global_reasons"]
        assert len(plan["reused"]) == 139 and not plan["removed"]
        main([*common, "--output-dir", str(full), "--compare-to", str(inc)])
        comparison = read(full / "audit/comparison.json")
        assert comparison["unchanged"] == 282
        assert not any(comparison[k] for k in ("changed", "added", "removed"))
        for file in ("relations/entities.jsonl", "relations/links.jsonl", "audit/dependencies.json",
                     "relations/times.jsonl", "relations/versions.json", "audit/time.md",
                     "audit/verification.json", "audit/character-mechanism-audit.json"):
            assert (inc / file).read_bytes() == (full / file).read_bytes(), file
        main(["--raw-root", str(snapshot), "--output-dir", str(preview), "--domain", "psychube", "--review"])
        old, new = read(psych / "review.json"), read(preview / "review.json")
        for file in ("relations/times.jsonl", "relations/versions.json", "audit/time.md"):
            assert (psych / file).read_bytes() == (preview / file).read_bytes(), file
        assert old["records"] == new["records"]
        assert [k for k in old["rules"] if old["rules"][k] != new["rules"][k]] == ["5"]
        assert new["rules"]["5"][-1]["materials"][1]["quantity"] == old["rules"]["5"][-1]["materials"][1]["quantity"] + 1
        print("Affected psychubes", sum(r["rule_key"] == "5" for r in new["records"]))
