import pytest

from scripts.audit_huiji_character_documents import coverage_gaps
from scripts.build_huiji_character_corpus import resolve_path

from scripts.build_huiji_character_document import (
    EXTRA,
    EXTRA_MODULE,
    CharacterDocument,
    character_extra_fields,
    file_title,
    render_markdown,
    wiki_params,
)


class Source:
    def __init__(self):
        self.issues = []

    @staticmethod
    def ref(source, path):
        return {"source": source, "path": path}

    def issue(self, source, path, message):
        self.issues.append((source, path, message))


def make_character(role):
    character = object.__new__(CharacterDocument)
    character.id = role["id"]
    character.name = role.get("name", "诺谛卡")
    character.title = f"Data:Char/{character.id}.json"
    character.role = role
    character.statuses = {}
    character.buff_types = {}
    character.extra = {}
    character.wiki_extra = {}
    character.character_ids = {"洛佩拉": 3102}
    character.src = Source()
    return character


def test_voice_records_keep_translations_and_unlocks_after_grouping():
    char = make_character({"id": 1, "skin": [], "character_voice": [
        {"name": "初遇", "sortId": 1, "skins": "101", "content": "<朋友。>#2|", "encontent": "<My friend.>",
         "audio": 10, "unlockCondition": "A"},
        {"name": "初遇", "sortId": 2, "skins": "103", "content": "<朋友。>", "encontent": "Friend!",
         "audio": 11, "unlockCondition": "B"},
        {"name": "待机", "sortId": 3, "skins": "", "content": "", "audio": 12},
    ]})
    records, groups = char.voices()
    assert [item["raw"] for item in records] == char.role["character_voice"]
    assert records[1]["transcripts"]["英"] == "Friend!"
    assert records[1]["source_ref"] == char.char_ref("$.character_voice[1]")
    assert len(groups) == 1
    voice, = groups[0]["entries"]
    assert voice["data"]["record_indices"] == [0, 1]
    assert voice["text"] == "<朋友。>\n\n英语　<My friend.>"
    doc = {"character": {"id": 1, "name": "甲", "name_en": "A", "profile_sources": []},
           "sections": [{"title": "语音", "entries": groups}], "unresolved": [], "sources": {}}
    assert "&lt;My friend.&gt;" in render_markdown(doc)


def test_ambiguous_status_does_not_pick_first_definition():
    char = make_character({"id": 1})
    char.statuses = {"护盾": [{"id": 512, "desc": "第一种"}, {"id": 513, "desc": "第二种"}]}
    note, = char.status_notes("{{s|护盾}}")
    assert note["kind"] == "status_reference"
    assert [o["status_id"] for o in note["data"]["candidates"]] == [512, 513]
    assert "status_id" not in note["data"]
    resolved, = char.status_notes("{{s|护盾}}", "513#700")
    assert resolved["data"]["status_id"] == 513
    assert resolved["source_refs"][0]["path"] == '$["护盾"][1]'


def test_versions_preserve_multiple_levels_and_explicit_device_conditions():
    char = make_character({"id": 1, "character_destiny_facets_consume": {"11": {"name": "分支"}},
                           "skill": {"13": {"id": 13, "name": "术具技能", "skillEffect": 113}},
                           "skill_effect": {"113": {"id": 113, "desc": "配置效果"}},
                           "activeSkill": "1#10#14"})
    pages = {"Data:Skill/12.json": {"id": 12, "name": "传承", "skillEffect": 112},
             "Data:Effect/112.json": {"id": 112, "desc": "完整效果"}}
    char.src.record = lambda name, **kw: pages.get(name)
    nodes = [{"kind": "skill_variant", "data": {"skill_id": 10}}]
    for level in (1, 2):
        nodes.append({"kind": "euphoria_effect", "source_refs": [char.char_ref(f"$.facet[{level}].desc")],
                      "data": {"facet_id": 11, "level": level, "fight_device": {"skill1": "13#2#1"},
                               "skill_replacements": [{"from_skill_id": 10, "to_skill_id": 12}]}})
    groups, pending = char.skill_versions([("euphoria", "狂想", nodes)])
    skills = [n for g in groups for n in g["entries"]]
    assert [n["data"]["skill_id"] for n in skills] == [12, 13]
    assert [u["level"] for u in skills[0]["data"]["bindings"]] == [1, 2]
    assert skills[0]["entries"][0]["text"] == "完整效果"
    assert skills[1]["data"]["bindings"][0]["field"] == "skill1"
    assert pending[0]["skill_id"] == 14


