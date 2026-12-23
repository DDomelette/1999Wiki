from types import SimpleNamespace

import pytest

from scripts import audit_huiji_character_documents as audit_module
from scripts.build_huiji_character_document import (
    BATTLE_TAGS, CHAR_MAP, character_scopes, online_flag, render_markdown,
)


def classify(*roles):
    pages = {CHAR_MAP: {"id": {str(role["id"]): role["name"] for role in roles}}}
    pages.update({f"Data:Char/{role['id']}.json": role for role in roles})
    return character_scopes(SimpleNamespace(record=pages.get))


APPLE = {"id": 3028, "name": "APPLe", "nameEng": "APPLe", "isOnline": "1",
         "skinId": 302801, "skin": [{"id": 302801, "spine": "302801_apple"}],
         "activeSkill": "1#30280111|2#30280121", "exSkill": 30280131}
COPY = {**APPLE, "id": 3999, "name": "残留影像", "isOnline": "0", "skinId": 399901,
        "skin": [{"id": 399901, "spine": "302801_apple"}]}


def test_reused_identity_is_audited_even_when_copy_precedes_original():
    result = classify(COPY, {"id": 9998, "name": "???", "isOnline": 0}, APPLE,
                      {"id": 3029, "name": "斯奈德", "isOnline": "0", "character_voice": [{"audio": 1}]})
    assert result[3028] == {"scope": "official", "matches": []}
    assert result[3999]["scope"] == "reused"
    assert result[3999]["matches"] == [{"id": 3028, "name": "APPLe",
                                       "fields": ["nameEng", "activeSkill", "exSkill", "skin.spine"]}]
    assert result[9998]["scope"] == "placeholder"
    assert result[3029]["scope"] == "reference"


@pytest.mark.parametrize("changes", [
    {"isSP": True}, {"oriHeroId": 3028}, {"character_voice": [{"audio": 1}]},
    {"character_data": [{"id": 1}]}, {"skin": []}, {"activeSkill": "1#1234"},
    {"exSkill": 0}, {"nameEng": "Other"},
])
def test_incomplete_or_conflicting_evidence_keeps_reference(changes):
    assert classify(APPLE, {**COPY, **changes})[3999]["scope"] == "reference"


def test_partial_matches_from_different_characters_cannot_be_combined():
    other = {**APPLE, "id": 8, "name": "乙", "activeSkill": "1#2"}
    result = classify({**APPLE, "exSkill": 1}, other, COPY)
    assert result[3999]["scope"] == "reference"


def test_online_and_sp_records_survive_even_a_full_match():
    for is_sp in (False, True):
        alternate = {**COPY, "isOnline": 1, "isSP": is_sp, "oriHeroId": 3028 if is_sp else 0}
        assert {s["scope"] for s in classify(APPLE, alternate).values()} == {"official"}


def test_missing_online_flag_cannot_silently_exclude_a_character():
    with pytest.raises(ValueError, match="实装标记"):
        online_flag({"id": 1})


def test_reference_banner_does_not_claim_a_release_or_beta_origin():
    doc = {"character": {"id": 3029, "name": "斯奈德", "name_en": "Schneider",
                         "profile_sources": [], "is_online": False, "release_version": "1.0"},
           "sections": [], "unresolved": [], "sources": {}}
    text = render_markdown(doc)
    assert "未实装参考档案" in text and "内测" not in text
    doc["character"]["is_online"] = True
    assert "未实装参考档案" not in render_markdown(doc)


def test_audit_skips_reused_record_and_limits_battle_tags_to_online(monkeypatch, tmp_path):
    roles = [APPLE, COPY, {"id": 3029, "name": "斯奈德", "isOnline": 0}]
    pages = {CHAR_MAP: {"id": {str(r["id"]): r["name"] for r in roles}},
             BATTLE_TAGS: {"103": {"id": "103", "tagName": "治疗", "typeid": "3"}}}
    pages.update({f"Data:Char/{r['id']}.json": {**r, "battleTag": "103"} for r in roles})
    snapshot = SimpleNamespace(
        record=pages.get, index_characters=lambda names: None, for_character=lambda: snapshot,
        offsets={("data_pages.jsonl", name): {} for name in pages}, sources={k: {} for k in pages},
    )

    def character(actor, name):
        assert name != "残留影像"
        role = next(r for r in roles if r["name"] == name)
        return SimpleNamespace(id=role["id"], params={}, role=role, skill_sets={},
                               build=lambda: {"sections": [], "unresolved": []})

    monkeypatch.setattr(audit_module, "CharacterDocument", character)
    monkeypatch.setattr(audit_module, "render_markdown", lambda doc: "正文")
    emitted = []
    report = audit_module.audit(tmp_path, snapshot=snapshot,
                                on_document=lambda *args: emitted.append(args[-1]["scope"]))
    assert emitted == ["official", "reference"]
    assert report["battle_tag_catalog"][0]["characters"] == ["APPLe"]
    assert [role["status"] for role in report["roles"]] == ["generated", "reused", "reference"]
    assert "复用记录 1 条" in audit_module.render_report(report)
    emitted.clear()
    subset = audit_module.audit(tmp_path, snapshot=snapshot, selected_ids=[3029, 3029],
                                on_document=lambda *args: emitted.append(args[-1]["scope"]))
    assert emitted == ["reference"]
    assert subset["selected_ids"] == [3029] and not subset["unmapped_data_pages"]
    assert "本次选取 1 条记录" in audit_module.render_report(subset)
    for ids in ([3999], [3028, 999], []):
        with pytest.raises(ValueError):
            audit_module.audit(tmp_path, snapshot=snapshot, selected_ids=ids)
