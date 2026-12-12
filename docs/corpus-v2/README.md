# Corpus v2 · 全量档案、检索与知识图谱

更新于 2026-12-13 · 角色档案修复分支 `codex/character-dossier-p0-p1` · 已完成角色档案第二版，下一步盘点心相和材料。

这份 README 记录当前判断和下一个值得验证的问题。目录名、字段和阶段顺序都可以随样本调整。做完一项工作，补上可复查的结果。改变方向时，简记原因和受影响的数据，移走过时的待办。详细机制和历史数据留在各自的记录中。

## 现在从哪里开始

| 进度 | 内容 | 查阅入口 |
| --- | --- | --- |
| 已迁入 | 角色档案导出、19 位角色的三组复核样本、机制审计、两批技能替换切片实验 | [档案与建模备忘](../../temp/character_document_test/res1999_2026120223/README.md) · [角色审计](../../temp/character_document_test/res1999_2026120223/audit/character-mechanism-audit.md) |
| 已生成 | `res1999_2026120223/build-001` 共 141 份角色 Markdown 和 141 份配套 JSON，另有 1 条占位记录。 | 打开数据盘该批次下的 `README.md` 查看角色目录，`audit/` 查看核对结果 |
| 接下来 | 盘点心相和材料的来源、身份、数量和缺项。各找一个能和角色互相引用的样本，验证从原始字段到档案再到切片的全过程。 | [现有快照读取](../../src/huiji_rag/source.py) · [角色生成器](../../scripts/build_huiji_character_document.py) |
| 待验证 | 全量生成与增量更新、跨类关联、新检索、图谱查询 | 下文的目录和例题是初步方案 |

第一轮先核实三件事。角色档案里引用的心相、消耗的材料能否找到独立记录？同名或不同形态能否分开？从答案中的数值能否回到对应版本的来源字段？这些结果决定下一步的存储结构。

## 文件放在哪里

Git 保存代码、字段规则、本体定义、测试和少量可复核样本。原始快照和各次全量构建放在共享数据盘。多个工作树可以读取同一快照，每次写入独立的构建目录。下列本机路径都是示例，脚本通过参数或本机配置选择根目录。

| 位置 | 用途 |
| --- | --- |
| `~/.codex/worktrees/corpus-v2/1999Wiki/` | 本工作树，在仓库根目录运行命令 |
| `D:/1999Wiki/data/huiji/res1999_2026120223/` | 本轮固定的灰机快照。媒体沿用快照相对路径和哈希 |
| `D:/1999Wiki/data/processed/corpus-v2/` | 新语料构建、诊断和实验结果。现有 Git 规则已忽略 |
| `D:/1999Wiki/data/processed/huiji/` | 旧检索的构建目录，保留原有 `active_build.v1.json` 和回退版本 |
| `temp/character_document_test/` | 早期实验与已跟踪的历史样本。新增全量输出放入上面的新数据目录 |

### 仓库内的分工

以下按职责规划，有现成实现的先复用。新模块在有实际内容时再建。

```text
scripts/                     生成、审计、构建索引等命令入口
src/corpus/                  快照读取、解析、实体关联、渲染、切片与校验
src/rag/                     现有检索，保留作比较基线
src/rag_v2/                  新检索实验和证据组织
src/knowledge_graph/         预留图谱适配，先评估已有分支
config/corpus/               字段映射、分类、切片规则
config/ontology/             实体类型、关系、限定条件与约束
docs/corpus-v2/              本 README、设计取舍与验证记录
tests/fixtures/corpus_v2/    小型回归样本及预期结果
eval/                        固定题集和验收标准，新增文件需检查 Git 忽略规则
```

### 数据盘上的一次构建

快照名标记抓取批次，构建号标记加工批次。游戏实装版本属于实体自身。例如 `3.1版本` 与快照名、构建号分别保存。下图是规划布局，首批只有角色档案、结构化数据、目录、清单和审计结果。

```text
corpus-v2/<快照名>/build-001/
├── README.md              本批可查阅的档案目录和覆盖范围
├── manifest.json          来源修订和哈希、代码提交、规则与格式版本、各类数量及校验结果
├── documents/             完整 Markdown 档案，日常查阅从这里开始
├── entities/              结构化 JSON，保存原字段、实体标识、关联及来源
├── chunks/                父块与子块 JSONL，供检索和展开
├── chunk_previews/        由同批实际切片渲染的 Markdown 核对稿
├── relations/             有证据的关系、待核实候选和歧义原因
├── indexes/               BM25 索引、向量任务及对应集合清单
├── graph/                 图谱导出、节点与证据映射
├── audit/                 字段覆盖、缺项、异常与版本差异
└── evaluation/            本次查询、召回证据与评测结果
```

前四类目录按内容类型分子目录，先试 `characters/`、`psychubes/`、`materials/`。后续视数据增加衣着、状态、机制、组织、剧情和活动。档案文件名沿用「编号-原名」，例如 `characters/3149-双生舞伶.md`。同一快照更换规则时另建批次。记录改动涉及哪些实体和切片后，再决定需要重建哪些索引。