def test_a_status_named_device_cannot_satisfy_the_device_check():
    char = make_character({"id": 1, "fight_device": {"id": 42}})
    char.params = char.skill_sets = {}
    assert coverage_gaps(char, [{"kind": "status", "title": "术具"}], {}) == ["术具配置"]


def test_evidence_path_must_match_an_existing_record():
    data = {"levels": [{"level": 120}], "1": [{"styleId": 2, "name": "测"}]}
    assert resolve_path(data, '$["1"][?(@.styleId==2)].name') == "测"
    assert resolve_path(data, "$.levels[0].level") == 120
    with pytest.raises(ValueError):
        resolve_path(data, "$.levels[?(@.level==180)]")
    with pytest.raises(KeyError):
        resolve_path(data, "$.role")


def test_insight_skill_selectors_keep_the_two_branches_distinct():
    character = make_character({
        "id": 3120,
        "activeSkill": "1#31200201|2#31200211",
        "exSkill": 0,
        "character_rank_replace": {
            "skill": "1#31200111|2#31200121,31200161#31200162#31200163,31200151#31200152#31200153",
            "exSkill": 31200131,
        },
        "skill": {
            "31200121": {"id": 31200121, "name": "象牙或犄角之门"},
            "31200131": {"id": 31200131, "name": "神圣之尤伊克"},
            "31200162": {"id": 31200162, "name": "献身于裂隙", "skillRank": 2},
            "31200152": {"id": 31200152, "name": "编织于光中", "skillRank": 2},
        },
    })
    effect = character.text_entry(
        "塑造效果", "{{sk|2<1>}}在咒语各阶生效<br>{{sk|2&lt;2&gt;}}持续回合提升至4<br>{{sk|3}}",
        character.char_ref("$.skill_ex_level[3].desc"),
    )
    assert effect["text"] == "【献身于裂隙】在咒语各阶生效\n【编织于光中】持续回合提升至4\n【神圣之尤伊克】"
    first, second, ultimate = effect["data"]["skill_references"]
    assert [first["skill_id"], second["skill_id"], ultimate["skill_id"]] == [31200162, 31200152, 31200131]
    assert (first["slot"], first["branch"], first["skill_set"], first["display_skill_rank"]) == (2, 1, "insight_replacement", 2)
    assert (second["slot"], second["branch"], second["skill_set"], second["display_skill_rank"]) == (2, 2, "insight_replacement", 2)
    assert first["group_skill_ids"] == [31200161, 31200162, 31200163]
    assert second["group_skill_ids"] == [31200151, 31200152, 31200153]
    assert ultimate["reference_type"] == "ultimate"
    assert character.char_ref("$.character_rank_replace.skill") in effect["source_refs"]
    assert character.char_ref("$.character_rank_replace.exSkill") in effect["source_refs"]


def test_slot_rank_encoding_and_explicit_character_references():
    character = make_character({
        "id": 3149,
        "activeSkill": "1#31490111#31490121|2#31490131#31490141",
        "skill": {
            "31490111": {"id": 31490111, "name": "原子汇能"},
            "31490121": {"id": 31490121, "name": "聚合射线"},
            "31490131": {"id": 31490131, "name": "解限超频"},
            "31490141": {"id": 31490141, "name": "迈向群星"},
        },
        "passive_skill": [
            {"id": 31490170, "skillLevel": 0, "name": "先觉"},
            {"id": 31490171, "skillLevel": 1, "name": "匙饵与泪珠"},
        ],
    })
    effect = character.text_entry(
        "塑造效果", "{{sk|11}}{{sk|12}}{{sk|21}}{{sk|22}}{{sk|0|3149}}{{char|洛佩拉}}",
        character.char_ref("$.skill_ex_level[1].desc"),
    )
    assert effect["text"] == "【原子汇能】【聚合射线】【解限超频】【迈向群星】【匙饵与泪珠】【洛佩拉】"
    assert not character.src.issues


