from scripts.build_huiji_character_document import CharacterDocument, render_markdown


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
    character.title = f"Data:Char/{character.id}.json"
    character.role = role
    character.statuses = {}
    character.buff_types = {}
    character.character_ids = {"洛佩拉": 3102}
    character.src = Source()
    return character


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
