"""Build standalone character documents from a local Huiji snapshot."""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from copy import copy
from datetime import date
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.corpus.character_media import bind_document
from src.corpus.media_index import MediaIndex
from src.corpus.parsers.material import resolve_material
from src.huiji_rag.text import clean_huiji_text, split_wikitext_top_level
from src.huiji_rag.normalizer import expected_voice_filename
from src.huiji_rag.source import resolve_raw_snapshot


DEFAULT_CHARACTER = "槲寄生"
DOCUMENT_SCHEMA = "huiji-character-document/v3"
CHAR_MAP = "Data:Char/map.json"
MODULE = "模块:Character/Infobox"
KEY_MAP = "模块:Util/KeyMap"
STATUSES = "Data:Skill eff desc.json"
BUFF_TYPES = "Data:Skill buff desc.json"
EXTRA = "Data:CharExtraInfo.json"
EXTRA_MODULE = "模块:Character/Extrainfo"
BATTLE_TAGS = "Data:Character battle tag.json"
ATTRIBUTES = "Data:Character attribute.json"
POOLS = "Data:Summon pool.json"
LEVEL_COSTS = "Data:Character cosume.json"
CUBE_ATTR = "Data:Talent cube attr.json"
CUBE_SHAPE = "Data:Talent cube shape.json"
STYLE = "Data:Talent style.json"
OPTIONS = "Data:Room character dialog select.json"
EPISODES = "Data:Episode/map.json"
OVERWRITE = "模块:OverwriteList"
ASSASSINS_MODULE = "模块:Character/AssasinsCreed"
WEAPON_PAGE = "艾吉奥·奥迪托雷/武器组合"
ABILITY_PAGE = "卡珊德拉/能力"
WEAPONS = "Data:Fight eziozhuangbei.json"
WEAPON_ICONS = "Data:Fight eziozhuangbei icon.json"
ABILITIES = "Data:Hero3124 skill talent.json"
WIKI_SHARED = {
    "模板:角色数据", MODULE, EXTRA_MODULE, KEY_MAP, "模块:Version", OVERWRITE, ASSASSINS_MODULE, WEAPON_PAGE, ABILITY_PAGE,
}
MANIFEST = "resources_manifest.jsonl"
SKILL_TYPE_NAMES = {
    1: "攻击", 2: "攻击", 3: "减益", 4: "增益", 5: "反制", 6: "治疗",
    9: "吟诵", 11: "特殊咒语", 13: "临场应变", 14: "交感能量",
}
SPECIAL_CARD_TYPES = {2240001: "即兴咒语", 6270005: "薪血"}
VOICE_FIELDS = {
    "简中": "content", "英": "encontent", "繁中": "twcontent", "日": "jpcontent",
    "韩": "kocontent", "德": "decontent", "法": "frcontent", "泰": "thaicontent",
}
PAGE_AUDIO = {"英": "en", "简中": "zh", "日": "jp", "韩": "kr"}
BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
STATUS_TEMPLATE = re.compile(r"\{\{s\|([^|{}]+)(?:\|[^{}]*)?\}\}")
SKILL_TEMPLATE = re.compile(r"\{\{\s*sk\s*\|\s*([^|{}\n]+?)(?:\|([^|{}\n]+))?\s*\}\}", re.IGNORECASE)
CHARACTER_TEMPLATE = re.compile(r"\{\{\s*char\s*\|\s*([^|{}\n]+?)\s*\}\}", re.IGNORECASE)
FILEPATH_TEMPLATE = re.compile(r"\{\{\s*filepath\s*:\s*([^|{}\n]+?)\s*\}\}", re.IGNORECASE)
FILE_LINK = r"\[\[File:([^|\]]+)(?:\|([^\]]*))?\]\]"
WIKI_TEMPLATE_BRACES = re.compile(r"\{\{|\}\}")
LUA_EXTRA_TOKEN = re.compile(
    r"(?P<comment>--(?:\[(?P<comment_pad>=*)\[.*?\](?P=comment_pad)\]|[^\r\n]*))"
    r"""|\[\s*(?:'(?P<single_key>[^']+)'|"(?P<double_key>[^"]+)"|(?P<number_key>\d+))\s*\]\s*="""
    r"|\[(?P<string_pad>=*)\[(?P<long_string>.*?)\](?P=string_pad)\]"
    r"""|(?P<quoted>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
    r"|(?P<integer>[+-]?\d+)(?![\w.])|\S",
    re.S,
)
MAIN_STATS = (("hp", "生命"), ("atk", "攻击"), ("def", "现实防御"), ("mdef", "精神防御"))
EXTRA_STATS = (
    ("cri", "暴击率"), ("recri", "抗暴率"), ("cri_dmg", "暴击创伤"), ("cri_def", "暴击防御"),
    ("add_dmg", "创伤加成"), ("drop_dmg", "受创减免"), ("revive", "受创回复"), ("absorb", "吸血率"),
    ("clutch", "仪式威力"), ("heal", "治疗率"), ("defenseIgnore", "穿透率"), ("normalSkillRate", "术法威力"),
)


class Snapshot:
    def __init__(self, root: Path, name=DEFAULT_CHARACTER, *, media_locations=None):
        self.root = root
        self.media_catalog = MediaIndex.load(media_locations)
        self.sources = {}
        self.issues = []
        self.offsets = {}
        self.cache = {}
        self.resources = None
        self.index("data_pages.jsonl")
        if name is not None:
            self.index_characters([name] if isinstance(name, str) else name)

    def index_characters(self, names):
        self.index("wikitext.jsonl", WIKI_SHARED.union(names))

    def for_character(self):
        """Share source indexes while keeping each character's evidence independent."""
        if self.resources is None:
            self.resources = self.media_index()
        snapshot = copy(self)
        snapshot.cache = {}
        snapshot.sources = {}
        snapshot.issues = list(self.issues)
        return snapshot

    def index(self, filename, titles=None):
        """Index line offsets. Retain the latest revision of a uniquely identified page."""
        path = self.root / filename
        title_pattern = re.compile(rb'"title"\s*:\s*("(?:\\.|[^"\\])*")')
        offset = 0
        with path.open("rb") as file:
            for number, line in enumerate(file, 1):
                start, offset = offset, offset + len(line)
                # The wrapper title is outside the escaped content string.
                match = title_pattern.search(line)
                if not match:
                    continue
                title = json.loads(match[1])
                if titles is not None and title not in titles:
                    continue
                row = json.loads(line)
                if row.get("title") != title:
                    raise ValueError(f"Unexpected wrapper title at {filename}:{number}")
                identity = (row["site"], row["pageid"])
                revision = int(row["revid"])
                digest = row["content_sha256"]
                key = (filename, title)
                current = self.offsets.get(key)
                if current and current["identity"] != identity:
                    current["conflict"] = "同名来源对应多个页面身份"
                    continue
                if current and current["revision"] == revision and current["digest"] != digest:
                    current["conflict"] = "同一修订存在不同内容"
                    continue
                if current and (current.get("conflict") or current["revision"] >= revision):
                    continue
                self.offsets[key] = {
                    "identity": identity, "revision": revision, "digest": digest,
                    "start": start, "line": number,
                }

    def issue(self, source, path, message):
        evidence = {"source": source, "path": path, "message": message}
        if evidence not in self.issues:
            self.issues.append(evidence)

    def record(self, title, *, wiki=False, report_missing=True):
        filename = "wikitext.jsonl" if wiki else "data_pages.jsonl"
        key = (filename, title)
        if key in self.cache:
            return self.cache[key]
        location = self.offsets.get(key)
        if location is None:
            if report_missing:
                self.issue(title, "$", "本地快照缺少源页")
            return None
        if location.get("conflict"):
            self.issue(title, "$", location["conflict"])
            return None
        with (self.root / filename).open("rb") as file:
            file.seek(location["start"])
            row = json.loads(file.readline())
        if row.get("json_valid") is False:
            self.issue(title, "$", "源页的 JSON 校验失败")
            return None
        try:
            content = row["content"] if wiki else json.loads(row["content"])
        except json.JSONDecodeError:
            self.issue(title, "$", "源页的 JSON 无法解析")
            return None
        self.sources[title] = {
            "file": filename, "line": location["line"], "site": row["site"], "page_id": row["pageid"],
            "revision": row["revid"], "url": row["source_url"], "content_sha256": row["content_sha256"],
            "revision_timestamp": row.get("timestamp"), "fetched_at": row.get("fetched_at"),
        }
        self.cache[key] = content
        return content

    def ref(self, title, path):
        return {"source": title, "path": path}

    def media_index(self):
        catalog = {}
        path = self.root / MANIFEST
        if not path.is_file():
            self.issue(MANIFEST, "$", "本地快照缺少资源清单")
            return catalog
        with path.open(encoding="utf-8-sig") as stream:
            for line, raw in enumerate(stream, 1):
                if not raw.strip():
                    continue
                row = json.loads(raw)
                key = (row["site"], file_title(row["name"]))
                last = catalog.get(key)
                seen_at = row.get("seen_at") or ""
                if last and last["seen_at"] > seen_at:
                    continue
                identity = (row.get("sha1"), row.get("mime"), row.get("size"))
                if last and last["seen_at"] == seen_at and last["identity"] != identity:
                    last["ambiguous"] = True
                    continue
                if last and last["seen_at"] == seen_at:
                    continue
                catalog[key] = {
                    "title": row["title"], "name": row["name"], "seen_at": seen_at,
                    "identity": identity, "line": line, "url": row.get("url"),
                }
        return catalog

    def resource(self, site, filename, media_type):
        if self.resources is None:
            self.resources = self.media_index()
        if not self.resources:
            return None
        row = self.resources.get((site, file_title(filename)))
        if not row or row.get("ambiguous"):
            detail = "存在同时间的冲突资源" if row else "资源清单缺少对应文件"
            self.issue(MANIFEST, f"文件.{filename}", detail)
            return None
        sha1, mime, size = row["identity"]
        if not re.fullmatch(r"[0-9a-fA-F]{40}", sha1 or "") or not (mime or "").startswith(f"{media_type}/"):
            self.issue(MANIFEST, f"文件.{filename}", f"资源哈希或 {media_type} 类型待核对")
            return None
        title = row["title"]
        self.sources[title] = {
            "file": MANIFEST, "line": row["line"], "site": site, "url": row["url"], "sha1": sha1.lower(), "size": size,
            "mime": mime, "seen_at": row["seen_at"],
        }
        return {"filename": row["name"], "mime": mime, "source_ref": self.ref(title, "$.sha1")}


def file_title(filename):
    # MediaWiki treats underscores as spaces and capitalizes a file title's first letter.
    title = unicodedata.normalize("NFC", filename).replace("_", " ").strip()
    # A 剧情立绘 parameter can contain a full wiki title while the manifest stores a bare name.
    title = re.sub(r"^(?:File|文件):\s*", "", title, flags=re.IGNORECASE)
    return title[:1].upper() + title[1:]


def asset(filename, role, label, **details):
    return {"filename": filename, "role": role, "label": label, **details}


def badge_label(label, type_name):
    return f"{label}（{type_name}）" if type_name else label


def fields(value, delimiter="|"):
    return [part.strip() for part in str(value or "").split(delimiter) if part.strip()]


def online_flag(role):
    value = str(role.get("isOnline"))
    if value not in ("0", "1"):
        raise ValueError(f"角色 {role.get('id')} 的实装标记缺失或无法识别")
    return value == "1"


def identity_fields(role):
    """Only compare non-empty identifiers. A shared name or model alone is inconclusive."""
    model = next((s.get("spine") for s in role.get("skin") or []
                  if s.get("id") == role.get("skinId") and role.get("skinId")), None)
    ultimate = role.get("exSkill")
    if isinstance(ultimate, dict):
        ultimate = ultimate.get("id")
    return {
        "nameEng": (role.get("nameEng") or "").strip().casefold(),
        "activeSkill": role.get("activeSkill"),
        "exSkill": str(ultimate) if ultimate else None,
        "skin.spine": model,
    }


def character_scopes(snapshot):
    """Classify map entries before exporting. Never merge two IDs or infer an alias."""
    roster = snapshot.record(CHAR_MAP)["id"]
    owners = defaultdict(list)
    roles = {}
    for key, name in roster.items():
        identifier = int(key)
        title = f"Data:Char/{identifier}.json"
        role = snapshot.record(title) or {}
        if role.get("id") != identifier or role.get("name") != name:
            raise ValueError(f"角色映射与 {title} 的身份不一致")
        evidence = identity_fields(role)
        roles[identifier] = role, evidence
        if online_flag(role):
            for field, value in evidence.items():
                if value and value != "0":
                    owners[field, value].append(identifier)

    scopes = {}
    for identifier, (role, evidence) in roles.items():
        matches = defaultdict(list)
        for field, value in evidence.items():
            for other in owners.get((field, value), ()):
                if other != identifier:
                    matches[other].append(field)
        if online_flag(role):
            scope = "official"
        elif role["name"] == "???":
            scope = "placeholder"
        elif (not role.get("isSP") and role.get("oriHeroId") in (None, 0, "0")
              and not role.get("character_voice") and not role.get("character_data")
              and any(len(shared) == len(evidence) for shared in matches.values())):
            scope = "reused"
        else:
            scope = "reference"
        scopes[identifier] = {
            "scope": scope,
            "matches": [{"id": other, "name": roster[str(other)], "fields": shared}
                        for other, shared in sorted(matches.items())],
        }
    return scopes


def entry(title, text="", *, refs=(), children=(), kind=None, **details):
    item = {"title": title, "text": text, "source_refs": list(refs)}
    if kind:
        item["kind"] = kind
    if details:
        item["data"] = details
    if children:
        item["entries"] = list(children)
    return item


def plain(value):
    text = STATUS_TEMPLATE.sub(r"【\1】", str(value or ""))
    text = text.replace("{{!}}", "|")
    text = re.sub(r"【([^】]+)<id:\d+>】", r"【\1】", text)
    return clean_huiji_text(text)


def wiki_template_end(text, start):
    depth = 0
    for token in WIKI_TEMPLATE_BRACES.finditer(text, start):
        depth += 1 if token[0] == "{{" else -1
        if depth == 0:
            return token.end()
    return None


def named_wiki_params(body, separator):
    params = {}
    current_key = None
    for part in split_wikitext_top_level(body, separator):
        key, assignment, value = part.partition("=")
        if assignment and key.strip() and "\n" not in key:
            current_key = key.strip()
            params[current_key] = value
        elif current_key is not None:
            params[current_key] += separator + part
    return {key: value.strip() for key, value in params.items()}


def wiki_params(content, name):
    """Read the outer 角色数据 call and retain prose following the template."""
    text = content.strip()
    opening = re.match(r"^\{\{角色数据\s*(?=\n|\|)", text)
    if opening is None:
        raise ValueError(f"{name} 的普通页不符合脚本识别的角色数据模板格式")
    end = wiki_template_end(text, 0)
    if end is None:
        raise ValueError(f"{name} 的角色数据模板未闭合")
    body = text[opening.end():end - 2]
    if body.startswith("|"):
        body = "\n" + body
    return named_wiki_params(body, "\n|"), text[end:].strip()


def character_extra_fields(lua, name):
    """Read literal values from one entry in the static Extrainfo Lua table."""
    result = {}
    depth = 0
    in_character = False
    key = None
    for token in LUA_EXTRA_TOKEN.finditer(lua):
        if token["comment"] is not None:
            continue
        field = token["single_key"] or token["double_key"] or token["number_key"]
        if field is not None:
            key = field
            continue
        if token[0] == "{":
            if depth == 1:
                in_character = key == name
            depth += 1
        elif token[0] == "}":
            depth -= 1
            if in_character and depth == 1:
                return result
        elif in_character and depth == 2 and key is not None:
            if token["long_string"] is not None:
                result[key] = token["long_string"]
            elif token["quoted"] is not None:
                result[key] = re.sub(r"""\\(['"\\])""", r"\1", token["quoted"][1:-1])
            elif token["integer"] is not None:
                result[key] = int(token["integer"])
        key = None
    return result


class CharacterDocument:
    def __init__(self, snapshot, name=DEFAULT_CHARACTER):
        self.src = snapshot
        self.name = name
        self.params, self.page_appendix = wiki_params(snapshot.record(name, wiki=True) or "", name)
        mapping = snapshot.record(CHAR_MAP) or {}
        self.character_ids = mapping.get("name", {})
        self.id = self.character_ids.get(name)
        if not self.id:
            raise ValueError(f"角色映射缺少 {name}")
        self.title = f"Data:Char/{self.id}.json"
        self.role = snapshot.record(self.title)
        if not self.role or self.role.get("id") != self.id or self.role.get("name") != name:
            raise ValueError(f"角色映射与 {self.title} 的身份不一致")
        self.statuses = snapshot.record(STATUSES) or {}
        self.buff_types = snapshot.record(BUFF_TYPES) or {}
        self.extra = (snapshot.record(EXTRA) or {}).get(self.name, {})
        self.wiki_extra = character_extra_fields(
            snapshot.record(EXTRA_MODULE, wiki=True, report_missing=False) or "", self.name,
        )
        self.skill_sets = {}
        if self.role.get("fight_device"):
            overwrite = snapshot.record(OVERWRITE, wiki=True) or ""
            block = re.search(rf"\['Char/{self.id}'\]\s*=\s*\{{(.*?)\}}", overwrite, re.S)
            if block:
                self.skill_sets = dict(re.findall(r"\['activeSkill_set_(\d+)'\]\s*=\s*'([^']+)'", block[1]))

    def char_ref(self, path):
        return self.src.ref(self.title, path)

    def param_ref(self, name):
        return self.src.ref(self.name, f"参数.{name}")

    def extra_field(self, key):
        if (value := self.wiki_extra.get(key)) is not None and str(value).strip():
            return value, self.src.ref(EXTRA_MODULE, f'[{json.dumps(self.name, ensure_ascii=False)}]["{key}"]')
        return self.extra.get(key), self.src.ref(EXTRA, f"$.{self.name}.{key}")

    def with_media(self, item, assets, *, media_type="image"):
        site = self.src.sources[self.title]["site"]
        links = []
        for spec in assets:
            resource = self.src.resource(site, spec["filename"], media_type)
            links.append({**spec, **(resource or {})})
        if links:
            media = item.setdefault("media", {})
            media.setdefault("images" if media_type == "image" else "audio", []).extend(links)
        return item

    @staticmethod
    def item_images(data, prefix, *, label=None, **details):
        name = label or data["name"]
        if not data.get("icon"):
            return []
        return [
            asset(f"bgequip{(data.get('rare') or 0) + 1}.png", "item_frame", f"{name}底框", **details),
            asset(f"{prefix}{data['icon']}.png", "item_icon", name, **details),
        ]

    def status_notes(self, raw, status_code=None):
        notes = []
        hints = set(fields(status_code, "#"))
        names = dict.fromkeys(m[1].strip() for m in STATUS_TEMPLATE.finditer(str(raw or "")))
        for name in names:
            row = self.statuses.get(name)
            path = f"$[{json.dumps(name, ensure_ascii=False)}]"
            if isinstance(row, list):
                options = [(i, candidate) for i, candidate in enumerate(row)
                           if isinstance(candidate, dict) and candidate.get("id") is not None]
                matches = [(i, candidate) for i, candidate in options if str(candidate["id"]) in hints]
                if len(options) == 1 or len(matches) == 1:
                    index, row = (matches or options)[0]
                    path += f"[{index}]"
                else:
                    candidates = [
                        {"status_id": item["id"], "description": plain(item.get("desc")),
                         "type": item.get("type"), "source_ref": self.src.ref(STATUSES, f"{path}[{i}]")}
                        for i, item in options
                    ]
                    descriptions = {item["description"] for item in candidates}
                    explanation = "存在同名定义，具体版本待核对。"
                    if len(descriptions) == 1 and (common := next(iter(descriptions))):
                        explanation = f"{common}（同名定义的说明一致，编号待核对）"
                    notes.append(entry(name.split("<id:", 1)[0], explanation, raw_name=name,
                                       refs=[self.src.ref(STATUSES, path)], kind="status_reference",
                                       resolution_status="ambiguous", candidates=candidates))
                    continue
            # Character/Buff displays an undecorated label when the named definition has no description.
            if not isinstance(row, dict) or not row.get("desc"):
                continue
            buff_type = str(row.get("type", ""))
            references = [self.src.ref(STATUSES, path)]
            if buff_type in self.buff_types:
                references.append(self.src.ref(BUFF_TYPES, f'$["{buff_type}"]'))
            category = self.buff_types.get(buff_type)
            text = " · ".join(filter(None, [category, plain(row["desc"])]))
            notes.append(entry(name.split("<id:", 1)[0], text, refs=references,
                               kind="status", status_id=row["id"], category=category))
        return notes

    def resolve_skill_reference(self, selector, target):
        match = re.fullmatch(r"(\d+)(?:<(\d+)>)?", selector)
        if not match:
            return None
        character_id = self.id
        if target:
            character_id = self.character_ids.get(target) or (int(target) if target.isdecimal() else None)
            if not character_id:
                return None
        source = f"Data:Char/{character_id}.json"
        role = self.role if character_id == self.id else self.src.record(source, report_missing=False)
        if not role or role.get("id") != character_id:
            return None
        number, branch = int(match[1]), int(match[2] or 0)
        references = []
        selector_data = {"reference_type": "skill_id"}
        if number == 0:
            passives = role.get("passive_skill") or []
            if not passives:
                return None
            index = int(passives[0].get("skillLevel") == 0)
            if index >= len(passives):
                return None
            skill = passives[index]
            references.append(self.src.ref(source, f"$.passive_skill[{index}].name"))
            selector_data["reference_type"] = "passive"
        else:
            identifier = str(number)
            # Character/Skill addresses the raw slots, with the insight replacement taking precedence.
            if number <= 100:
                replacement = role.get("character_rank_replace")
                selector_data["skill_set"] = "insight_replacement" if replacement else "base"
                if number == 3:
                    selector_data["reference_type"] = "ultimate"
                    identifier = str((replacement or role).get("exSkill", 0))
                    path = "$.character_rank_replace.exSkill" if replacement else "$.exSkill"
                else:
                    slot, token_index = (number, 1) if number in (1, 2) else divmod(number, 10)
                    code = replacement.get("skill") if replacement else role.get("activeSkill")
                    groups = (code or "").split("|")
                    if not (1 <= slot <= len(groups) and token_index > 0):
                        return None
                    choices = groups[slot - 1].split(",")
                    if branch >= len(choices):
                        return None
                    tokens = choices[branch].split("#")
                    if token_index >= len(tokens):
                        return None
                    # Only branch 0 has a slot prefix. The Wiki still indexes every branch the same way.
                    identifier = tokens[token_index]
                    skill_ids = [int(token) for token in tokens[int(branch == 0):]
                                 if token.isdecimal() and int(token) > 0]
                    selector_data.update(reference_type="active_slot", slot=slot, branch=branch,
                                         group_skill_ids=skill_ids)
                    path = "$.character_rank_replace.skill" if replacement else "$.activeSkill"
                references.append(self.src.ref(source, path))
            if not identifier.isdecimal() or int(identifier) == 0:
                return None
            skill = (role.get("skill") or {}).get(identifier)
            if skill:
                references.append(self.src.ref(source, f'$.skill["{identifier}"].name'))
            else:
                title = f"Data:Skill/{identifier}.json"
                skill = self.src.record(title, report_missing=False)
                references.append(self.src.ref(title, "$.name"))
            if not skill or str(skill.get("id", "")) != identifier:
                return None
        if not skill.get("name"):
            return None
        if "skillRank" in skill:
            selector_data["display_skill_rank"] = skill["skillRank"]
        return {
            "selector": selector, "character_id": character_id, "skill_id": skill["id"],
            "name": skill["name"], "is_passive": number == 0, **selector_data,
        }, references

    def text_entry(self, title, raw, ref, *, status_code=None, **details):
        notes = self.status_notes(raw, status_code)
        children = [entry("状态说明", children=notes)] if notes else []
        references = [ref]
        skill_references = []

        def skill_name(match):
            selector = unescape(match[1]).strip()
            target = unescape(match[2] or "").strip()
            resolved = self.resolve_skill_reference(selector, target)
            if not resolved:
                self.src.issue(ref["source"], ref["path"], f"神秘术模板引用 {match[0]} 未能匹配")
                return "【神秘术引用待核对】"
            skill, sources = resolved
            if skill not in skill_references:
                skill_references.append(skill)
            references.extend(source for source in sources if source not in references)
            return f"【{skill['name']}】"

        def character_name(match):
            name = unescape(match[1]).strip()
            if name not in self.character_ids:
                self.src.issue(ref["source"], ref["path"], f"角色模板引用 {match[0]} 未能匹配")
                return "【角色引用待核对】"
            source = self.src.ref(CHAR_MAP, f"$.name[{json.dumps(name, ensure_ascii=False)}]")
            if source not in references:
                references.append(source)
            return f"【{name}】"

        resolved = SKILL_TEMPLATE.sub(skill_name, str(raw or ""))
        resolved = CHARACTER_TEMPLATE.sub(character_name, resolved)
        if skill_references:
            details["skill_references"] = skill_references
        return entry(title, plain(resolved), refs=references, children=children, **details)

    def lookup(self, table, key, parent, path):
        if key not in table:
            self.src.issue(parent, path, f"未找到对应编号 {key}")
        return table.get(key)

    def materials(self, raw, source_path):
        items = []
        for code in fields(raw):
            material = resolve_material(self.src, code)
            if material is None:
                self.src.issue(self.title, source_path, f"样本脚本未识别的消耗引用 {code}")
                continue
            items.append(material)
        return items

    @staticmethod
    def material_text(items):
        return "、".join(
            f"{item['name'] or str(item['type']) + '/' + str(item['item_id'])} ×{item['quantity']}"
            for item in items
        )

    def material_entry(self, title, requested, path):
        materials = self.materials(requested, path)
        item = entry(title, self.material_text(materials), refs=[
            self.char_ref(path), *(item["source_ref"] for item in materials),
        ], materials=materials)
        return self.material_images(item, materials)

    def material_images(self, item, materials):
        images = []
        for material in materials:
            kind, identifier = material["type"], material["item_id"]
            record = self.src.record(material["source_ref"]["source"])
            if not record or str(record.get("id")) != f"{kind}/{identifier}":
                continue
            images.extend(self.item_images(record, "Item-" if kind == 1 else "currencyItem-",
                                           item_type=kind, item_id=identifier))
        return self.with_media(item, images)

    def skill(self, skill_id, link_ref, *, embedded=True, label="神秘术"):
        skill_title = f"Data:Skill/{skill_id}.json"
        raw = (self.role.get("skill") or {}).get(skill_id) if embedded else None
        if raw:
            skill_ref = self.char_ref(f'$.skill["{skill_id}"]')
        else:
            raw = self.src.record(skill_title) or {}
            skill_ref = self.src.ref(skill_title, "$")
        if str(raw.get("id", "")) != skill_id:
            self.src.issue(link_ref["source"], link_ref["path"], f"{label} ID {skill_id} 未能匹配")
            return entry(f"{label} {skill_id}", "记录待核对。", refs=[link_ref], skill_id=int(skill_id))
        return self.ability(raw, skill_ref, link_ref, label=label)

    def ability(self, skill, skill_ref, *link_refs, label="神秘术"):
        effect_id = str(skill["skillEffect"])
        effect = self.role["skill_effect"].get(effect_id)
        if effect:
            effect_ref = self.char_ref(f'$.skill_effect["{effect_id}"].desc')
        else:
            title = f"Data:Effect/{effect_id}.json"
            effect = self.src.record(title) or {}
            effect_ref = self.src.ref(title, "$.desc")
        if str(effect.get("id", "")) != effect_id:
            self.src.issue(skill_ref["source"], skill_ref["path"], f"效果 ID {effect_id} 未能匹配")
            effect = {}
        effect_entry = self.text_entry(
            f"{label}效果", effect.get("desc"), effect_ref,
            kind="skill_effect", effect_id=skill["skillEffect"], status_code=skill.get("eff_desc"),
        )
        effect_entry["source_refs"].insert(0, self.src.ref(skill_ref["source"], f'{skill_ref["path"]}.skillEffect'))
        children = [effect_entry]
        if flavor := plain(skill.get("desc_art")):
            children.append(entry(
                f"{label}文案", flavor,
                refs=[self.src.ref(skill_ref["source"], f'{skill_ref["path"]}.desc_art')],
                kind="skill_flavor",
            ))
        if label == "神秘术" and effect.get("fightCardFootnote"):
            children.append(self.text_entry(
                "神秘术附注", effect["fightCardFootnote"],
                self.src.ref(effect_ref["source"], effect_ref["path"].removesuffix(".desc") + ".fightCardFootnote"),
            ))
        energy_key = f"energy{skill['id']}"
        if label == "神秘术":
            energy_value, energy_ref = self.extra_field(energy_key)
            if energy := re.fullmatch(r"(\d+)#(\d+)#(\d+)", str(energy_value or "")):
                cost, gained, energy_type = energy.groups()
                children.append(entry("术具消耗与获得", f"消耗 {cost} · 获得 {gained}", refs=[energy_ref],
                                      cost=int(cost), gained=int(gained), energy_type=int(energy_type)))
        item = entry(
            skill["name"], refs=[*link_refs, skill_ref], children=children, kind="skill_variant",
            skill_name=skill["name"], skill_id=skill["id"], effect_id=skill["skillEffect"],
            rank=skill.get("skillRank", 0), raw_status_code=skill.get("eff_desc"),
        )
        if label not in ("神秘术", "技能") or not effect:
            return item
        data = item["data"]
        show_tag = effect.get("showTag")
        effect_tag = effect.get("effectTag")
        is_ultimate = effect.get("isBigSkill") == 1
        card_type = SPECIAL_CARD_TYPES.get(skill["id"])
        if not card_type and not (is_ultimate and data["rank"] == 0):
            card_type = SKILL_TYPE_NAMES.get(show_tag)
        # The effect panel uses the Special badge for tag 8. Keep the source value separately.
        effect_badge_tag = 11 if effect_tag == 8 else effect_tag
        effect_type = SKILL_TYPE_NAMES.get(effect_badge_tag)
        data.update(
            icon_id=skill.get("icon") or skill["id"], show_tag=show_tag, effect_tag=effect_tag,
            card_type=card_type, effect_type=effect_type, is_ultimate=is_ultimate,
            **({"choice_ids": [int(i) for i in fields(skill["fight_card_choice"], "#") if i.isdecimal()]}
               if skill.get("fight_card_choice") else {}),
        )
        effect_path = effect_ref["path"].removesuffix(".desc")
        item["source_refs"].extend(
            self.src.ref(effect_ref["source"], f"{effect_path}.{key}")
            for key in ("showTag", "effectTag") if key in effect
        )
        if label == "技能":
            return item  # Supplemental definitions are not separately displayed cards.
        qte_cost, qte_cost_ref = self.extra_field(f"qteSkCost{skill['id']}")
        qte_first_ability, qte_ability_ref = self.extra_field("qteSkAbility")
        if isinstance(qte_cost, int):
            data.update(qte_label="洞知咒语", qte_kind="incantation", qte_base_point_cost=qte_cost)
            item["source_refs"].append(qte_cost_ref)
            item["entries"].append(entry("基础消耗", f"洞知点 × {qte_cost}", refs=[qte_cost_ref]))
        elif isinstance(qte_first_ability, int):
            # The Wiki uses a difference of 1 or 10 to identify the second ability.
            difference = skill["id"] - qte_first_ability
            if difference in (0, 1, 10):
                ability_index = 1 if difference == 0 else 2
                data.update(qte_label=f"洞知能力{'Ⅰ' if ability_index == 1 else 'Ⅱ'}",
                            qte_kind="ability", qte_ability_index=ability_index)
                item["source_refs"].extend([qte_ability_ref, self.src.ref(MODULE, "generateSkillText")])
        images = self.skill_stars(data["rank"])
        if flavor:
            images.insert(0, asset("tips_icon_001.png", "flavor_marker", "文案标记"))
        if effect_badge_tag:
            images.append(asset(f"Attribute_{effect_badge_tag}.png", "effect_badge",
                                badge_label("效果类型标识", effect_type)))
        if is_ultimate:
            images.append(asset(f"herorare_{self.role['rare']}.png", "rarity", "稀有度标识"))
        return self.with_media(item, images)

    @staticmethod
    def skill_stars(rank):
        return [
            asset("Xx1.png" if position <= rank else "Xx2.png",
                  "star", f"星标 {position}（{'亮' if position <= rank else '暗'}）", position=position)
            for position in range(1, 4)
        ]

    def skill_card(self, variant):
        # Array order follows the image layers emitted by generateSkillImg.
        data = variant["data"]
        if not data.get("icon_id"):
            return []
        type_label = badge_label("卡面类型标识", data.get("card_type"))
        if data["skill_id"] == 2240001:
            return [asset("card_asfd.png", "card_frame", "即兴咒语卡框"),
                    asset("Skill-760081.png", "card_art", "即兴咒语卡面"),
                    asset("Attribute_asfd.png", "type_badge", type_label)]
        if data["skill_id"] == 6270005:
            return [asset("blood_card.png", "card_frame", "薪血卡框"),
                    asset(f"Skill-{data['icon_id']}.png", "card_art", "薪血卡面"),
                    asset("Blood_tex2.png", "type_badge", type_label)]
        icon = asset(f"Skill-{data['icon_id']}.png", "card_art", "神秘术卡面")
        if data["is_ultimate"] and data["rank"] == 0:
            return [asset("card_dz.png", "card_frame", "至终的仪式卡框"), icon,
                    asset("qm.png", "card_decoration", "至终的仪式装饰")]
        rank = data["rank"]
        return [
            asset(f"card00{rank}.png", "card_frame", "神秘术卡框"), icon,
            asset("Attribute_black.png", "type_backplate", "类型底板"),
            asset(f"Attribute_{data['show_tag']}.png", "type_badge", type_label),
            *self.skill_stars(rank),
        ]

    def skill_group(self, code, ref, *, slot=None, ultimate=False, upgrades=None, expand_choices=True):
        forms = fields(code, ",")
        if not forms:
            return None
        rows = []
        for identifier in fields(forms[0], "#"):
            if not identifier.isdecimal():
                self.src.issue(ref["source"], ref["path"], f"未识别的神秘术引用 {identifier}")
            elif int(identifier):
                rows.append(self.skill(str((upgrades or {}).get(identifier, identifier)), ref))
        if not rows:
            return None
        title = rows[0]["title"]
        group = entry(title, refs=[ref], children=rows, kind="skill_group", character_id=self.id)
        if slot is not None:
            group["data"]["slot"] = slot
        if ultimate:
            group["data"]["category"] = "至终的仪式"
        for row in rows:
            if qte_label := row["data"].get("qte_label"):
                row["title"] = qte_label
            elif ultimate or row["data"].get("is_ultimate"):
                row["title"] = "至终的仪式"
            elif rank := row["data"].get("rank"):
                row["title"] = f"{rank} 星"
            else:
                row["title"] = "神秘术"
        if expand_choices:
            choices = defaultdict(list)
            for row in rows:
                for index, identifier in enumerate(row["data"].get("choice_ids", [])):
                    choices[index].append(str(identifier))
            alternate_forms = dict.fromkeys("#".join(ids) for ids in choices.values()) if choices else dict.fromkeys(forms[1:])
            alternates = [
                self.skill_group(form, ref, expand_choices=False)
                for form in alternate_forms
            ]
            if child_groups := [item for item in alternates if item]:
                group["entries"].append(entry("可选神秘术", refs=[ref], children=child_groups))
        return self.with_media(group, self.skill_card(rows[0]))

    def skill_set(self, active, ultimate, active_ref, ultimate_ref, *, upgrades=None):
        groups = []
        for code in fields(active):
            slot, _, forms = code.partition("#")
            if not slot.isdecimal():
                self.src.issue(active_ref["source"], active_ref["path"], f"未识别的神秘术栏位 {slot}")
                continue
            if group := self.skill_group(forms, active_ref, slot=int(slot), upgrades=upgrades):
                groups.append(group)
        if group := self.skill_group(ultimate, ultimate_ref, ultimate=True, upgrades=upgrades):
            groups.append(group)
        return groups

    def skills(self):
        active = self.role.get("activeSkill")
        active_ref = self.char_ref("$.activeSkill")
        if "1" in self.skill_sets:
            active = self.skill_sets["1"]
            active_ref = self.src.ref(OVERWRITE, f"Char/{self.id}.activeSkill_set_1")
        elif self.role.get("fight_device"):
            # The Wiki shows just the first arcanum ID per slot for the ordinary device layout.
            active = "|".join("#".join(group.split("#", 2)[:2]) for group in fields(active))
        return self.skill_set(active, self.role.get("exSkill"), active_ref, self.char_ref("$.exSkill"))

    def additional_cards(self, key):
        ref = self.param_ref(key)
        return [card for code in fields(self.params.get(key), "/") if (card := self.skill_group(code, ref))]

    def device_card_group(self, device, extra_cards):
        energy_cards = {"powerSkill": [], "specialPowerSkill": []}
        by_skill_id = {}
        for key, cards in energy_cards.items():
            ref = self.char_ref(f"$.fight_device.{key}")
            for code in fields(device.get(key)):
                identifier, _, quantity = code.partition("#")
                if not identifier.isdecimal() or not quantity.isdecimal():
                    self.src.issue(ref["source"], ref["path"], f"未识别的术具引用 {code}")
                    continue
                if not (card := self.skill_group(identifier, ref)):
                    continue
                card["text"] = f"配置张数 {int(quantity)}"
                card["data"]["quantity"] = int(quantity)
                if key == "powerSkill":
                    element, level = int(identifier[-2]), int(identifier[-1])
                    self.with_media(card, [asset(f"character_device_{3 if element == 6 else element}_{level}.png",
                                                "device_energy_icon", "交感能量图标")])
                cards.append(card)
                by_skill_id[int(identifier)] = card

        other_cards = []
        for card in extra_cards:
            variants = card["entries"]
            # Treat multi-record groups as a unit so an energy card cannot absorb other variants.
            if len(variants) != 1 or variants[0].get("kind") != "skill_variant":
                other_cards.append(card)
                continue
            variant = variants[0]
            data = variant["data"]
            if existing := by_skill_id.get(data["skill_id"]):
                for target, source in ((existing, card), (existing["entries"][0], variant)):
                    target["source_refs"].extend(
                        ref for ref in source["source_refs"] if ref not in target["source_refs"]
                    )
            elif "交感能量" in (data.get("card_type"), data.get("effect_type")):
                self.add_device_card_conditions(card, variant)
                energy_cards["specialPowerSkill"].append(card)
                by_skill_id[data["skill_id"]] = card
            else:
                other_cards.append(card)

        groups = [
            entry(title, children=energy_cards[key])
            for key, title in (("powerSkill", "普通交感能量牌"), ("specialPowerSkill", "特殊交感能量牌"))
            if energy_cards[key]
        ]
        return entry("术具相关卡牌", refs=[self.char_ref("$.fight_device")], children=groups,
                     kind="fight_device", **device), other_cards

    def add_device_card_conditions(self, card, variant):
        effect = variant["entries"][0]
        lines = effect["text"].splitlines()
        if (len(lines) == 2 and lines[0].startswith("每回合结束时") and "熔炼" in lines[0]
                and lines[1].startswith("初始处于未解锁状态")):
            effect["data"]["paragraph_labels"] = ["熔炼规则", "使用条件"]

        generators = [
            (f"传承 · {skill['name']}", skill)
            for skill in self.role.get("passive_skill", [])
        ]
        if ritual := self.role.get("skill", {}).get(str(self.role.get("exSkill"))):
            generators.append((f"至终的仪式 · {ritual['name']}", ritual))
        card_name = re.escape(f"【{card['title']}】")
        pattern = re.compile(rf"[^。；;\n]*?生成\s*\d+\s*张\s*{card_name}")
        rules = []
        for title, skill in generators:
            effect_id = str(skill["skillEffect"])
            raw = self.role.get("skill_effect", {}).get(effect_id, {}).get("desc")
            rules.extend(
                entry(title, match.strip(), refs=[self.char_ref(f'$.skill_effect["{effect_id}"].desc')])
                for match in pattern.findall(plain(raw))
            )
        if rules:
            card["entries"].append(entry("生成条件", children=rules))

    def skill_variations(self):
        rows = []
        for index, code in self.skill_sets.items():
            if index == "1":
                continue
            ref = self.src.ref(OVERWRITE, f"Char/{self.id}.activeSkill_set_{index}")
            children = self.skill_set(code, self.role.get("exSkill"), ref, self.char_ref("$.exSkill"))
            rows.append(entry(f"SET {chr(64 + int(index))}", refs=[ref], children=children, kind="skill_set"))
        cards = self.additional_cards("extraCard")
        device_group = None
        if device := self.role.get("fight_device"):
            device_group, cards = self.device_card_group(device, cards)
        if cards:
            rows.append(entry("额外卡牌", refs=[self.param_ref("extraCard")], children=cards))
        if upgrade_data := self.role.get("hero_upgrade_breaklevel"):
            upgrades = {str(row["skillId"]): row["upgradeSkillId"] for row in upgrade_data.values()}
            ref = self.char_ref("$.hero_upgrade_breaklevel")
            children = self.skill_set(self.role.get("activeSkill"), self.role.get("exSkill"),
                                      self.char_ref("$.activeSkill"), self.char_ref("$.exSkill"), upgrades=upgrades)
            if cards := self.additional_cards("extraCardUpgrade"):
                children.append(entry("额外卡牌", refs=[self.param_ref("extraCardUpgrade")], children=cards))
            rows.append(entry("升华神秘术", refs=[ref], children=children, kind="skill_set",
                              upgrade_ids=upgrades))
        if replacement := self.role.get("character_rank_replace"):
            ref = self.char_ref("$.character_rank_replace")
            children = self.skill_set(replacement.get("skill"), replacement.get("exSkill"),
                                      self.char_ref("$.character_rank_replace.skill"),
                                      self.char_ref("$.character_rank_replace.exSkill"))
            if cards := self.additional_cards("extraCardReplace"):
                children.append(entry("额外卡牌", refs=[self.param_ref("extraCardReplace")], children=cards))
            rows.append(entry("洞悉后神秘术", refs=[ref], children=children, kind="skill_set",
                              hero_type=replacement.get("heroType")))
        if device_group:
            rows.append(device_group)
        return rows

    def special_mechanisms(self):
        if self.id == 3123:
            page, title = WEAPON_PAGE, WEAPONS
        elif self.id == 3124:
            page, title = ABILITY_PAGE, ABILITIES
        else:
            return None
        self.src.record(page, wiki=True)
        self.src.record(ASSASSINS_MODULE, wiki=True)
        links = [self.src.ref(page, "$"), self.src.ref(ASSASSINS_MODULE, "页面渲染")]
        table = self.src.record(title) or {}
        rows = []
        if title == WEAPONS:
            icons = self.src.record(WEAPON_ICONS) or {}
            by_id = {weapon["weaponId"]: (key, weapon) for key, weapon in icons.items()}
            for group_key, combinations in table.items():
                main_key, main = by_id[combinations[0][0]["firstId"]]
                combinations_out = []
                for index, levels in enumerate(combinations):
                    secondary = levels[0]["secondId"]
                    secondary_key, sub = by_id.get(secondary, (None, None))
                    combine_path = f'$["{group_key}"][{index}]'
                    refs = [self.src.ref(title, combine_path)]
                    if sub:
                        refs.append(self.src.ref(WEAPON_ICONS, f'$["{secondary_key}"]'))
                    variants = []
                    for level_index, level in enumerate(levels):
                        path = f"{combine_path}[{level_index}]"
                        effects = [
                            self.text_entry(label, level[field], self.src.ref(title, f"{path}.{field}"))
                            for field, label in (("firstDesc", "主武器效果"), ("secondDesc", "副武器效果"))
                            if level.get(field)
                        ]
                        variants.append(entry(f"塑造 {level['skillLevel']}", refs=[self.src.ref(title, path)],
                                              children=effects, kind="weapon_level", **level))
                    item = entry(sub["name"] if sub else "仅主武器", refs=refs, children=variants,
                                 first_weapon_id=main["weaponId"], second_weapon_id=secondary)
                    if sub:
                        self.with_media(item, [asset(f"{sub['firsticon']}.png", "secondary_weapon", sub["name"])])
                    combinations_out.append(item)
                item = entry(main["name"], main.get("nameEn", ""),
                             refs=[*links, self.src.ref(WEAPON_ICONS, f'$["{main_key}"]')],
                             children=combinations_out, first_weapon_id=main["weaponId"])
                rows.append(self.with_media(item, [asset(f"{main['firsticon']}.png", "primary_weapon", main["name"])]))
            return "weapons", "武器组合", rows

        for key, path_name in (("1", "猎人"), ("2", "战士"), ("3", "刺客")):
            talents = []
            for index, ability in enumerate(table.get(key) or []):
                path = f'$["{key}"][{index}]'
                effects = [self.text_entry(label, ability[field], self.src.ref(title, f"{path}.{field}"))
                           for field, label in (("desc", "能力效果"), ("fieldActivateDesc", "力场激活效果"))
                           if ability.get(field)]
                item = entry(ability["name"], refs=[self.src.ref(title, path)], children=effects,
                             kind="assassin_ability", **ability)
                talents.append(self.with_media(item, [asset(f"Odyssey_talent_{ability['icon']}.png",
                                                            "ability_icon", ability["name"])]))
            item = entry(path_name, refs=[*links, self.src.ref(title, f'$["{key}"]')], children=talents)
            rows.append(self.with_media(item, [asset(f"Odysseytalenttree_job_0{4 - int(key)}.png",
                                                     "ability_path_icon", path_name)]))
        return "assassin-abilities", "能力", rows

    def profile(self):
        key_map = self.src.record(KEY_MAP, wiki=True) or ""

        def label(table, key):
            body = key_map.split(f"p.{table} = {{", 1)[-1].split("\n}", 1)[0]
            match = re.search(rf"\[{key}\]\s*=\s*\{{[^}}]*?\['chs'\]\s*=\s*'([^']+)'", body)
            if not match:
                self.src.issue(KEY_MAP, f"{table}.{key}", "分类名称未找到")
            return match[1] if match else None

        version_source = self.src.record("模块:Version", wiki=True) or ""
        version = next((
            match[1] for block in re.split(r"(?=\{\s*\['编号'\])", version_source)
            if (roster := re.search(r"\['角色'\]\s*=\s*\{([^}]*)\}", block, re.S))
            and f"'{self.name}'" in roster[1] and (match := re.search(r"\['编号'\]\s*=\s*'([^']+)'", block))
        ), "")
        release_date = self.params.get("实装日期")
        match = re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", release_date or "")
        identity = {
            "id": self.id, "name": self.name, "name_en": self.role["nameEng"],
            "profile_sources": [self.title, self.name], "rarity": self.role["rare"] + 1,
            "afflatus_id": self.role["career"], "afflatus": label("afflatus_map", self.role["career"]),
            "damage_type_id": self.role["dmgType"], "damage_type": label("dmg_type_map", self.role["dmgType"]),
            "character_type_id": self.role["heroType"], "character_type": label("hero_type_map", self.role["heroType"]),
            "birthday": self.role.get("roleBirthday"), "gender_id": self.role.get("gender"),
            "is_online": online_flag(self.role),
            "release_date": date(*map(int, match.groups())).isoformat() if match else None,
            "release_version": version or None, "is_sp": self.role.get("isSP"),
            "original_character_id": self.role.get("oriHeroId") or None,
            "sp_name": self.role.get("spName") or None, "stat_share": self.role.get("statShare"),
            "source_refs": [self.char_ref(f"$.{field}") for field in (
                "id", "name", "nameEng", "rare", "career", "dmgType", "heroType", "roleBirthday",
                "gender", "isOnline", "isSP", "oriHeroId", "spName", "statShare",
            ) if field in self.role],
        }
        date_refs = ([self.param_ref("实装日期")] if release_date else [])
        if version:
            date_refs.append(self.src.ref("模块:Version", self.name))
        identity["source_refs"].extend(date_refs)
        tags = {str(row["id"]): row for row in (self.src.record(BATTLE_TAGS) or {}).values()}
        tag_rows = [
            self.lookup(tags, key, self.title, "$.battleTag") for key in fields(self.role["battleTag"], "#")
        ]
        label_names = "、".join(row["tagName"] for row in tag_rows if row)
        result = [entry(
            "角色身份",
            f"{identity['rarity']} 星 · 灵感 {identity['afflatus'] or '未知'} · "
            f"创伤 {identity['damage_type'] or '未知'} · {identity['character_type'] or '类型未标注'}",
            refs=[self.char_ref("$"), self.src.ref(CHAR_MAP, f"$.name.{self.name}"), self.src.ref(KEY_MAP, "分类映射")],
        )]
        self.with_media(result[0], [
            asset("Img_star.png", "rarity_star", "稀有度星标", count=self.role["rare"] + 1),
            asset(f"Charactercareer_big_0{self.role['career']}.png", "afflatus", "灵感图标"),
            asset(f"dmgtype{self.role['dmgType']}.png", "damage_type", "创伤类型图标"),
            asset(f"coer{self.role['heroType']}.png", "character_type", "角色类别图标"),
            asset(f"signature-{self.id}.png", "signature", "角色签名"),
        ])
        if identity["is_sp"] and (original := identity["original_character_id"]):
            original_name = self.src.record(CHAR_MAP)["id"].get(str(original))
            if original_name:
                result.append(entry("SP 形态", f"{original_name}的{identity['sp_name'] or 'SP'}形态",
                                    kind="sp_form", original_character_id=original,
                                    refs=[self.char_ref("$.isSP"), self.char_ref("$.oriHeroId"),
                                          self.char_ref("$.spName"), self.src.ref(CHAR_MAP, f'$.id["{original}"]')]))
            else:
                self.src.issue(self.title, "$.oriHeroId", f"未匹配原版角色 {original}")
        if banner := re.fullmatch(FILE_LINK, self.params.get("限定", "")):
            options = fields(banner[2])
            caption = options[-1] if options and "=" not in options[-1] else "限定"
            item = entry("限定标识", caption, refs=[self.param_ref("限定")])
            result.append(self.with_media(item, [asset(banner[1], "limited_banner", caption)]))
        if background := self.params.get("bg"):
            filepath = FILEPATH_TEMPLATE.fullmatch(background)
            filename = filepath[1] if filepath else unquote(urlsplit(background).path.rsplit("/", 1)[-1])
            item = entry("角色页背景", refs=[self.param_ref("bg")])
            self.with_media(item, [asset(filename, "page_background", "角色页背景")])
            if item.get("media"):
                result.append(item)
        outfits = []
        for index, skin in enumerate(self.role["skin"]):
            path = f"$.skin[{index}]"
            name_zh = skin.get("characterSkin") or skin["name"]
            name_en = (skin.get("characterSkinNameEng") or "").strip()
            is_initial = index == 0
            title = " / ".join(part for part in ("初始衣着" if is_initial else "", name_zh, name_en) if part)
            flavor = skin.get("skinDescription")
            children = [self.text_entry(
                "衣着文案", flavor, self.char_ref(f"{path}.skinDescription"), kind="skin_flavor",
            )] if flavor else []
            outfit = entry(
                title, "" if children else plain(skin.get("des")),
                refs=[self.char_ref(path)], children=children, skin_id=skin["id"], label=skin.get("des"),
                name_zh=name_zh, name_en=name_en or None, is_initial=is_initial,
            )
            images = [asset(f"Portrait-{skin['id']}.webp", "portrait", "衣着立绘")]
            if spine := skin.get("spine"):
                images.append(asset(f"Spine_static-{spine.rsplit('/', 1)[-1]}.webp", "standing_art", "站姿立绘"))
            if live2d := skin.get("live2d") or skin.get("verticalDrawing"):
                images.append(asset(f"L2d_static-{live2d}.webp", "l2d_preview", "L2D 预览"))
            outfits.append(self.with_media(outfit, images))
        outfits_entry = entry("衣着", refs=[self.char_ref("$.skin")], children=outfits)
        result.append(self.with_media(outfits_entry, [
            asset("Zhujiemian_you_di.png", "portrait_background", "衣着立绘底图"),
            asset("Pifuxiaorendi_008.png", "standing_background", "站姿立绘底图"),
        ]))
        result.extend(self.dossiers(1))
        pools = self.src.record(POOLS) or {}
        featured = defaultdict(list)
        for pool_id, pool in pools.items():
            if pool.get("type") in (3, 6, 21) and (pool.get("upWeight") or "").split("|")[0] == str(self.id):
                featured[pool["nameCn"]].append(pool_id)
        pool_entry = entry("征集", "、".join(featured), refs=[self.src.ref(POOLS, "$")], pool_ids=dict(featured))
        result.append(self.with_media(pool_entry, [asset(f"SummonPool-{name}.png", "summon_banner", name)
                                                   for name in featured]))
        exchange = entry("兑换说明", plain(self.role["desc2"]), refs=[self.char_ref("$.desc2")])
        result.append(self.with_media(exchange, [asset(f"Item_hero-{self.id}.png", "exchange_icon", "兑换图标")]))
        if release_date or version:
            version_label = f"{version}版本" if re.fullmatch(r"\d+(?:\.\d+)+", version) else version
            title = "实装日期" if release_date else "版本收录"
            text = " · ".join(filter(None, [release_date, version_label]))
            result.append(entry(title, text if release_date else f"{text}（原页未填实装日期）", refs=date_refs))
        role_description, role_ref = self.extra_field("role")
        note = self.text_entry("战斗定位", role_description, role_ref) if role_description else entry("战斗定位")
        note["text"] = "\n\n".join(filter(None, (label_names, note["text"])))
        note["source_refs"][:0] = [self.char_ref("$.battleTag"), self.src.ref(BATTLE_TAGS, "$")]
        note["data"] = {"battle_tags": [
            {"id": row["id"], "name": row["tagName"], "type_id": row["typeid"]}
            for row in tag_rows if row
        ]}
        result.append(note)
        recommendation_ids = fields(self.role.get("equipRec"), "#")
        recommendations = []
        for identifier in recommendation_ids:
            title = f"Data:Psych/{identifier}.json"
            psych = self.src.record(title) or {}
            if str(psych.get("id", "")) != identifier:
                self.src.issue(self.title, "$.equipRec", f"心相 ID {identifier} 未能匹配")
                continue
            effects = []
            for index, row in enumerate(psych.get("equip_skill") or []):
                if not row.get("baseDesc"):
                    continue
                path = f"$.equip_skill[{index}]"
                raw_level = str(row.get("skillLv", ""))
                level = int(raw_level) if raw_level.isdecimal() else 0
                effect = self.text_entry(
                    f"心相效果 · 增幅 {level}" if level > 0 else "心相效果",
                    row["baseDesc"], self.src.ref(title, f"{path}.baseDesc"),
                    kind="psych_effect", psych_id=int(identifier), effect_index=index,
                )
                if level > 0:
                    effect["data"]["amplify_level"] = level
                    effect["source_refs"].append(self.src.ref(title, f"{path}.skillLv"))
                effects.append(effect)
            psych_entry = entry(psych["name"], refs=[self.char_ref("$.equipRec"), self.src.ref(title, "$.name")],
                                children=effects, kind="psych", psych_id=int(identifier))
            recommendations.append(self.with_media(psych_entry, self.item_images(psych, "Equipment_icon-")))
        recommendation_group = entry(
            "推荐心相", "" if recommendations else "推荐心相待添加", refs=[self.char_ref("$.equipRec")],
        )
        recommendation_group["entries"] = recommendations
        result.append(recommendation_group)
        return identity, result

    def passives(self):
        rows = []
        power = fields(self.role.get("powerMax"), "#")
        if len(power) == 2 and power[1].isdecimal():
            rows.append(entry("灵光上限", f"{power[1]} 点", refs=[self.char_ref("$.powerMax")], maximum=int(power[1])))
        ranks = {item["rank"]: (index, item) for index, item in enumerate(self.role["character_rank"])}
        for index, raw in enumerate(self.role["passive_skill"]):
            item = self.ability(raw, self.char_ref(f"$.passive_skill[{index}]"), label="传承")
            stage = raw["skillLevel"]
            item["title"] = f"洞悉 {stage} · {item['title']}"
            item["data"]["insight"] = stage
            if stage in (1, 2, 3) and stage + 1 in ranks:
                rank_index, rank = ranks[stage + 1]
                note = ["基础属性提升", "传承升级", f"等级上限 {stage * 10 + 30} 级"]
                if stage == 2 and "|3#" in rank["effect"]:
                    note.append("解锁洞悉衣着")
                if stage in (2, 3):
                    note.append(f"共鸣上限 {10 if stage == 2 else 15} 级")
                item["entries"].append(entry("洞悉收益", " · ".join(note), refs=[
                    self.char_ref(f"$.character_rank[{rank_index}]"), self.src.ref(MODULE, "generateInsightEffect"),
                ]))
            image = f"dongxi_da_00{stage}.png" if stage else "character_passiveskill4_icon_1.png"
            rows.append(self.with_media(item, [asset(image, "insight_icon", "洞悉图标" if stage else "传承图标")]))
        return rows

    def portraits(self):
        rows = []
        # generateExLevel reads the flavor text from the character's portrait item.
        identifier = f"13{self.id}"
        portrait_title = f"Data:Item/1/{identifier}.json"
        portrait = self.src.record(portrait_title) or {}
        if str(portrait.get("id")) == f"1/{identifier}" and portrait.get("desc"):
            flavor = self.text_entry(
                "塑造文案", portrait["desc"], self.src.ref(portrait_title, "$.desc"),
                kind="portrait_flavor", item_type=1, item_id=int(identifier),
            )
            flavor["source_refs"].extend([self.char_ref("$.id"), self.src.ref(MODULE, "generateExLevel")])
            rows.append(self.with_media(flavor, self.item_images(portrait, "Item-")))
        else:
            self.src.issue(portrait_title, "$.desc", "塑造物品的编号或文案未能匹配")
        for index, raw in enumerate(self.role["skill_ex_level"]):
            path = f"$.skill_ex_level[{index}]"
            level = raw["skillLevel"]
            effect = self.text_entry("塑造效果", raw["desc"], self.char_ref(f"{path}.desc"),
                                     kind="portrait_effect", character_id=self.id, level=level)
            skill_ids = dict.fromkeys(
                skill["skill_id"] for skill in effect["data"].get("skill_references", [])
                if skill["character_id"] == self.id and not skill["is_passive"]
            )
            for skill_id in skill_ids:
                card = self.skill_card(self.skill(str(skill_id), self.char_ref(f"{path}.desc")))
                self.with_media(effect, [dict(image, skill_id=skill_id) for image in card])
            materials = self.material_entry("素材", raw.get("consume"), f"{path}.consume")
            children = [effect, materials]
            for key in ("skillGroup1", "skillGroup2", "skillEx", "passiveSkill"):
                label = "传承" if key == "passiveSkill" else "神秘术"
                replacements = []
                for code in re.split(r"[|,]", str(raw.get(key) or "")):
                    if not (code := code.strip()):
                        continue
                    from_id, separator, to_id = code.partition("#")
                    identifier = to_id if separator else from_id
                    replacement_ref = self.char_ref(f"{path}.{key}")
                    if not identifier.isdecimal() or (separator and not from_id.isdecimal()):
                        self.src.issue(self.title, replacement_ref["path"], f"未识别的替换引用 {code}")
                        continue
                    if identifier == "0":
                        continue
                    if separator and not self.src.record(f"Data:Skill/{identifier}.json", report_missing=False):
                        self.src.issue(self.title, replacement_ref["path"],
                                       f"替换编号 {from_id} → {identifier} 缺少对应{label}源页")
                        replacements.append(entry(
                            f"{label} {identifier}", "本地源页缺失，待核对。", refs=[replacement_ref],
                            kind="skill_replacement", skill_id=int(identifier), replaces_skill_id=int(from_id),
                            status="unresolved",
                        ))
                        continue
                    replacement = self.skill(identifier, replacement_ref, embedded=False, label=label)
                    if separator:
                        replacement["data"]["replaces_skill_id"] = int(from_id)
                    if rank := replacement["data"].get("rank"):
                        replacement["title"] += f" · {rank} 星"
                    replacements.append(replacement)
                if replacements:
                    children.append(entry(f"替换{label}", refs=[self.char_ref(f"{path}.{key}")], children=replacements))
            rows.append(entry(f"塑造 {level}", refs=[self.char_ref(path)], children=children, level=level))
        return rows

    def portrait_reshapes(self):
        by_facet = self.role.get("destiny_facets_ex_level") or {}
        metadata = self.role.get("character_destiny_facets_consume") or {}
        groups = []
        for facet_id in fields((self.role.get("character_destiny") or {}).get("facetsId"), "#"):
            if not (levels := by_facet.get(facet_id)):
                continue
            name = metadata[facet_id]["name"]
            facet_path = f'$.destiny_facets_ex_level["{facet_id}"]'
            rows = []
            for index, raw in enumerate(levels):
                path = f"{facet_path}[{index}]"
                level = raw["skillLevel"]
                replacements = []
                for code in fields(raw.get("exchangeSkill")):
                    match = re.fullmatch(r"(\d+)#(\d+)", code)
                    if match:
                        source_id, target_id = map(int, match.groups())
                        replacements.append({"from_skill_id": source_id, "to_skill_id": target_id})
                    else:
                        self.src.issue(self.title, f"{path}.exchangeSkill", f"未识别的替换引用 {code}")
                effect = self.text_entry("流变效果", raw["desc"], self.char_ref(f"{path}.desc"),
                                         kind="reshape_effect", level=level, facet_id=int(facet_id),
                                         skill_replacements=replacements, qte_id=raw.get("qteid"),
                                         skill_groups={key: raw[key] for key in ("skillGroup1", "skillGroup2", "skillEx")
                                                       if raw.get(key)})
                effect["source_refs"].append(self.char_ref(path))
                if replacements:
                    effect["source_refs"].append(self.char_ref(f"{path}.exchangeSkill"))
                rows.append(entry(f"流变 {level}", refs=[self.char_ref(path)], children=[effect],
                                  level=level, device_id=raw.get("deviceId")))
            groups.append(entry(f"流变 · {name}", refs=[
                self.char_ref(facet_path), self.char_ref(f'$.character_destiny_facets_consume["{facet_id}"].name'),
            ], children=rows, kind="portrait_reshape", facet_id=int(facet_id)))
        return groups

    def destiny(self):
        if not (info := self.role.get("character_destiny")):
            return []
        rows = []
        facets_path = "$.character_destiny.facetsId"
        for facet_index, identifier in enumerate(fields(info.get("facetsId"), "#"), 1):
            steps = self.lookup(self.role["character_destiny_facets"], identifier, self.title, facets_path) or []
            meta = self.lookup(self.role["character_destiny_facets_consume"], identifier, self.title, facets_path)
            if not meta:
                continue
            step_path = f'$.character_destiny_facets["{identifier}"]'
            meta_path = f'$.character_destiny_facets_consume["{identifier}"]'
            items = []
            tag_key = f"destinyTag{facet_index}"
            tag, tag_ref = self.extra_field(tag_key)
            if tag:
                items.append(self.text_entry("狂想标签", tag, tag_ref))
            for index, raw in enumerate(steps):
                level = raw["level"]
                path = f"{step_path}[{index}]"
                replacements = []
                for code in fields(raw.get("exchangeSkills")):
                    match = re.fullmatch(r"(\d+)#(\d+)", code)
                    if not match:
                        self.src.issue(self.title, f"{path}.exchangeSkills", f"未识别的替换引用 {code}")
                        continue
                    source_id, target_id = map(int, match.groups())
                    replacements.append({"from_skill_id": source_id, "to_skill_id": target_id})
                effect = self.text_entry(
                    "狂想效果", raw["desc"], self.char_ref(f"{path}.desc"),
                    kind="euphoria_effect", facet_id=int(identifier), level=level, skill_replacements=replacements,
                    fight_device=raw.get("fight_device") or {}, qte_add=raw.get("qteAdd"),
                    device_add=raw.get("deviceAdd"), power_add=raw.get("powerAdd"),
                    unique_skill_point=raw.get("uniqueSkill_point"), ex_level_exchange=raw.get("ex_level_exchange"),
                )
                effect["source_refs"].append(self.char_ref(path))
                if replacements:
                    effect["source_refs"].append(self.char_ref(f"{path}.exchangeSkills"))
                items.append(entry(f"等级 {level}", refs=[self.char_ref(path)], children=[effect], level=level))
            cards_key = f"euphoriaCard{facet_index}"
            card_ref = self.param_ref(cards_key)
            cards = self.additional_cards(cards_key)
            if cards:
                for card in cards:
                    card["data"]["facet_id"] = int(identifier)
                items.append(entry("额外卡牌", refs=[card_ref], children=cards))
            items.append(self.material_entry("分支素材", meta.get("consume"), f"{meta_path}.consume"))
            facet = entry(meta["name"], refs=[self.char_ref(facets_path), self.char_ref(meta_path)],
                          children=items, facet_id=int(identifier))
            rows.append(self.with_media(facet, [
                asset(f"character_destiny_icon_{meta['tend']}.png", "destiny_type_icon", "狂想类型图标"),
                asset(f"Destiny-{meta['icon']}.png", "destiny_art", "狂想分支图"),
            ]))
        nodes = []
        attributes = self.src.record(ATTRIBUTES) or {}
        for index, node in enumerate(self.role["character_destiny_slots"]):
            path = f"$.character_destiny_slots[{index}]"
            if node["slotsId"] != info["slotsId"]:
                self.src.issue(self.title, path, "通晓节点与角色声明的 slotsId 不匹配")
                continue
            material = self.material_entry("通晓素材", node.get("consume"), f"{path}.consume")
            changes = []
            for code in fields(node.get("effect")):
                match = re.fullmatch(r"(\d+)#(-?\d+)", code)
                if not match:
                    self.src.issue(self.title, f"{path}.effect", f"未识别的通晓效果引用 {code}")
                    continue
                attr_id, amount = match.groups()
                attribute = self.lookup(attributes, attr_id, self.title, f"{path}.effect") or {}
                is_base = attr_id in ("601", "602", "603", "604")
                changes.append(entry(
                    attribute.get("name") or f"属性 {attr_id}",
                    f"{int(amount):+d}" if is_base else f"{int(amount) / 10:+g}%",
                    refs=[self.char_ref(f"{path}.effect"), self.src.ref(ATTRIBUTES, f'$["{attr_id}"]')],
                    kind="attribute_change", attribute_id=int(attr_id), raw_value=int(amount),
                ))
            effect = entry("通晓效果", refs=[self.char_ref(f"{path}.effect")], children=changes,
                           kind="euphoria_node_effect", effect_code=node.get("effect"))
            nodes.append(entry(f"阶段 {node['stage']} · 节点 {node['node']}", refs=[self.char_ref(path)],
                               children=[effect, material], slots_id=node["slotsId"], stage=node["stage"],
                               node=node["node"]))
        understanding = entry("通晓", children=nodes, refs=[self.char_ref("$.character_destiny.slotsId")])
        self.with_media(understanding, [
            asset("CurrencyIcon-620101_1.png", "item_icon", "灵机之种", item_type=1, item_id=620101),
            asset("Icon_att_211.png", "attribute_icon", "仪式威力", attribute_id=211),
        ])
        return [*rows, understanding]

    def stats(self):
        columns = (*MAIN_STATS, ("technic", "暴击技巧"))
        starts = (0, 0, 30, 70, 120)
        rows = []
        for index, stats in enumerate(self.role["character_level"]):
            rank = max(n for n, start in enumerate(starts[1:]) if stats["level"] > start)
            display = self.display_stats(stats, columns)
            text = " · ".join(f"{label} {display[key]}" for key, label in columns)
            if index == len(self.role["character_level"]) - 1:
                text += f"\n暴击率 {display['technic'] // 3 / 10:g}% · 暴击创伤 {display['technic'] // 2 / 10:g}%"
            rows.append(entry(f"洞悉 {rank} · {stats['level'] - starts[rank + 1]} 级", text,
                              refs=[self.char_ref(f"$.character_level[{index}]"), self.src.ref(MODULE, "getStats")],
                              level=stats["level"], display=display, anchor=stats))
        self.with_media(rows[-1], [
            asset(f"Icon_att_{number}.png", "attribute_icon", label, attribute_id=number)
            for number, label in [(102, "攻击"), (101, "生命"), (103, "现实防御"), (104, "精神防御"),
                                  (105, "暴击技巧"), (201, "暴击率"), (203, "暴击创伤")]
        ])
        rarity = str(self.role["rare"])
        cost_table = (self.src.record(LEVEL_COSTS) or {}).get(rarity, [])
        if not cost_table:
            self.src.issue(self.title, "$.rare", f"未找到稀有度 {rarity} 的等级消耗表")
            return rows
        totals = defaultdict(int)
        levels = self.role["character_level"]
        offset = 0
        for stage, (first, last) in enumerate(zip(levels, levels[1:])):
            points = last["level"] - first["level"] + (stage == 0)
            costs = cost_table[offset + 1:offset + points]
            for cost in costs:
                for code in fields(cost["cosume"]):
                    kind, identifier, quantity = fields(code, "#")
                    totals[(kind, identifier)] += int(quantity)
            offset += points
        material = self.materials("|".join(f"{kind}#{identifier}#{qty}" for (kind, identifier), qty in totals.items()),
                                  "$.character_level")
        level_cost = entry("满级升级消耗", self.material_text(material), refs=[
            self.src.ref(LEVEL_COSTS, f'$["{rarity}"]'), self.src.ref(MODULE, "generateStatsData"),
            *(item["source_ref"] for item in material),
        ], materials=material)
        rows.append(self.with_media(level_cost, [
            asset("CurrencyIcon-205_1.png", "item_icon", "微尘", item_type=2, item_id=5),
            asset("CurrencyIcon-203_1.png", "item_icon", "利齿子儿", item_type=2, item_id=3),
        ]))
        return rows

    def display_stats(self, anchor, columns):
        levels = self.role["character_level"]
        insights = sum(30 < row["level"] <= anchor["level"] for row in levels)
        return {
            key: anchor[key] + insights * (levels[0][key] * 134 // 1000)
            for key, _ in columns
        }

    def cube(self, identifier, level):
        attrs = self.src.record(CUBE_ATTR) or {}
        shapes = self.src.record(CUBE_SHAPE) or {}
        attr_path = f'$["{identifier}"]'
        block = self.lookup(attrs, identifier, CUBE_ATTR, attr_path)
        if isinstance(block, list):
            index = min(level, 10) - 1
            attr_path += f"[{index}]"
            block = self.lookup(dict(enumerate(block)), index, CUBE_ATTR, attr_path)
        return {
            "id": int(identifier), "level": level,
            "attributes": block,
            "shape": self.lookup(shapes, identifier, CUBE_SHAPE, "$"),
            "source_refs": [self.src.ref(CUBE_ATTR, attr_path), self.src.ref(CUBE_SHAPE, f'$["{identifier}"]')],
        }

    def resonance(self):
        rows = []
        level_ten = next(row for row in self.role["character_talent"] if row["talentId"] == 10)
        styles = (self.src.record(STYLE) or {}).get(str(level_ten["talentMould"]), [])
        for line in fields(self.params.get("共鸣推荐"), "\n"):
            name, _, rest = line.partition("#")
            code, *tags = (part.strip() for part in rest.split("#"))
            level = None
            if code.isdecimal() and int(code) > 0:
                level = int(code)
                code = tags.pop(0) if tags else ""
            code = re.sub(r"\s+", "", code)
            if not code:
                self.src.issue(self.name, "参数.共鸣推荐", f"推荐方案缺少分享码：{line}")
                continue
            author = next((tag.split("=", 1)[1] for tag in tags if tag.startswith("编者=")), "")
            note = plain(tags[0]) if tags and not tags[0].startswith("编者=") else ""
            text = " · ".join(filter(None, [f"`{code}`", f"共鸣等级 {level}" if level else "",
                                           f"编者 {author}" if author else ""]))
            item = entry(f"推荐方案 · {name}", "\n".join(filter(None, [text, note])),
                         refs=[self.param_ref("共鸣推荐")], kind="resonance_recommendation",
                         name=name, share_code=code, author=author)
            if level is not None:
                item["data"]["level"] = level
            if note:
                item["data"]["note"] = note
            if len(code) >= 2 and all(char in BASE64_ALPHABET for char in code[:2]) and styles:
                # Match the site's decodeResonateType for the recommendation's icon.
                first, second = (BASE64_ALPHABET.index(char) for char in code[:2])
                index = (first % 2) * 4 + second // 16
                style = styles[index] if index < len(styles) else styles[0]
                self.with_media(item, [asset(f"fg_{int(style['tagicon']):02d}.png", "pattern_icon", "方案调频图标")])
            rows.append(item)
        return rows

    def patterns(self):
        all_talent = self.role["character_talent"]
        talent_index, level_ten = next((index, row) for index, row in enumerate(all_talent) if row["talentId"] == 10)
        mould = str(level_ten["talentMould"])
        core_id, level_code = fields(level_ten["exclusive"], "#")
        core_level = int(level_code)
        level_ref = self.char_ref(f"$.character_talent[{talent_index}].exclusive")
        table = (self.src.record(STYLE) or {}).get(mould, [])
        attributes = self.src.record(ATTRIBUTES) or {}
        styles_by_id = {row["styleId"]: row for row in table}
        rows = []
        costs = self.role["talent_style_cost"]
        max_stats = self.display_stats(self.role["character_level"][-1], MAIN_STATS)
        for identifier in (0, *(cost["styleId"] for cost in costs)):
            style = self.lookup(styles_by_id, identifier, STYLE, f'$["{mould}"]')
            if style is None:
                continue
            pairs = dict(fields(code, "#") for code in fields(style["replaceCube"]))
            target = pairs.get(core_id, core_id if identifier == 0 else "")
            if not target:
                self.src.issue(STYLE, f'$["{mould}"]', f"调频 {identifier} 未声明主块 {core_id} 的替换")
                continue
            cube = self.cube(target, core_level)
            cost = next((self.material_entry("调频素材", row.get("consume"), f"$.talent_style_cost[{index}].consume")
                         for index, row in enumerate(costs) if row["styleId"] == identifier), None)
            stats = cube["attributes"] or {}
            modifiers = [
                {"attribute_key": key, "name": name, "value": max_stats[key] * stats[key] // 1000, "unit": "flat"}
                for key, name in MAIN_STATS if stats.get(key)
            ] + [
                {"attribute_key": key, "name": name, "value": stats[key] / 10, "unit": "percent"}
                for key, name in EXTRA_STATS if stats.get(key)
            ]
            style_ref = self.src.ref(STYLE, f'$["{mould}"][?(@.styleId=={identifier})]')
            effect_refs = [
                style_ref, level_ref,
                self.char_ref(f"$.character_level[{len(self.role['character_level']) - 1}]"),
                self.src.ref(MODULE, "generateResonateSwitchBlock"),
                cube["source_refs"][0],
            ]
            focus = []
            for tag in fields(style.get("tag"), "#"):
                name = {"998": "默认", "999": "综合"}.get(tag)
                if name is None:
                    attribute = self.lookup(attributes, tag, STYLE, style_ref["path"]) or {}
                    name = attribute.get("name", tag)
                    effect_refs.append(self.src.ref(ATTRIBUTES, f'$["{tag}"]'))
                focus.append({"code": int(tag), "name": name})
            text = " · ".join(
                f"{mod['name']} {mod['value']:+g}{'%' if mod['unit'] == 'percent' else ''}" for mod in modifiers
            )
            if focus:
                text = f"{'、'.join(tag['name'] for tag in focus)}\n{text}"
            effect = entry("调频效果", text, refs=effect_refs, kind="resonance_pattern_effect",
                           style_id=identifier, modifiers=modifiers, focus_tags=focus)
            children = [entry("调频等级", f"{core_level} 级", refs=[level_ref], level=core_level), effect]
            if cost:
                children.append(cost)
            item = entry(style["name"], refs=[style_ref, level_ref], children=children,
                         kind="resonance_pattern", style_id=identifier, cube=cube, unlocked_at=style["level"])
            if (cube["shape"] or {}).get("icon"):
                icon = cube["shape"]["icon"]
                self.with_media(item, [asset(f"{'mk_' if cost else ''}{icon}.png", "pattern_cube", "调频主块图")])
            rows.append(item)
        return rows

    def insight_materials(self):
        return [
            self.with_media(
                self.material_entry(f"洞悉 {raw['rank'] - 1}", raw["consume"], f"$.character_rank[{index}].consume"),
                [asset(f"dongxi_da_00{raw['rank'] - 1}.png", "insight_icon", "洞悉图标")],
            )
            for index, raw in enumerate(self.role["character_rank"]) if raw["consume"]
        ]

    def resonance_materials(self):
        return [
            self.material_entry(f"共鸣 {raw['talentId']} 级", raw["consume"], f"$.character_talent[{index}].consume")
            for index, raw in enumerate(self.role["character_talent"]) if raw["consume"]
        ]

    def dossiers(self, kind):
        skins = {skin["id"]: skin.get("characterSkin") or skin["name"] for skin in self.role["skin"]}
        rows = defaultdict(list)
        story_index = 0
        for index, row in enumerate(self.role.get("character_data") or []):
            if row["type"] != kind:
                continue
            path = f"$.character_data[{index}]"
            title = plain(row["title"]).replace("\n", " ") or "艺术品介绍"
            details = dict(record_id=row["id"], skin_id=row["skinId"], name_en=row["titleEn"],
                           valuation=row["estimate"], number=row["number"])
            name_en = plain(row["titleEn"])
            if kind == 2:
                estimate = plain(row["estimate"])
                code, separator, value = estimate.partition("#")
                currency = {"1": "雨滴", "2": "利齿子儿"}.get(code) if separator else None
                valuation_text = estimate or "无估值"
                amount = None
                valuation_refs = [self.char_ref(f"{path}.estimate")]
                if currency:
                    valuation_refs.append(self.src.ref(MODULE, "generateItemInfo"))
                    if re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                        amount = float(value) if "." in value else int(value)
                        valuation_text = f"{value}{currency}"
                    else:
                        valuation_text = f"{value}（{currency}）"
                item = entry(title, name_en, refs=[self.char_ref(path)], children=[
                    entry("单品估值", valuation_text, refs=valuation_refs,
                          kind="collection_valuation", amount=amount, currency=currency),
                    self.text_entry("单品文案", row["text"], self.char_ref(f"{path}.text"), kind="collection_flavor"),
                ], **details)
                images = []
                if row.get("icon"):
                    images.append(asset(f"Belonging-{row['icon']}.png", "collection_art", "单品图"))
                if currency:
                    images.append(asset(f"value-{code}.png", "valuation_icon", currency))
                self.with_media(item, images)
            else:
                item = self.text_entry(title, row["text"], self.char_ref(path), **details)
                caption = " · ".join(filter(None, (name_en, plain(row["estimate"]))))
                if caption:
                    item["text"] = f"{caption}\n\n{item['text']}"
            if kind == 3:
                story_index += 1
                self.with_media(item, [
                    asset("Bg_wh_02.png", "story_frame", "文化档案底图"),
                    asset(f"tu{story_index}.png", "story_art", "文化档案配图"),
                ])
            rows[row["skinId"]].append(item)
        if kind != 2:
            return [item for group in rows.values() for item in group]
        return [entry(skins.get(skin_id, "初始衣着"), children=items, skin_id=skin_id) for skin_id, items in rows.items()]

    def voices(self):
        skins = {str(skin["id"]): skin.get("characterSkin") or skin["name"] for skin in self.role["skin"]}
        groups = defaultdict(list)
        seen = {}

        def transcript(value):
            return plain(re.sub(r"#[0-9.]+\|?", "", value or ""))

        source_rows = self.role.get("character_voice") or []
        records = [
            {"source_ref": self.char_ref(f"$.character_voice[{index}]"), "raw": raw,
             "transcripts": {lang: transcript(raw[field]) for lang, field in VOICE_FIELDS.items() if raw.get(field)}}
            for index, raw in enumerate(source_rows)
        ]
        rows = sorted(enumerate(source_rows),
                      key=lambda row: (row[1]["skins"] or "", row[1]["sortId"]))

        def attach_recordings(item, indices):
            # One displayed line can represent several events and skins.
            events = defaultdict(list)
            for i in indices:
                if event := source_rows[i].get("eventName"):
                    events[event].append(i)
            for event, matched in events.items():
                skin_ids = sorted({skin for i in matched for skin in (source_rows[i].get("skins") or "").split("#") if skin})
                self.with_media(item, [
                    asset(expected_voice_filename(event, language), "voice_recording", label, language=language,
                          event_name=event, record_indices=matched, skin_ids=skin_ids)
                    for label, language in PAGE_AUDIO.items()
                ], media_type="audio")

        for index, raw in rows:
            # The page filters identical Simplified Chinese lines with the same title before grouping by clothing.
            key = (raw["name"], re.sub(r"#[0-9.]+\|?", "", raw.get("content") or ""))
            if not key[1]:
                attach_recordings(records[index], [index])
                continue
            if key in seen:
                seen[key]["data"]["record_indices"].append(index)
                continue
            skin_id = str(raw.get("skins") or "").split("#", 1)[0]
            group = skins.get(skin_id, skin_id) if skin_id and skin_id[-2:] not in ("01", "02") else "初始衣着"
            languages = records[index]["transcripts"]
            subtitle = f"\n\n英语　{languages['英']}" if languages.get("英") else ""
            item = entry(
                raw["name"], languages["简中"] + subtitle, refs=[self.char_ref(f"$.character_voice[{index}]")],
                event=raw.get("eventName"), clothing=raw.get("skins"), unlock_condition=raw.get("unlockCondition"),
                kind="voice", transcripts=languages, record_indices=[index],
            )
            seen[key] = item
            groups[group].append(item)
        for item in seen.values():
            attach_recordings(item, item["data"]["record_indices"])
        return records, [entry(group, children=items) for group, items in groups.items()]

    def udimo(self):
        shapes = {}
        variants = {}
        for index, skin in enumerate(self.role["skin"]):
            if not (reference := skin.get("alternateSpine")):
                continue
            shapes[reference] = None
            # generateUdimo displays one image per model basename, even when several outfits share it.
            shape = reference.rsplit("/", 1)[-1]
            name = skin.get("characterSkin") or skin["name"]
            if shape not in variants:
                variants[shape] = {
                    "shape": shape,
                    "label": "初始尤提姆形象" if index == 0 else f"{name}尤提姆形象",
                    "primary_skin_id": skin["id"],
                    "outfits": [],
                }
            variants[shape]["outfits"].append({
                "skin_id": skin["id"], "name_zh": name, "is_initial": index == 0,
                "shape_reference": reference, "source_ref": self.char_ref(f"$.skin[{index}].alternateSpine"),
            })
        item = entry(
            "尤提姆设定", plain(self.params.get("udimo")),
            refs=[self.char_ref("$.skin")] + ([self.param_ref("udimo")] if self.params.get("udimo") else []),
            shape_references=list(shapes), variants=list(variants.values()),
        )
        return [self.with_media(item, [
            asset(f"Spine_static-{variant['shape']}.png", "udimo_portrait", variant["label"],
                  shape=variant["shape"], skin_id=variant["primary_skin_id"])
            for variant in variants.values()
        ])]

    def wilderness(self):
        dialogs = self.role.get("room_character_dialog")
        if not dialogs:
            return []
        options = self.src.record(OPTIONS) or {}
        episodes = (self.src.record(EPISODES) or {}).get("id", {})
        interactions = sorted(
            enumerate(self.role["room_character_interaction"]),
            key=lambda row: (row[1].get("relateHeroId") or 0) + (row[1].get("faithDialog") or 0),
        )
        buildings = []
        rows = []
        for index, raw in interactions:
            path = f"$.room_character_interaction[{index}]"
            if building_id := raw.get("buildingId"):
                title = f"Data:Room building/{building_id}.json"
                building = self.src.record(title) or {}
                if building.get("id") == building_id:
                    item = entry(building["name"], refs=[self.char_ref(f"{path}.buildingId"), self.src.ref(title, "$")],
                                 kind="interactive_building", building_id=building_id)
                    buildings.append(self.with_media(item, self.item_images(building, "Item_building-")))
                else:
                    self.src.issue(self.title, f"{path}.buildingId", f"荒原建筑 {building_id} 未能匹配")
            if not (dialog_id := raw.get("dialogId")):
                continue
            identifier = str(dialog_id)
            steps = self.lookup(dialogs, identifier, self.title, f"{path}.dialogId")
            if not steps:
                continue
            step_ids = {str(step["stepId"]) for step in steps}
            parts = []
            for step_index, step in enumerate(steps):
                step_path = f'$.room_character_dialog["{identifier}"][{step_index}]'
                choices = []
                for code in fields(step.get("selectIds")):
                    option_id, target = fields(code, "#")
                    choice = self.lookup(options, option_id, self.title, f"{step_path}.selectIds") or {}
                    if target not in step_ids:
                        self.src.issue(self.title, f"{step_path}.selectIds", f"选项 {option_id} 指向不存在的台词步骤 {target}")
                    choices.append(entry(f"选项 · {choice.get('content') or option_id}", f"跳至第 {target} 步",
                                         refs=[self.src.ref(OPTIONS, f'$["{option_id}"]')], option_id=option_id,
                                         next_step=int(target)))
                parts.append(entry(f"第 {step['stepId']} 步", plain(step["content"]), refs=[self.char_ref(step_path)],
                                   children=choices, dialog_id=int(identifier), step_id=step["stepId"],
                                   speaker=step.get("speaker"), next_step=step.get("nextStepId")))
            counterpart = raw.get("relateHeroId")
            if counterpart == self.id:
                counterpart = raw["heroId"]
            refs = [self.char_ref(path)]
            context = []
            images = []
            if raw.get("faithDialog", 0) >= 1000:
                context.append("满信赖度")
            if steps and steps[0].get("speakerType", 0) > 0:
                context.append("魔精训练特殊事件")
            if counterpart:
                title = f"Data:Char/{counterpart}.json"
                actor = self.src.record(title) or {}
                if actor and actor.get("id") == counterpart:
                    context.append(f"与{actor['name']}对话")
                    refs.append(self.src.ref(title, "$.name"))
                    images = self.item_images({**actor, "icon": f"{counterpart}01"}, "HeadIconSmall-",
                                              linked_character_id=counterpart)
                else:
                    self.src.issue(self.title, path, f"联动角色 {counterpart} 未能匹配")
            condition = raw.get("conditionStr") or ""
            if match := re.fullmatch(r"EpisodeFinish=(\d+)", condition):
                episode = self.lookup(episodes, match[1], self.title, f"{path}.conditionStr")
                if episode:
                    context.append(f"通关 {episode} 后解锁")
                    refs.append(self.src.ref(EPISODES, f'$.id["{match[1]}"]'))
            item = entry(f"对话 {identifier}", " · ".join(context), refs=refs, children=parts,
                         dialog_id=int(identifier), linked_character_id=counterpart or None, condition=condition)
            rows.append(self.with_media(item, images))
        if buildings:
            rows.insert(0, entry("可互动建筑", children=buildings))
        return rows

    def birthday(self):
        month, day = self.role["roleBirthday"].split("/")
        return [entry(
            f"{int(month)} 月 {int(day)} 日", refs=[self.char_ref("$.roleBirthday")],
            children=[entry(f"签到 {index + 1}", plain(text), refs=[self.char_ref("$.desc")])
                      for index, text in enumerate(fields(self.role.get("desc")))],
        )]

    def illustrations(self):
        return [self.with_media(entry(name, refs=[self.param_ref("剧情立绘")], filename=name),
                                [asset(name, "story_illustration", "剧情立绘")])
                for name in fields(self.params.get("剧情立绘"), "\n")]

    def supplement(self):
        rows = []
        raw = self.params.get("官设补充", "")
        ref = self.param_ref("官设补充")
        main_article = (r"\{\{主条目\|(?P<article>[^|{}]+?)(?:\{\{!\}\}(?P<label>[^|{}]+))?"
                        r"(?:\|(?P<heading>[^|{}]+))?\}\}")
        template = r"\{\{\s*(?P<template>info|官设补充)\s*\|"
        blocks = re.finditer(template + "|" + FILE_LINK + "|" + main_article, raw, re.S)

        def add_text(fragment):
            if description := plain(fragment):
                lines = [re.sub(r"^\*\s*", "- ", line) for line in description.splitlines()]
                text = re.sub(r"''([^']+)''", r"*\1*", "\n".join(lines))
                rows.append(entry("补充说明", text, refs=[ref]))

        cursor = 0
        for block in blocks:
            if block.start() < cursor:
                continue
            add_text(raw[cursor:block.start()])
            cursor = block.end()
            if template_name := block["template"]:
                end = wiki_template_end(raw, block.start())
                if end is None:
                    self.src.issue(self.name, ref["path"], f"{template_name}模板未闭合")
                    add_text(raw[block.start():])
                    cursor = len(raw)
                    break
                cursor = end
                body = raw[block.end():end - 2]
                if template_name == "info":
                    body = re.sub(r"\{\{cb\|([^{}]+)\}\}", r"（\1）", body)
                    urls = re.findall(r"\[(https://[^\]\s]+)\]", body)
                    description = plain(re.sub(r"\[(https://[^\]\s]+)\]", "", body))
                    text = "\n".join([description, *(f"<{url}>" for url in urls)])
                    rows.append(entry("官设文字", text, refs=[ref], links=urls))
                    continue
                params = named_wiki_params(body, "|")
                indices = sorted({int(match[1]) for key in params if (match := re.fullmatch(r"(?:标题|内容)(\d+)", key))})
                children = [
                    self.text_entry(plain(params.get(f"标题{index}")) or f"官设文字 {index}",
                                    params.get(f"内容{index}"),
                                    self.param_ref(f"官设补充.内容{index}"))
                    for index in indices
                ]
                post = params.get("帖子", "")
                url = f"https://t.bilibili.com/{post}" if post.isdecimal() else ""
                rows.append(entry("官设补充", f"<{url}>" if url else "", refs=[ref],
                                  children=children, kind="official_supplement", links=[url] if url else []))
            elif block["article"]:
                article = block["article"].strip()
                page, _, fragment = article.partition("#")
                label = (block["label"] or article).strip()
                heading = (block["heading"] or "主条目").strip()
                rows.append(entry(heading, label, refs=[ref], kind="wiki_cross_reference", page=page, fragment=fragment))
            else:
                filename = block[2].replace("{{PAGENAME}}", self.name)
                link = next((option[5:] for option in fields(block[3]) if option.startswith("link=")), "")
                label = "私人物件图" if filename.startswith("私人物件-") else "官方介绍图"
                text = f"{filename}\n<{link}>" if link else filename
                item = entry(label, text, refs=[ref], filename=filename, link=link)
                rows.append(self.with_media(item, [asset(filename, "official_illustration", label)]))
        add_text(raw[cursor:])
        if self.page_appendix:
            appendix = re.sub(r"\{\{cb\|([^{}]+)\}\}", r"（\1）", self.page_appendix)
            appendix = re.sub(r"\{\{Item\|([^{}]+)\}\}", r"物品 \1", appendix)
            appendix = re.sub(r"^=+\s*(.*?)\s*=+$", r"\1", appendix, flags=re.M)
            rows.append(entry("角色页附录", plain(appendix), refs=[self.src.ref(self.name, "角色模板之后")],
                              kind="wiki_appendix", source_wikitext=self.page_appendix))
        return rows

    def skill_versions(self, sections):
        """Keep one definition per missing ID, with all source contexts attached."""
        def walk(rows):
            for row in rows:
                yield row
                yield from walk(row.get("entries", []))

        current = [node for _, _, roots in sections for node in walk(roots)]
        known = {n["data"]["skill_id"] for n in current if n.get("kind") == "skill_variant"}
        uses = defaultdict(list)
        origins = defaultdict(list)
        facets = self.role.get("character_destiny_facets_consume") or {}

        def link(identifier, path, relation, **context):
            if identifier and int(identifier) and int(identifier) not in known:
                links = origins if relation == "source" else uses
                info = {"relation": relation, "source_ref": self.char_ref(path), **context}
                if info not in links[int(identifier)]:
                    links[int(identifier)].append(info)

        for node in current:
            data = node.get("data", {})
            if data.get("replaces_skill_id"):
                link(data["replaces_skill_id"], node["source_refs"][0]["path"], "source",
                     to_skill_id=data["skill_id"])
            if node.get("kind") not in ("euphoria_effect", "reshape_effect"):
                continue
            is_reshape = node["kind"] == "reshape_effect"
            path = node["source_refs"][0]["path"].removesuffix(".desc")
            context = {"facet_id": data["facet_id"], "level": data["level"],
                       "stage": "reshape" if is_reshape else "euphoria"}
            field = "exchangeSkill" if is_reshape else "exchangeSkills"
            for pair in data["skill_replacements"]:
                link(pair["to_skill_id"], f"{path}.{field}", "replacement",
                     from_skill_id=pair["from_skill_id"], **context)
                link(pair["from_skill_id"], f"{path}.{field}", "source",
                     to_skill_id=pair["to_skill_id"], **context)
            for key, code in data.get("skill_groups", {}).items():
                for branch, group in enumerate(fields(code, ",")):
                    for token in fields(group):
                        link(token.split("#")[-1], f"{path}.{key}", "slot", field=key, branch=branch, **context)
            device = data.get("fight_device", {})
            for key in ("skill1", "skill2", "uniqueSkill", "powerSkill", "specialPowerSkill"):
                for code in fields(device.get(key)):
                    link(code.split("#")[0], f"{path}.fight_device.{key}", "device", field=key, **context)

        # The Wiki selects one ordinary device card per slot. Other references
        # do not, by themselves, prove that a card can be played or ranked up.
        for code in fields(self.role.get("activeSkill")):
            slot, _, forms = code.partition("#")
            for branch, form in enumerate(fields(forms, ",")):
                for position, identifier in enumerate(fields(form, "#"), 1):
                    if identifier.isdecimal() and int(identifier) not in uses:
                        link(identifier, "$.activeSkill", "unverified", slot=int(slot), branch=branch, position=position)
        for identifier in self.role.get("skill", {}):
            if int(identifier) not in uses and int(identifier) not in origins:
                link(identifier, f'$.skill["{identifier}"]', "unverified")
        for identifier, links in origins.items():
            uses[identifier].extend(links)

        groups = defaultdict(list)
        unverified = "原始配置中的其他技能（生效条件待核对）"
        pending = []
        for identifier, bindings in uses.items():
            refs = []
            for binding in bindings:
                if binding["source_ref"] not in refs:
                    refs.append(binding["source_ref"])
            raw = self.role.get("skill", {}).get(str(identifier))
            if raw:
                ref = self.char_ref(f'$.skill["{identifier}"]')
            else:
                title = f"Data:Skill/{identifier}.json"
                raw = self.src.record(title, report_missing=False)
                ref = self.src.ref(title, "$")
            if not raw or raw.get("id") != identifier:
                self.src.issue(self.title, refs[0]["path"], f"技能 {identifier} 缺少匹配的定义，生效情况待核对")
                pending.append({"skill_id": identifier, "bindings": bindings, "resolution_status": "missing_definition"})
                continue

            variant = self.ability(raw, ref, *refs, label="技能")
            details = variant["data"]
            details["bindings"] = bindings
            details["resolution_status"] = "unverified" if bindings[0]["relation"] == "unverified" else "explicit"
            variant["title"] = raw.get("name") or "未命名技能"
            if details["rank"]:
                variant["title"] += f" · {details['rank']} 星"
            if not variant["entries"][0]["text"]:
                self.src.issue(self.title, refs[0]["path"], f"技能 {identifier} 的源效果说明为空")
                details["resolution_status"] = "missing_description"
                variant["entries"][0]["kind"] = "missing_description"
                variant["entries"][0]["title"] = "源效果说明为空，待核对"

            # Keep numeric identifiers out of the reader-facing headings.
            headings = defaultdict(list)
            for item in bindings:
                if item["relation"] == "source":
                    continue
                if item["relation"] == "unverified":
                    headings.setdefault(unverified, [])
                    continue
                title = "流变" if item["stage"] == "reshape" else "狂想"
                title += " · " + facets[str(item["facet_id"])]["name"]
                if item["relation"] == "device":
                    title += " · 术具"
                if item["level"] not in headings[title]:
                    headings[title].append(item["level"])
            group = " / ".join(
                f"{title} · 等级 {'、'.join(map(str, levels))}" if levels else title
                for title, levels in headings.items()
            ) or "替换前的技能定义"
            groups[group].append(variant)

        # Distinguish the source of equal-name, equal-rank versions without
        # inferring unlock thresholds from the order or suffix of a skill ID.
        locations = defaultdict(list)
        for section, _, roots in sections:
            for root in roots:
                if section == "portraits" and root.get("title", "").startswith("塑造 "):
                    label = root["title"]
                elif section == "skills":
                    label = root["title"] if root.get("kind") == "skill_set" else "基础技能"
                elif section == "passives":
                    label = root["title"]
                else:
                    continue
                for node in walk([root]):
                    if node.get("kind") == "skill_variant":
                        locations[node["data"]["skill_id"]].append(label)
        result = []
        for title, variants in groups.items():
            totals = Counter(v["title"] for v in variants)
            for v in variants:
                bindings = v["data"]["bindings"]
                labels = list(dict.fromkeys(label for b in bindings for label in locations.get(b.get("from_skill_id"), [])))
                if labels:
                    v["data"]["source_locations"] = labels
                    if totals[v["title"]] > 1:
                        v["title"] += "（原技能见" + "、".join(labels) + "）"
                if title == unverified and "position" in bindings[0]:
                    v["title"] += f"（栏位 {bindings[0]['slot']} 的第 {bindings[0]['position']} 条配置）"
            totals = Counter(v["title"] for v in variants)
            seen = Counter()
            for v in variants:
                label = v["title"]
                if totals[label] > 1:
                    seen[label] += 1
                    v["title"] += f"（记录 {seen[label]}）"
            note = "配置顺序仅供核对，实战启用条件和阶数尚未确认。" if title == unverified else ""
            result.append(entry(title, note, children=variants, kind="skill_version_group"))
        return result, pending

    def build(self):
        self.src.record("模板:角色数据", wiki=True)
        self.src.record(MODULE, wiki=True)
        skills = self.skills()
        base_section = [entry("SET A", refs=[self.src.ref(OVERWRITE, f"Char/{self.id}.activeSkill_set_1")],
                              children=skills, kind="skill_set")] if "1" in self.skill_sets else skills
        reshapes = self.portrait_reshapes()
        identity, profile = self.profile()
        voice_records, voices = self.voices()
        sections = [
            ("profile", "基础资料", profile),
            ("skills", self.params.get("skillTitle") or "神秘术", [*base_section, *self.skill_variations()]),
            ("passives", "传承", self.passives()),
            ("portraits", "塑造流变" if reshapes else "塑造", [*self.portraits(), *reshapes]),
            ("euphoria", "狂想", self.destiny()),
            ("stats", "属性", self.stats()),
            ("resonance", "共鸣", self.resonance()),
            ("patterns", "共鸣调频", self.patterns()),
            ("insight-materials", "洞悉素材", self.insight_materials()),
            ("resonance-materials", "共鸣素材", self.resonance_materials()),
            ("collections", "单品", self.dossiers(2)),
            ("stories", "文化", self.dossiers(3)),
            ("voices", "语音", voices),
            ("udimo", "尤提姆", self.udimo()),
            ("wilderness", "荒原对话", self.wilderness()),
            ("birthday", "生日签到", self.birthday()),
            ("illustrations", "剧情立绘", self.illustrations()),
            ("supplement", "补充", self.supplement()),
        ]
        versions, pending = self.skill_versions(sections)
        if versions:
            sections.insert(5, ("skill-versions", "技能版本补充", versions))
        if special := self.special_mechanisms():
            sections.insert(2, special)
        document = {
            "schema": DOCUMENT_SCHEMA,
            "source_snapshot": self.src.root.name,
            "character": identity,
            "voice_records": voice_records,
            "pending_skill_definitions": pending,
            "sections": [{"key": key, "title": title, "entries": entries} for key, title, entries in sections if entries],
            "unresolved": self.src.issues,
            "sources": self.src.sources,
        }
        bind_document(document, self.src.media_catalog)
        return document


def render_markdown(document):
    char = document["character"]
    lines = [f"# {char['name']} / {char['name_en']}", ""]
    if char.get("is_online") is False:
        lines.extend(["> **未实装参考档案** · 当前快照标记为未实装。版本收录和技能配置不代表正式服可用。", ""])

    def write_entry(item, indent=0):
        margin = " " * indent
        lines.append(f"{margin}- **{item['title']}**")
        paragraph_labels = item.get("data", {}).get("paragraph_labels", ())
        for index, text_line in enumerate(item["text"].splitlines()):
            if item.get("kind") == "voice" or "step_id" in item.get("data", {}):
                text_line = text_line.replace("<", "&lt;").replace(">", "&gt;")
            text_line = re.sub(r"(?<=[\w%】）)])\*(?=[+-]?\d)", r"\\*", text_line)
            if index < len(paragraph_labels):
                text_line = f"**{paragraph_labels[index]}** {text_line}"
            lines.append(f"{margin}  {text_line}" if text_line else "")
        for child in item.get("entries", []):
            write_entry(child, indent + 2)
        for key, title in (("images", "图片"), ("audio", "音频")):
            links = item.get("media", {}).get(key, [])
            labels = dict.fromkeys(link["label"] for link in links if link.get("source_ref"))
            if labels:
                label_text = " · ".join(labels)
                lines.extend([f"{margin}  - **{title}**", f"{margin}    {label_text}"])

    for section in document["sections"]:
        lines.extend([f"## {section['title']}", ""])
        for item in section["entries"]:
            write_entry(item)
        lines.append("")
    if document["unresolved"]:
        lines.extend(["## 待核对", ""])
        for issue in document["unresolved"]:
            lines.append(f"- `{issue['source']}` `{issue['path']}` · {issue['message']}")
        lines.append("")
    lines.extend(["## 来源与修订", "", f"- 角色编号 {char['id']}"])
    if snapshot := document.get("source_snapshot"):
        lines.append(f"- 采集快照 {snapshot}")
    for title in [*char["profile_sources"], MODULE, EXTRA_MODULE]:
        source = document["sources"].get(title)
        if not source:
            continue
        details = [f"修订 {source['revision']}"]
        if source["revision_timestamp"]:
            details.append(f"修订时间 {source['revision_timestamp']}")
        if source["fetched_at"]:
            details.append(f"采集时间 {source['fetched_at']}")
        lines.append(f"- `{title}` · {' · '.join(details)}")
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True,
                        help="具体快照目录，或自动选择最新快照的 huiji 上级目录")
    parser.add_argument("--output-dir", type=Path, required=True, help="角色文档输出目录")
    parser.add_argument("--media-index", type=Path, help="按内容哈希建立的媒体位置索引")
    parser.add_argument("--character", action="append", metavar="角色名",
                        help=f"指定灰机角色页名称，可重复使用，默认生成{DEFAULT_CHARACTER}")
    args = parser.parse_args()
    try:
        raw_root = resolve_raw_snapshot(args.raw_root)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"使用采集快照 {raw_root}", flush=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    names = list(dict.fromkeys(args.character or [DEFAULT_CHARACTER]))
    snapshot = Snapshot(raw_root, names, media_locations=args.media_index)
    scopes = character_scopes(snapshot)
    ids = snapshot.record(CHAR_MAP)["name"]
    for name in names:
        if name not in ids:
            parser.error(f"角色映射缺少 {name}")
        scope = scopes[ids[name]]["scope"]
        if scope in {"placeholder", "reused"}:
            print(f"跳过 {name}（{ids[name]}），属于占位或复用记录。")
            continue
        output = args.output_dir if scope == "official" else args.output_dir / "reference/characters"
        output.mkdir(parents=True, exist_ok=True)
        actor = snapshot.for_character()
        actor.record(f"Data:Char/{ids[name]}.json")
        document = CharacterDocument(actor, name).build()
        stem = f"{document['character']['id']}-{name}"
        for suffix, text in [
            ("json", json.dumps(document, ensure_ascii=False, indent=2) + "\n"),
            ("md", render_markdown(document)),
        ]:
            path = output / f"{stem}.{suffix}"
            path.write_text(text, encoding="utf-8", newline="\n")
            print(path.resolve())
        print(f"{name}生成 {len(document['sections'])} 个栏目，{len(document['unresolved'])} 项待核对。")


if __name__ == "__main__":
    main()