def test_markdown_keeps_formula_asterisks_visible():
    doc = {
        "character": {"name": "诺谛卡", "name_en": "Nautika", "id": 3120, "profile_sources": []},
        "sections": [{"title": "塑造", "entries": [{"title": "效果", "text": "比例提升至*27.5%，恢复比例提升至*50%"}]}],
        "sources": {}, "unresolved": [],
    }
    assert r"比例提升至\*27.5%，恢复比例提升至\*50%" in render_markdown(doc)


@pytest.mark.parametrize(
    "skill_id,rank,show_tag,effect_tag,card_type,effect_type,card_asset,effect_asset",
    [
        (31200161, 1, 5, 2, "反制", "攻击", "Attribute_5.png", "Attribute_2.png"),
        (31200161, 1, 7, 8, None, "特殊咒语", "Attribute_7.png", "Attribute_11.png"),
        (31200161, 1, 12, 101, None, None, "Attribute_12.png", "Attribute_101.png"),
        (6270005, 0, 0, 0, "薪血", None, "Blood_tex2.png", None),
    ],
)
def test_skill_type_labels_follow_each_badge(
    skill_id, rank, show_tag, effect_tag, card_type, effect_type, card_asset, effect_asset,
):
    character = make_character({
        "id": 3120,
        "skill_effect": {"1": {"id": 1, "showTag": show_tag, "effectTag": effect_tag, "desc": "技能效果。"}},
    })
    character.extra = {}
    character.with_media = lambda item, images: {**item, "media": {"images": images}}
    skill = {"id": skill_id, "name": "神秘术", "skillRank": rank, "skillEffect": 1}
    variant = character.ability(skill, character.char_ref("$.skill"))
    data = variant["data"]
    assert (data["show_tag"], data["effect_tag"]) == (show_tag, effect_tag)
    assert (data["card_type"], data["effect_type"]) == (card_type, effect_type)
    assert character.char_ref('$.skill_effect["1"].showTag') in variant["source_refs"]
    assert character.char_ref('$.skill_effect["1"].effectTag') in variant["source_refs"]
    card_badge = next(img for img in character.skill_card(variant) if img["role"] == "type_badge")
    assert card_badge["filename"] == card_asset
    assert card_badge["label"] == (f"卡面类型标识（{card_type}）" if card_type else "卡面类型标识")
    effect_badges = [img for img in variant["media"]["images"] if img["role"] == "effect_badge"]
    assert [img["filename"] for img in effect_badges] == ([effect_asset] if effect_asset else [])
    if effect_asset:
        assert effect_badges[0]["label"] == (f"效果类型标识（{effect_type}）" if effect_type else "效果类型标识")


def test_extra_fields_use_current_wiki_table_with_legacy_fallback():
    char = make_character({"id": 3066})
    char.name = "37"
    char.extra = {"role": "旧说明", "energy42": "0#20#1"}
    char.wiki_extra = character_extra_fields(
        """
        --[=[ ['37'] = { ['qteSkAbility'] = 99 } ]=]
        return {
            ['他人'] = { ['qteSkAbility'] = 100 },
            [37] = {
                ['role'] = [=[当前说明 {{s|弱点洞穿}}]=],
                ['SPList'] = { ['role'] = '别的值' },
                ['qteSkCost306601511'] = 1,
            },
        }
        """,
        char.name,
    )
    assert char.extra_field("role") == (
        "当前说明 {{s|弱点洞穿}}", {"source": EXTRA_MODULE, "path": '["37"]["role"]'},
    )
    assert char.extra_field("qteSkCost306601511")[0] == 1
    assert char.extra_field("energy42") == ("0#20#1", {"source": EXTRA, "path": "$.37.energy42"})
    assert "qteSkAbility" not in char.wiki_extra