## 从原始数据到可引用的答案

1. **保留来源。** 从 `data_pages.jsonl`、`wikitext.jsonl` 和资源清单解析。页面目录 `pages.jsonl` 留给采集校验。区分源数据缺项、未解析、仅供展示、未切片和未入索引。
2. **一次解析，多种视图。** 实体数据同时支持完整档案、按业务对象切片和关系提取。Markdown 便于人工复盘。切片核对稿和检索输入使用同一批记录。技能按配置、分支、阶数展开，心相增幅和材料获取各自确定边界。
3. **分开身份和版本。** 实体标识由来源命名空间与稳定原始编号确定，保留原名和别名。技能版本记录栏位、阶数、分支和生效条件。切片 ID 与实体 ID、图谱节点 ID 单独映射，调整切片粒度后仍能回查同一个实体。
4. **区分检索和展示。** `search_text` 面向召回，`text` 作为回答证据。`source_fields`、`source_refs` 留给后端筛选和回查。默认只把可读证据和必要引用交给模型，保留玩家关心的数值、条件和版本。
5. **按证据建关系。** 记录主体、关系、对象、条件、原字段路径和修订。区分已证实、推断和待核实。仅有同名或相邻排版时保留候选。先验证「角色消耗材料」「技能提供同阶选项」「塑造改变某个分支」等关系。

## 用问题检验设计

| 玩家问题 | 预期取得的证据 |
| --- | --- |
| 告死鸟哪个版本出的？ | 该角色自己的实装日期与版本，能和 SP 形态、其他角色区分 |
| 诺谛卡有什么技能？洞悉以后变了什么？ | 技能组概览，比较时取洞悉前后两套配置，按栏位和分支展开。替换样本仍缺初始配置父块 |
| 复燃再燃怎么获得，什么时候能用？ | 分开提供生成条件、回合结束熔炼与解锁条件 |
| 哪些角色洞悉要用某种材料？ | 按材料反查全部角色、洞悉阶段和数量，能回到每条消耗记录 |
| 毒队大多是什么种类的牌？ | 先明确队伍范围、形态与计数单位，再遍历去重统计。只有部分召回时说明覆盖范围 |

先用同一批问题比较旧链路和新方案。单字段优先精确查找，语义问题尝试 BM25 和向量检索，需要上下文时沿父子块展开，跨实体或统计问题再用关系查询与程序计算。对比证据覆盖、串角色或串版本、引用准确性以及查询开销。新索引和向量集合独立构建，验证通过后另行决定如何切换与回退。

已有 `codex/knowledge-graph` 分支保留了角色、组织与来源证据实验，详见该分支的 `docs/knowledge-graph/2026-10-21-g11-implementation-report.md`。接入前先核对依赖旧切片编号的节点，验证重新切片后是否仍能找到对应关系和原文。

## 角色档案复核 · 2026-12-13

经确认，本次更新沿用 `res1999_2026120223/build-001` 的查阅路径。用 `manifest.json` 中的代码提交、脚本哈希和 `document_schema` 区分两次构建。当前格式为 `huiji-character-document/v2`。

| 数据 | 如何读取 |
| --- | --- |
| 角色身份 | `character` 分开存放星级、灵感、创伤类型、角色类别、实装标记、日期和版本。版本名保持字符串。原页无日期时保留空值，版本收录不能推断已经实装。SP 形态用 `original_character_id` 关联原版，保留 `stat_share` 原值，暂不解释共享范围。 |
| 技能版本 | 从 `euphoria_effect` 或 `reshape_effect` 的 `skill_replacements` 按目标编号查找 `skill_variant`。角色内的补充定义在 `skill-versions`，`bindings` 列出原字段、分支编号、引用等级和替换方向。多条记录可共用定义。原技能出处只说明该编号出现在哪些配置。 |
| 特殊配置 | 星锑的 6 条技能定义能定位到狂想分支下的术具。回声谣 3 条、赫多涅 4 条记录只有配置依据，标为 `unverified`，不计入实战可用卡牌。缺页保存在 `pending_skill_definitions` 或原替换条目。 |
| 状态 | `status` 使用状态编号。遇到同名多义且无法确定编号时，`status_reference` 保存各候选及其原始路径。建图时不要自动连接所有候选。 |
| 语音 | `voice_records` 保留源顺序、原始字段和分语种文本，包括简中为空的记录。合并展示的 `voice` 用从零开始的 `record_indices` 回查本份 JSON。跨批次应依据角色、音频编号和源修订重新定位。 |

### 全量生成和检查

在本工作树根目录运行下面的命令，选择新的空目录。脚本一次读取快照索引，按角色核对来源、技能覆盖和原始语音，写入后回读 JSON 并比对 Markdown。核对记录在输出目录的 `audit/review.md`，详细结果在 `audit/verification.json`。旧检索索引、历史抽样和图谱不会随之重建。