@pytest.mark.parametrize("ability_offset,point_cost", [(1, 8), (10, 1)])
def test_qte_group_preserves_activation_labels_and_zero_rank(ability_offset, point_cost):
    ids = (1011, 1021, 1021 + ability_offset)
    character = make_character({
        "id": 3159,
        "skill": {str(i): {"id": i, "name": "洞知组", "skillRank": 0, "skillEffect": i} for i in ids},
        "skill_effect": {str(i): {"id": i, "showTag": 1, "desc": "技能效果。"} for i in ids},
    })
    character.name = "佩施塔"
    character.wiki_extra = {"qteSkCost1011": point_cost, "qteSkAbility": 1021}
    character.with_media = lambda item, images: {**item, "media": {"images": images}}
    group = character.skill_group("#".join(map(str, ids)), character.param_ref("extraCard"))
    spell, first, second = group["entries"]
    assert [r["title"] for r in group["entries"]] == ["洞知咒语", "洞知能力Ⅰ", "洞知能力Ⅱ"]
    assert [r["data"]["skill_id"] for r in group["entries"]] == list(ids)
    assert spell["data"]["qte_base_point_cost"] == point_cost
    assert spell["entries"][-1]["text"] == f"洞知点 × {point_cost}"
    assert [r["data"]["qte_ability_index"] for r in (first, second)] == [1, 2]
    images = group["media"]["images"]
    assert images[0]["filename"] == "card000.png"
    assert [i["filename"] for i in images if i["role"] == "star"] == ["Xx2.png"] * 3


def test_official_supplement_keeps_nested_content_and_outer_parameters():
    character = make_character({"id": 3159})
    character.name = "佩施塔"
    character.params, character.page_appendix = wiki_params(
        """{{角色数据
|官设补充={{官设补充|帖子=1264473113945440260
|标题1=一份记录
|内容1=第一段 {{s|弱点洞穿}}
|标题2=一则故事
|内容2=第二段 [[人物|角色]]
}}
|extraCard=31590151#31590152#31590153
}}
附录""", character.name,
    )
    official, appendix = character.supplement()
    assert character.params["extraCard"] == "31590151#31590152#31590153"
    assert "标题1" not in character.params
    assert official["text"] == "<https://t.bilibili.com/1264473113945440260>"
    assert [(r["title"], r["text"]) for r in official["entries"]] == [
        ("一份记录", "第一段 【弱点洞穿】"), ("一则故事", "第二段 角色"),
    ]
    assert appendix["text"] == "附录"


def test_story_illustration_matches_bare_manifest_name_with_file_namespace():
    target = file_title("L2d_static-530201_hnj_p.png")
    assert file_title("File:L2d_static-530201_hnj_p.png") == target
    assert file_title("文件:l2d static-530201 hnj p.png") == target
    assert file_title("L2d_static-530201_hnj_p.webp") != target


def test_info_supplement_keeps_nested_notes_separators_and_following_text():
    character = make_character({"id": 3011, "name": "玛丽莲"})
    character.params, character.page_appendix = wiki_params(
        """{{角色数据
|官设补充={{info|中文翻译{{cb|本站提供}}<br>第一段}}
{{info|衣着 {{!}} Garment<br>第二段[https://t.bilibili.com/123]}}
后记
}}""", character.name,
    )
    translation, garment, after = character.supplement()
    assert translation["text"] == "中文翻译（本站提供）\n第一段"
    assert garment["text"] == "衣着 | Garment\n第二段\n<https://t.bilibili.com/123>"
    assert garment["data"]["links"] == ["https://t.bilibili.com/123"]
    assert after["text"] == "后记"
    assert character.src.issues == []


def test_device_cards_merge_same_id_and_keep_other_extra_cards():
    role = {
        "id": 3149,
        "name": "双生舞伶",
        "fight_device": {"powerSkill": "31446011#2", "specialPowerSkill": "31490201#1"},
        "skill": {},
        "skill_effect": {},
    }
    for skill_id, name, tag in [
        (31446011, "岩交感能量Ⅰ", 14),
        (31490201, "高效转化", 14),
        (31490211, "增幅脉冲", 14),
        (31490301, "其他卡牌", 1),
    ]:
        role["skill"][str(skill_id)] = {"id": skill_id, "name": name, "skillRank": 0, "skillEffect": skill_id}
        role["skill_effect"][str(skill_id)] = {"id": skill_id, "showTag": tag, "desc": "效果"}
    character = make_character(role)
    character.skill_sets = {}
    character.params = {"extraCard": "31490201/31490211/31490301"}
    character.with_media = lambda item, images: item

    extra, device = character.skill_variations()
    assert extra["title"] == "额外卡牌"
    assert [card["title"] for card in extra["entries"]] == ["其他卡牌"]
    assert device["title"] == "术具相关卡牌" and device["kind"] == "fight_device"
    ordinary, special = device["entries"]
    assert ordinary["title"] == "普通交感能量牌"
    assert ordinary["entries"][0]["data"]["quantity"] == 2
    assert special["title"] == "特殊交感能量牌"
    assert [card["title"] for card in special["entries"]] == ["高效转化", "增幅脉冲"]
    merged, extra_only = special["entries"]
    sources = [character.char_ref("$.fight_device.specialPowerSkill"), character.param_ref("extraCard")]
    assert merged["source_refs"] == sources
    assert all(ref in merged["entries"][0]["source_refs"] for ref in sources)
    assert merged["data"]["quantity"] == 1 and merged["text"] == "配置张数 1"
    assert "quantity" not in extra_only["data"]


def test_generated_energy_card_keeps_effect_and_distinguishes_conditions():
    character = make_character({
        "id": 3156,
        "name": "赫多涅",
        "fight_device": {"specialPowerSkill": ""},
        "exSkill": 31560131,
        "passive_skill": [{"name": "先觉", "skillEffect": 31560140}],
        "skill": {
            "31560182": {"id": 31560182, "name": "复燃再燃", "skillEffect": 31560182},
            "31560131": {"id": 31560131, "name": "第十三项壮举", "skillEffect": 31560131},
        },
        "skill_effect": {
            "31560182": {
                "id": 31560182, "showTag": 14,
                "desc": "每回合结束时，熔炼交感能量。<br>初始处于未解锁状态，解锁后使用不消耗行动点",
            },
            "31560140": {"desc": "进入战斗时，在咒语区生成1张{{s|复燃再燃<id:1>}}"},
            "31560131": {"desc": "群体攻击；攻击时若咒语区未持有{{s|复燃再燃}}，则生成1张{{s|复燃再燃}}"},
        },
    })
    character.skill_sets = {}
    character.params = {"extraCard": "31560182"}
    character.with_media = lambda item, images: item

    device, = character.skill_variations()
    card, = device["entries"][0]["entries"]
    assert "quantity" not in card["data"]
    variant, conditions = card["entries"]
    effect = variant["entries"][0]
    assert effect["data"]["paragraph_labels"] == ["熔炼规则", "使用条件"]
    assert effect["text"].splitlines() == [
        "每回合结束时，熔炼交感能量。", "初始处于未解锁状态，解锁后使用不消耗行动点",
    ]
    assert [(row["title"], row["text"]) for row in conditions["entries"]] == [
        ("传承 · 先觉", "进入战斗时，在咒语区生成1张【复燃再燃】"),
        ("至终的仪式 · 第十三项壮举", "攻击时若咒语区未持有【复燃再燃】，则生成1张【复燃再燃】"),
    ]
    assert conditions["entries"][0]["source_refs"] == [
        character.char_ref('$.skill_effect["31560140"].desc'),
    ]