```powershell
$raw = 'D:/1999Wiki/data/huiji/res1999_2026120223'
$out = 'D:/1999Wiki/data/processed/corpus-v2/res1999_2026120223/build-002'
python -B -X utf8 -m scripts.build_huiji_character_corpus --raw-root $raw --output-dir $out
```

本次 141 份档案保留 7,743 条原始语音，正文合并展示 6,008 条。狂想和流变分别有 1,809 和 24 个不同的替换目标，效果均能回查。仍需留意部分替换前的技能定义或说明缺失、同名状态歧义、资源清单缺项。校验覆盖本地证据和结构，不验证实战启用条件。

## 交接记录 · 2026-12-12

从 [dev-claw 的 PR #14](https://github.com/DDomelette/1999Wiki/pull/14) 对应提交 `7ad4ba4` 迁入代码、测试与样本，沿用原路径。[早期数据结构规格](../superpowers/specs/2026-10-27-dev-claw-data-structure-upgrade-spec.md) 保留当时的技能分层设计。这里记录后续的验证结果和调整。

| 从哪里看 | 目前能核对什么 |
| --- | --- |
| [卡牌类型](../../temp/character_document_test/res1999_2026120223/character_document_samples_10_card_types/README.md) · [形态与洞知](../../temp/character_document_test/res1999_2026120223/character_document_samples_sp/README.md) · [术具](../../temp/character_document_test/res1999_2026120223/character_document_samples_fight_device/README.md) | 角色原名及版本、卡面和效果标识、洞知消耗、交感能量牌的配置与动态生成 |
| [机制审计脚本](../../scripts/audit_huiji_character_documents.py) · [审计数据](../../temp/character_document_test/res1999_2026120223/audit/character-mechanism-audit.json) | 本轮复查角色索引 142 条，其中 141 份可生成、1 条占位。14 个机制标签覆盖 68 位角色，共 75 条关联。档案能生成仍可能存在媒体缺项 |
| [30 个名称的代表角色与抽查重点](../../tests/fixtures/corpus_v2/character_review_cases.jsonl) | 从本地 `mechanism_review` 提取，按角色编号和战斗标签逐条核对。每行的 `focus` 是抽查方向，角色实际归属看审计数据和对应快照 |
| [替换切片脚本](../../scripts/build_huiji_skill_replacement_samples.py) · [5 人问答核对](../../temp/character_document_test/res1999_2026120223/skill_replacement_samples/问答核对.md) · [10 人样本](../../temp/character_document_test/res1999_2026120223/skill_replacement_samples_10/README.md) | 复现 5 人样本的 47 个父块和 154 个子块，以及 10 人样本的 71 个父块和 206 个子块。两批有重叠，按批次比较 |

**标签同名时保留原编号。** 当前快照的 30 个战斗标签名称对应 32 个在用编号。「输出」有 `101` 和 `116`，「辅助」有 `102` 和 `117`。原抽查按名称选取，覆盖了 `101` 和 `117`。按编号验收时还要补 `116` 和 `102`。37 的狂想里有洞知咒语，查技能机制与查基础战斗标签应分开处理。

**重建与归档的差异。** 两批重建的父块与原记录一致。子块保留了原引用，新增 `showTag` 和 `effectTag` 的来源路径，编号、检索文本和问答正文一致。5 人核对稿的介绍和目录另有复杂度标注。比较时按块编号和字段核对，历史文件保持原样。

### 用现有脚本复查

在本工作树根目录运行 PowerShell。下面的例子写入独立临时目录，避免覆盖已归档的样本。

```powershell
$raw = 'D:/1999Wiki/data/huiji/res1999_2026120223'
$out = Join-Path ([System.IO.Path]::GetTempPath()) ("corpus-review-" + [guid]::NewGuid())
python -B -X utf8 -m scripts.build_huiji_character_document --raw-root $raw --output-dir "$out/characters" --character 诺谛卡 --character 赫多涅
python -B -X utf8 -m scripts.build_huiji_skill_replacement_samples --raw-root $raw --output-dir "$out/mixed" --sample-set mixed
python -B -X utf8 -m scripts.audit_huiji_character_documents --raw-root $raw --output-dir "$out/audit"
Write-Output $out
```

角色脚本按指定名字导出，审计脚本逐角色检查并写报告。首批全量导出取本次审计中 `status=generated` 的所有原名，逐个传入 `--character`，按后缀分放 Markdown 和 JSON。保留斯奈德和残留影像两条 `isOnline=0` 记录，跳过缺少普通页的 `9998`。10 个索引外数据页另列，其中维尔汀是独立普通页，后续可单独设计。

首批复核修正了 14 份官设补充中被嵌套模板打断的段落，以及红弩箭一张带 `File:` 前缀的剧情立绘。旧样本保留历史结果。还需留意曲娘的传承替换缺页、残留影像的分类和物品、5 个原页缺少实装日期，以及部分媒体在资源清单中没有匹配项。全量多类别导出入口、正式新索引和图谱接入仍待实现。
