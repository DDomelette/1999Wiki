# Corpus v2 · 全量档案、检索与知识图谱

更新于 2026-12-25 · 阶段 2 在 `codex/corpus-psychube` 进行。数据盘 `build-006/README.md` 收录 128 件心相和材料引用统计，切片前正文见同批 `audit/body-preview.md`。角色基线仍为 `build-005`。阶段 3 已核对 228 个材料详情页，独立材料档案暂缓生成。

这份 README 记录当前判断和下一个值得验证的问题。目录名、字段和阶段顺序都可以随样本调整。做完一项工作，补上可复查的结果。改变方向时，简记原因和受影响的数据，移走过时的待办。详细机制和历史数据留在各自的记录中。

## 现在从哪里开始

| 进度 | 内容 | 查阅入口 |
| --- | --- | --- |
| 已迁入 | 角色档案导出、19 位角色的三组复核样本、机制审计、两批技能替换切片实验 | [档案与建模备忘](../../temp/character_document_test/res1999_2026120223/README.md) · [角色审计](../../temp/character_document_test/res1999_2026120223/audit/character-mechanism-audit.md) |
| 已生成 | `res1999_2026120223/build-005` 共 139 份正式角色档案和 1 份未实装参考档案。与 `build-004` 相比，282 个档案和媒体文件的内容一致。 | 查看批次下的 `README.md`、`audit/time.md` 和 `audit/comparison.json` |
| 已核对 | 心相索引中有 128 件心相、5 件经验材料、2 件增幅材料、3 条列表范围外记录。128 件心相均可关联升维配置。 | [心相升维解析](../../src/corpus/parsers/psychube.py) · [共用物品解析](../../src/corpus/parsers/material.py) |
| 已接入 | 统一入口支持全量或按编号生成角色、心相档案，支持角色基线比对和心相升维核对。 | [统一入口](../../scripts/build_corpus.py) · [快照读取](../../src/corpus/core/snapshot.py) · [批次清单](../../src/corpus/core/manifest.py) |
| 已核查 | 92 件推荐心相和 1 种共用货币在两个领域的身份与来源一致。数据盘 `reviews/cross-domain-005/README.md` 可按心相或物品反查。 | [登记和依赖](../../src/corpus/core/registry.py) · [交叉核对](../../scripts/audit_corpus_relations.py) |
| 已接入 | 33 个版本。角色与心相分开保存实装日期和版本收录。活动、卡池与剧情见 `reviews/timeline-005/README.md`。 | [日期和版本](../../src/corpus/core/temporal.py) · [版本来源](../../src/corpus/parsers/versions.py) · [时间核对](../../src/corpus/timeline_review.py) |
| 已生成 | `res1999_2026120223/build-006` 共 128 件心相，含 7,680 条逐级成长记录、585 条增幅效果。 | [心相构建](../../src/corpus/psychube_dossier.py) · [关联材料](../../src/corpus/material_dossier.py) · [全量核对](#阶段-2--心相档案) |

第一轮先核实三件事。角色档案里引用的心相、消耗的材料能否找到独立记录？同名或不同形态能否分开？从答案中的数值能否回到对应版本的来源字段？这些结果决定下一步的存储结构。

## 九个阶段的工作计划

每阶段在这里更新进度、验收证据和下一步。分支名和任务拆分可调整。优先复用现有实现，跨阶段的发现可提前记录，只有完成对应验证后才标为完成。通常按阶段提交 PR，有自动检查时等通过再合并。每次构建保留可回退的批次。

| 阶段 | 当前进度 | 建议分支 | 验收重点 |
| --- | --- | --- | --- |
| 0 角色基线 | [已合并 #15](https://github.com/DDomelette/1999Wiki/pull/15) | `codex/character-dossier-p0-p1` | 全量审计、复核样本、来源和媒体可回查 |
| 1 统一处理框架 | 已通过角色回归及心相样本验证 | `codex/corpus-core` | 统一入口复现角色基线，兼容旧命令 |
| 2 心相档案 | 已生成 128 件心相 | `codex/corpus-psychube` | 核对增幅消耗、早期获取途径及跨领域去重 |
| 3 材料与物品 | 已核对 228 页正文与物品列表 | `codex/corpus-material` | 确认新增造像的快照归属，按两种模板和可选栏目设计档案 |
| 4 其他领域 | 已抽查时间字段 | `codex/corpus-mechanics`、`codex/corpus-domains` | 明确覆盖范围，区分缺采和缺解析 |
| 5 切片与关联 | 已有两批替换实验 | `codex/corpus-chunking` | 预览、检索输入及证据对应一致 |
| 6 本体 | 积累候选规则 | `codex/ontology` | 复杂技能和多版本事实可表达 |
| 7 知识图谱 | 已有独立实验 | 先评估 `codex/knowledge-graph` | 多跳结果有证据，可增量更新 |
| 8 RAG 与评测 | 待开发 | `codex/rag-v2` | 固定题集对比，验证答案与附件 |

### 阶段 0 · 角色基线

- [x] 迁入脚本、审计与样本，建立独立工作树、长期记录和数据盘构建目录。
- [x] 核对角色身份、SP 关系、实装字段、技能分支、替换、洞知和术具，分开正式与未实装参考数据。
- [x] 保存媒体哈希绑定及原字段证据。以 `build-002` 的 139 份正式和 1 份参考档案作为本轮回归基线。
- [x] [PR #15](https://github.com/DDomelette/1999Wiki/pull/15) 合并到 `main`，提交 `3d30a85`。本地 298 项相关测试通过，PR 无自动检查。合并后文件树与 `ae17ece` 一致，包含 #14 的 `7ad4ba4` 及其样本。

### 阶段 1 · 统一处理框架

- [x] 建立 `scripts/build_corpus.py`，支持指定快照、输出目录、媒体索引、单个编号、单领域或全部已支持的领域，保留旧入口。未接入的领域明确报错。
- [x] 将快照索引、修订、来源定位、文件哈希和构建清单移到 `src/corpus/core/`。实体共享索引，来源和诊断各自保存。
- [x] 按稳定来源编号登记角色、心相、材料和货币，核查推荐、原版关联及消耗，保留原始字段。
- [x] 统一日期精度、版本编号和时间区间，按领域保留来源、缺项及相对纪年。
- [x] 角色与心相共用[状态文本处理](../../src/corpus/parsers/effects.py)、[媒体绑定](../../src/corpus/dossier_media.py)、来源定位与清单校验。各领域按自己的层级和表格渲染 Markdown。
- [x] 角色解析与规则独立维护。迁移后逐份比对 Markdown、JSON、正式与参考范围及媒体绑定，记录差异和原因。
- [x] 为角色构建提供 `--compare-to`，核验基准文件与原清单后，按路径和 SHA-256 对比 Markdown、实体 JSON、参考档案及两份媒体绑定表。目录、审计报告和构建元数据单独保存。
- [x] 记录页面依赖与缺页，按来源变化增量解析角色。用临时修订快照与同一快照的全量结果核对。

#### 日期与版本 · build-005

角色见 `build-005/audit/time.md`，心相见 `reviews/temporal-psychube/audit/time.md`。两份核对表均可回到同批的结构化记录。心相核对稿覆盖完整索引，阶段 2 另存逐件档案样本。

| 文件 | 使用方式 |
| --- | --- |
| `relations/times.jsonl` | 按 `subject` 关联实体编号，保留 `scope`。`release_date` 取普通页「实装日期」，`version_membership` 在版本模块的角色或心相栏目中按全名匹配。多版本命中时保留 `candidates`，不自动选第一项。角色 `birthday` 只有月日，2 月 29 日记作 `--02-29`。 |
| `relations/versions.json` | 两个领域共用同一份版本目录。记录模块修订、原文行号、主题和日期数组。编号保留字符串，`3.10` 与 `3.1` 分开，`S01`、`S02` 保留前导零。模块顺序用于发现异常，不能推定结束日期。 |
| `audit/dependencies.json` | 从时间记录的 `source_ref.source` 查页面身份、修订、哈希和引用该页的实体。源页修订、抓取、构建日期均不参与游戏日期推算。 |

**问答取值** 告死鸟的实装日期是 `2025-10-09`，收录版本为 `3.1`，而模块为 3.1 记录了 `2025-09-19`。问「哪个版本」和「哪一天」时分别取值。心音墓志铭可回答「收录于 2.8 版本，当前快照未填实装日期」。斯奈德虽收录于 1.0，仍按未实装参考处理。切片按实体编号挂接时间字段，来源和诊断留在元数据中。

**本批覆盖** `模块:Version` 修订 `464742` 共 33 条。140 位角色的生日与收录版本均可定位。139 位正式角色中有 136 位填了实装日期，另三位为《湖边的女人》、纳西索斯和伊芙琳。128 件心相均可定位版本，普通页的实装日期全部为空。模块心相栏另有 7 件材料，按原分类排除。1.7 和 1.8 的模块日期早于 1.6。狩勋女巫红弩箭、格林杜尔的角色页日期为 `2026-09-24`，早于 4.0 的模块日期 `2026-09-26`。上述差异保留原文，等待其他来源核实。

**时间区间与剧情** 数据盘 `reviews/timeline-005/` 有 `README.md`、`timeline.jsonl` 和 `sources.json`。这是对以下三类格式的核对，尚未生成完整活动、卡池或剧情档案。

| 取样范围 | 结果与使用边界 |
| --- | --- |
| 活动数据模板 | 335 条默认字段和 5 条 `_gl` 字段分开保存，共 340 个区间。335 个顺序正常，5 个结束时间早于开始时间。只读取起止字段，商店时间、常驻和不定期说明另行处理。 |
| 征集系统具名卡池行 | 191 行中 184 个区间可比较。7 行保留待核对，其中 3 行以开服或版本更新为条件，2 行跨年未写结束年份，2 行缺年份标题。年标题只在所在表内生效。保留复刻下标、版本标签和行号，未将同名卡池合并。 |
| 剧情时间线节点 | 56 个节点均按图例区分暴雨纪年、阿派朗岛纪年和外界时空反映的年代。`1999+1` 保留起算年和经过年数，暴雨跨度与模糊年代保留原文。节点只用于定位原文，暂未抽取事件关系。 |

日期保留 `raw`、`value`、`precision`、`status`。未给时区则保留当地钟面时间，未给月日则只记到原有精度。区间仅在 `window.status=ok` 时用于范围筛选，还需限定同一时间语境。`reversed`、`incomplete` 和 `incomparable` 分别表示顺序倒置、端点缺失或无法解析、精度或时区条件不可比。剧情纪年不参与游戏开放时间筛选。

**回归记录** `a0c7e5f` 生成角色与心相批次，`a1ef346` 补齐新版卡池表空格、中文文件前缀及带脚注的剧情字段。核对了三个清单共 308 个文件的大小与哈希。349 项相关测试和 1 项本地快照回归测试通过。增量与全量的时间记录、版本目录和核对表一致，心相升维 `review.json` 与上一批一致。

#### 实体与依赖 · build-004

`1dcb009` 对同一快照生成了 `build-004` 和 `reviews/registry-psychube`。角色的 282 个档案和媒体文件与 `build-003` 相同。核对了两个清单的 293 和 6 个输出文件的大小与 SHA-256。新增表单独存放，保持档案正文不变。

| 每批文件 | 用法 |
| --- | --- |
| `relations/entities.jsonl` | `character:3120`、`psych:1548`、`item:2/3` 分别按角色、心相源表、物品类型和编号定位。名称供阅读。`kind` 单独区分心相、经验材料和增幅材料。相同名称不合并，SP 保留独立编号。 |
| `relations/links.jsonl` | `recommends` 取角色的 `equipRec`，`original_character` 取 `oriHeroId`。`consumes` 按实际阶段记录数量及来源，包含章节和父级标题或升维等级。数量属于具体关系。 |
| `relations/README.md` | 只统计该批次的关系。角色侧按 `scope` 分开正式和参考档案。跨领域合计查看 `reviews/cross-domain-004/README.md`。 |
| `audit/dependencies.json` | 由文件及标题反查直接读取者。依据站点、页号、修订和内容哈希判断变化。`version` 为空表示读取过但未找到，后续出现时需要重建。媒体清单及位置表按整表哈希判定。 |
| `audit/rebuild.json` | 仅增量模式生成，列出复用、重建、移除的角色、变动页和全局原因。按每批新目录写出全套成果，保留基准目录。 |

**核对结果** 角色侧登记 140 位角色、92 件推荐心相和 212 种物品。95 位正式角色有 129 条推荐，另有 2 条 SP 原版关联。正式角色有 12,279 条消耗记录，斯奈德另有 78 条。心相侧有 768 条升维消耗，分别记录每个阶段的偏振和货币。两批合并去重后共 490 个实体，其中 93 个编号在两边都出现。共用的「利齿子儿」关联 139 位正式角色、1 位参考角色和 128 件心相。收录范围只涵盖本次实际引用和心相索引，不代表完整的物品目录。

**推荐和来源依赖的区别** 诺谛卡推荐「心音墓志铭」，角色正文读取该心相的数据页来展示增幅说明。升维消耗来自 `模块:Equip/Infobox`，只有心相核对稿使用该模块。仅修改升维配置时无需重新解析诺谛卡。角色依赖表记录 8,250 个来源页查找，其中有 9 个技能页缺失，涉及曲娘、葛天、珐琅眼、回声谣。原始缺项继续保留，不能据此断言对应技能不存在。

**增量的边界** 使用 `--incremental-from` 时先检查同范围基准的档案、媒体表和依赖表。脚本哈希、媒体清单或位置索引变化时保守地全量解析，缺少依赖表的旧批次也会重新解析。校验不通过则停止。即使复用了解析结果，仍需扫描当前快照、更新来源行号与采集信息、重新渲染并校验。快照名或行号变化会改变输出字节。因此 `audit/comparison.json` 里的变更文件数和重新解析的角色数可能不同。心相升维目前按完整核对稿重算。

**回归验证** 318 项相关测试通过，另有 1 项[本地快照对照测试](../../tests/test_corpus_snapshot_rebuild.py)通过。测试在临时副本中修改「诺谛卡的造像」的名称和升维模块内一个稀有度组的货币消耗。只有诺谛卡重新解析，另 139 份复用。128 件心相中有 74 件的升维消耗改变。对同一临时快照做全量构建，282 个档案和媒体文件、两张关系表、依赖表和审计数据均与增量结果一致。

#### 首次回归 · 2026-12-23

`codex/corpus-core` 的 `0e4faef` 通过 308 项相关测试。使用同一快照与媒体位置索引构建 `build-003`，清单记录的代码工作区干净。复查了清单列出的全部 289 个文件的大小和 SHA-256。

| 核对对象 | 结果 |
| --- | --- |
| 相对 `build-002` 的完整档案 | 140 份 Markdown、140 份 JSON 和 2 份媒体表均逐字节相同。角色名单、参考范围、排除项、输入哈希及统计相同。目录和核对报告包含新批次名与日期，新增 `audit/comparison.json`。 |
| 仅选择 3029 | `reviews/core-reference-3029/` 正式档案 0 份，参考档案 1 份。斯奈德的 Markdown、JSON 和参考媒体表与基线一致。 |
| 心相核对 | `reviews/core-psychube-ascension/review.json` 与 `reviews/psychube-ascension/review.json` 解析后相同，仍为 128 件心相、384 个升维阶段。 |

两份 `reviews/` 试跑早于代码提交，追溯时使用各自清单中的脚本哈希。相同结果说明迁移保留了已有数据，旧批次的缺项仍在。正式档案里有 53 份含媒体待核对项，5 份有非媒体待核对项，两组可重叠。详见 `audit/verification.json`。

#### 运行统一入口

从工作树根目录运行。输出目录须为空，并与原始快照分开。以下命令使用不同的目录，重复运行时请更换输出路径。`--all` 当前只包含角色完整档案。`--domain psychube` 默认生成全部心相，可用一个或多个 `--id` 限定范围。仅在显式添加 `--include-materials` 时另建材料档案及双向链接。心相和时间线核对稿通过 `--review` 单独生成。

```powershell
$raw = 'D:/1999Wiki/data/huiji/res1999_2026120223'
$batch = 'D:/1999Wiki/data/processed/corpus-v2/res1999_2026120223'
$media = 'D:/1999Wiki/data/processed/corpus-v2/media/locations.jsonl'

# 按同一快照和媒体索引复查所有角色
python -B -X utf8 -m scripts.build_corpus --all --raw-root $raw --media-index $media --output-dir "$batch/reviews/full-recheck" --compare-to "$batch/build-005"

# 以已登记依赖的批次为基准，自动进行文件对比
python -B -X utf8 -m scripts.build_corpus --all --raw-root $raw --media-index $media --output-dir "$batch/reviews/incremental-recheck" --incremental-from "$batch/build-005"

# 也可以省略 --id 生成整个角色领域
python -B -X utf8 -m scripts.build_corpus --domain character --id 3120 --id 3029 --raw-root $raw --media-index $media --output-dir "$batch/reviews/selected-3120-3029"

# 单独生成心相分类、升维和时间核对稿
python -B -X utf8 -m scripts.build_corpus --domain psychube --review --raw-root $raw --output-dir "$batch/reviews/psychube-recheck"

# 重建带离线图片的心相档案，目录名与位置索引中的 root 对应
$mediaRoots = @('--media-root', "dec=$raw/assets", '--media-root', 'oct=D:/1999Wiki/data/huiji/incremental-20261020/assets')
$har = 'D:/1999Wiki/temp/网页结构/心相-纯洁的棺床.har'
python -B -X utf8 -m scripts.build_corpus --domain psychube --raw-root $raw --media-index $media @mediaRoots --preview-har $har --output-dir "$batch/reviews/psychube-full-recheck"

# 仅复现历史样本范围时使用
python -B -X utf8 -m scripts.build_corpus --domain psychube --raw-root $raw --media-index $media @mediaRoots --preview-har $har --include-materials --output-dir "$batch/reviews/psychube-samples-recheck" `
  --id 1201 --id 1309 --id 1401 --id 1451 --id 1503 --id 1548 --id 1557 --id 1571 --id 1572 --id 1580

# 活动、卡池和剧情纪年核对稿
python -B -X utf8 -m scripts.build_corpus --domain timeline --review --raw-root $raw --output-dir "$batch/reviews/timeline-recheck"

# 只读两个已完成批次，先核对快照和输入哈希，再生成交叉核对稿
python -B -X utf8 -m scripts.audit_corpus_relations --characters "$batch/build-005" --psychubes "$batch/reviews/temporal-psychube" --output-dir "$batch/reviews/cross-domain-recheck"

# 可选的本地回归测试，使用本次完整数据和同版本构建的基准
$env:CORPUS_REGRESSION_BASE = "$batch/build-005"
$env:CORPUS_REGRESSION_PSYCH = "$batch/reviews/temporal-psychube"
$env:CORPUS_REGRESSION_RAW = $raw
$env:CORPUS_REGRESSION_MEDIA = $media
python -B -X utf8 -m pytest -q tests/test_corpus_snapshot_rebuild.py
```

按编号生成时，身份核对仍使用完整名册，档案和标签统计限定在所选角色内。重复编号只生成一次。占位、复用或索引外编号报错，斯奈德仍进入 `reference/characters/`。完整批次和指定编号批次不能直接互比。成功时最后写入 `manifest.json`，对比结果见 `audit/comparison.json`。发现差异时先核查输入哈希和 `generator.script_hashes`，再看增删及变更清单。

### 阶段 2 · 心相档案

- [x] 核对心相、经验材料、增幅材料和列表范围外记录，按模块修订解析升维消耗。
- [x] 核对 128 件心相的实装日期字段和收录版本，保留空值。
- [x] 生成并核验 10 件样本。涵盖印象、属性成长、强化与升维、增幅原文和材料、状态说明、版本、获取途径、图片与角色推荐。
- [x] 保留完整原始记录，共用角色档案的条目和图片绑定结构。核对 6 份独立材料档案的正反向引用。
- [ ] 复查未确认的增幅字段与各级实际消耗，调查早期心相获取途径。如有独立实装日期来源，核实后再补充。
- [x] 生成本快照全部 128 件心相，核对遗漏和同名项，逐件复查角色推荐、升维与增幅引用。
- [ ] 接入跨领域构建前，确认合并时不会重复统计同一条推荐或消耗。

#### 全量心相 · build-006

`c424549` 生成 `entities/psychubes/` 和 `documents/psychubes/` 各 128 份。编号与名称和快照索引一致。3 星 6 件、4 星 5 件、5 星 43 件、6 星 74 件。117 件有 5 档增幅，11 件没有增幅效果记录。56 件可从版本页定位获取途径。129 条角色推荐与 `build-005` 完全一致。

按心相编号去重的材料统计见批次目录和 `manifest.json` 的 `material_usage`。768 条升维消耗、160 条增幅材料适用关系与逐件 JSON 一致。适用关系不表示实际消耗数量。

| 用途 | 名称 | 引用心相数 |
| --- | --- | ---: |
| 20、40、50 级升维，依次对应 | 微频偏振、低频偏振、高频偏振 | 各 128 |
| 强化及升维货币 | 利齿子儿 | 128 |
| 增幅 | 饕餮 | 117 |
| 增幅 | 贪欲 | 43 |

心相索引另列 5 件经验材料，分别为掠影、启寤Ⅰ、启寤Ⅱ、启寤Ⅲ、启寤Ⅳ。该分类来自 `reviews/temporal-psychube/review.json`，与逐件消耗分开统计。

10 份既有样本的心相 JSON 与全量对应文件逐字节一致。批次清单中 353 个文件通过大小和哈希复核，86 张离线图片均可解码，2,419 处图片链接可打开。另有 1,209 处引用保留原始资源标识，暂缺本地预览。

#### 与角色档案共用条目结构 · psychube-samples-006

`64f7431` 生成心相 v4。网页用于确认图片和效果的归属。角色、心相和材料按同一套 [条目渲染逻辑](../../src/corpus/dossier_markdown.py) 展示 `sections[].entries`、子条目和媒体。心相与材料的 Markdown、JSON 分别保存在 `documents/{psychubes,materials}/` 和 `entities/{psychubes,materials}/`。

- 基础资料包含心相身份和画廊。原 `art` 图片移到对应条目的 `media.images`。每档增幅展开增幅效果、直接状态和下一层定义。
- 属性按关键等级列出。强化逐级保留基础属性、单级与累计消耗。每档升维的 `data.materials` 和图片记录对应材料编号及数量。增幅材料保留适用依据。材料详情沿用独立档案。
- 可选参数 `--preview-har` 只读取本地图片响应。原图核对来源哈希，缩略图核对原始资源路径后单独记录 `preview.sha256`、格式及响应序号。两类预览均保存在批次内。位置索引、原图绑定和切片正文保持独立。批次只记录 HAR 摘要，不保存请求头或账号信息。

本批 288 处图片引用中，213 处可离线打开，共 38 个文件。24 处来自原有本地索引，6 处来自 HAR 原图，183 处来自 HAR 缩略图。其余 75 处保留资源名称和来源哈希，包括饕餮、贪欲的图标与立绘。补齐原图后可按同一套哈希绑定重新生成。

已检查 83 个产物的哈希、全部文档链接及图片，核对了 600 条成长记录和 40 条增幅效果。实体登记、关系表及两份切片前正文与 `005` 逐字节一致。另在临时目录验证了 128 件心相和 6 份材料的生成与链接。尚未切片入库。

共用渲染后，81 项角色、心相、媒体和框架测试通过。临时重建的 139 份正式角色和 1 份参考角色与 `build-005` 的 282 个可比文件逐字节一致。以新脚本构建的临时批次作基线，增量与全量对照测试通过。

#### 按 JSON 栏目展开 · psychube-samples-005

`1f7c649` 生成心相 v3、材料 v2。单件 Markdown 依次呈现 `sections[].entries` 和子条目，强化表逐行读取 `record_path`。每档增幅下直接展开「状态说明」及其下一级定义，原始字段在文末折叠。材料反查标题统一为「关联心相」，范围限于本次选取的心相。构建提示、预览缺口和修订清单不写入档案正文。

367 项测试通过。复核 16 份档案、600 行成长数据、25 处直接状态说明和 24 个图片链接。关系明细、原始记录和媒体哈希与 `004` 一致。切片前正文从 JSON 选取，不读取 Markdown 折叠内容。尚未切片入库。

#### 完整字段与关联材料 · psychube-samples-004

数据盘 `D:/1999Wiki/data/processed/corpus-v2/res1999_2026120223/reviews/psychube-samples-004/README.md` 由 `2dbaf18` 生成。每件心相和每种材料各有一份 Markdown 和一份 JSON。点击升维表中的材料名、利齿子儿列名或增幅材料名可打开材料档案，从材料档案可以回到本批引用它的心相。

| 需要查的内容 | 读取位置和含义 |
| --- | --- |
| 完整字段 | `entities/psychubes/` 中的 `psychube.raw` 保留整条原始记录，包括 `equip_skill`、`equip_strengthen`、`equip_break_attr`、零值和空值。`amplification.effects[].record_ref` 指向对应增幅原始行。生效描述仍按模块显示的 `baseDesc` 读取。 |
| 栏目和机制 | [栏目生成](../../src/corpus/psychube_sections.py)沿用角色的 `sections[].entries`、`kind`、`data`、`source_refs` 和 `media`。增幅下挂直接引用的状态。`amplification.related_statuses` 只向下查一层，以 `referenced_by` 标明出处。例子是【洞知点】最多存储 15 点，进入【弱点洞穿】时最多携带 10 点。逐级数值通过 `record_path` 回到 `growth.levels`。 |
| 升维和增幅 | `ascensions[].materials[].entity_id` 和 `amplification.materials[].entity_id` 指向 `manifest.json` 中的 `materials`。`item:1/180001` 等三种偏振及 `item:2/3` 利齿子儿按物品编号登记。`psych:1000` 饕餮、`psych:1001` 贪欲保留源编号，分类为增幅材料。`used_by` 栏目仅回查本批的 60 条升维消耗和 10 条增幅适用关系。强化消耗另查逐级记录，增幅适用关系不推算每档消耗。 |
| 材料来源 | `entities/materials/` 的 `material.raw` 保存原始物品或增幅材料记录。普通物品按 `模块:Item/Infobox` 的规则将简单来源编号关联至 `Data:Jump.json`。当前 4 件物品有获取途径，概率及关卡型来源留待单独核对。 |
| 媒体 | [共用绑定](../../src/corpus/dossier_media.py)为心相和材料分别写出 `media/bindings.jsonl` 和 `media/material-bindings.jsonl`。同一材料在不同档案有独立的 `ref_id`，用 `material_entity_id` 查实体，用 `media_id` 查图片。共 234 + 14 处引用，按哈希合并后 83 张。24 张心相图可离线打开，另外 59 张仅有来源哈希，包括材料、属性图标和星标等。 |
| 切片前正文 | [渲染器](../../src/corpus/psychube_markdown.py)分别输出 `audit/body-preview.md` 与 `audit/material-body-preview.md`。材料正文包括用途、描述和已核实的获取途径。反向列表、图片、来源修订、原始字段及核对信息留在档案中。不要同时索引多种视图。 |

365 项测试通过。复核 69 个产物、16 份原始记录、70 条双向材料引用和全部 Markdown 链接。与 `003` 相比，心相切片前正文、实体登记、关系明细及原有 60 条媒体引用保持一致。`reviews/character-psychube-regression-002` 的 139 份正式角色、1 份参考角色及媒体绑定共 282 个可比较文件，与 `build-005` 逐字节一致。

另在临时目录试跑 128 件心相，得到 7,680 条逐级成长记录和 585 条增幅效果，未发现缺失的来源引用。本批仅留存 10 件样本和关联材料，尚未发布全量心相档案或写入检索库。

#### 双语栏目和切片前正文 · psychube-samples-003

本批由 `8afa7dd` 生成，363 项相关测试通过。复核了 55 个文件、25 个状态跳转、36 个额外属性区间和 24 个离线图片链接。比对 `002` 的 10 份实体 JSON，仅新增栏目标题及其来源、各项状态说明对应的增幅等级。原文、数值、关系表和媒体绑定均保持一致。

- 从 `模块:Equip/Infobox` 的同一修订读取「详情 / Detail」「增幅 / Amplify」「印象 / Impression」「印刻 / Engrave」和「升维素材 / Materials」。`section_titles` 保存英文和来源行。只对模块明确标注限定的心相显示「是否限定　是」，不由此推定获取期限。
- `amplification.statuses[].levels` 按各档 `baseDesc` 中的实际引用填写。Markdown 在首次引用下方显示定义，后续档位通过文内链接回查。以《纯洁的棺床》为例，五档增幅都引用【弱点洞穿】。携带和消耗洞知点是阶段规则，退出该阶段时清空加成是心相效果，切片时两者要能区分。
- Markdown 按基础属性、额外属性、强化消耗和升维素材分别展示。`render_body(doc)` 将关键等级和属性区间转成带心相名的文字，按增幅等级附上相关定义。查询其他等级时从 `growth.levels` 按精确等级读取。媒体统计留在批次目录和核对记录，链接、来源修订及缺页提示不进入正文。
- `audit/body-preview.md` 是 10 件心相的正文预览，供检查上下文。后续仅从实体字段选取入库内容，同一状态可按引用展开，避免重复索引定义。不要将预览、完整档案和审计文件一并入库。本批未执行切片或索引写入。

#### 离线图片 · psychube-samples-002

本批由 `707f74d` 生成，361 项相关测试通过。重新核对了清单中的 54 个文件和全部 Markdown 链接。当下之喜、艺术原子能、科学编舞法、纯洁的棺床各有 6 个可用图片链接，24 张 PNG 均通过解码检查与哈希核验。其余 6 件的 36 处图片引用只有来源哈希，保留名称并标记「暂无本地预览」。与 `001` 相比，10 份实体 JSON、档案正文、关系表和媒体绑定表内容一致。

从 `reviews/psychube-samples-002/README.md` 点击「查看 6 张」，在档案的「图片」栏点击立绘、图标或画廊图片的名称。整批移动时请同时保留 `documents/` 和 `media/previews/` 的相对位置。只复制单个 Markdown 文件会丢失附件。

- [预览导出](../../src/corpus/media_preview.py)复用[位置解析](../../src/corpus/media_index.py)，只从指定的 `--media-root` 读取已绑定的本地 PNG。核对大小、SHA-1、SHA-256 与 PNG 文件头后，用内容 SHA-256 命名，批次内相同图片只保留一份。原始文件移动后，已经生成的预览仍可离线打开。
- 位置索引记录建表时的状态。缺少根目录、资源缺失或校验未通过时，不生成对应的图片链接。补齐文件后刷新位置索引再构建新批次。`manifest.json` 的 `documents[].previews` 记录图片引用编号和批次相对路径，`counts.preview_links` 统计实际链接数。
- [Markdown 渲染](../../src/corpus/psychube_markdown.py)将可读正文和附件分开。后续切片可以调用 `render_body(doc)` 或直接选取 JSON 的语义字段，避免把图片路径和来源修订送入检索文本。问答附件仍按独立的媒体绑定解析。本次未更改线上服务。

#### 首批心相样本 · psychube-samples-001

数据盘 `D:/1999Wiki/data/processed/corpus-v2/res1999_2026120223/reviews/psychube-samples-001/` 中的 `README.md` 提供每件心相的两种视图。`documents/psychubes/` 存可读档案，`entities/psychubes/` 存带来源的结构化档案。由同一份实体数据渲染 Markdown，写入后重新读取 JSON 渲染并逐份对比。`relations/`、`media/` 和 `audit/` 分别记录关系与时间、媒体绑定和校验结果。这批样本还未切片或入库。

| 建议对照阅读 | 重点核对 |
| --- | --- |
| 轻藐、绿毒 | 两件都没有增幅技能。绿毒有额外百分比属性，轻藐没有。 |
| 心驰神往、当下之喜 | 5 星增幅材料、不同版本的获取途径和状态说明。 |
| 第二次生命 | 5 档均有 `baseDesc2`。本次模块只展示 `baseDesc`，额外原文保留在 `amplification.unverified_baseDesc2`，不计入已确认效果。 |
| 心音墓志铭、生者的苦旅 | 分别核对诺谛卡的薪血、告死鸟的电能，以及各级增幅的触发条件。 |
| 艺术原子能、科学编舞法 | 双生舞伶的推荐栏同时指向两件心相。两者各级效果也互相提及，分别保存引用方向和增幅等级。仅《科学编舞法》的 `amplify` 为 5，初始等级和实际消耗待核对。 |
| 纯洁的棺床 | 增幅 1 的「洞知创伤提升」在增幅 2 变为「洞知创伤加成提升」。记录措辞变化，保留各级原文，机制是否改变待核。 |

**计算与取证**

1. [成长解析](../../src/corpus/parsers/psychube_growth.py)核对 `模块:Equip/Infobox` 的公式和区间。以 `Data:Equip effectiveness.json` 的 `ssr` 与 `Data:Equip strengthen cost.json` 的 `attributeRate` 逐级交叉验证。基础属性用千分率计算后向下取整，额外百分比按图鉴的等级区间另列。强化货币逐级计算 `exp × scoreCost ÷ 1000` 并向下取整后累加。升维另计，印刻提供的经验单列。
2. [增幅和关联](../../src/corpus/parsers/psychube_detail.py)保存各级原文、可读文本和相邻差异。`refine_material` 只表示材料适用性，依据为 `useSpRefine` 或材料自身的通用说明。`mentions_psychube` 表示效果提及，具体条件仍见各级原文。`recommends` 只取已上线角色的 `equipRec`，保留独立的 `characterId` 字段。
3. 10 件心相均有收录版本，普通页实装日期均为空。6 件可从对应版本页的「新增心相表格」按全名取得获取途径，另 4 件暂缺。兑换时间、版本日期和实装日期分别处理，获取途径保留历史开放条件。
4. 每件心相有立绘、图标和 4 个画廊图片位置。60 处均匹配到来源哈希，24 处已核对本地文件的大小、SHA-1 和 SHA-256，36 处标记为 `source_only`。正文不写站外地址或本地绝对路径。

**本次复查**　生成代码 `053bd5f`，357 项相关测试通过。复核了清单列出的 30 个文件、600 条逐级成长记录、40 条增幅效果和 30 个升维阶段。7 条推荐与 `build-005` 对应记录一致。共用代码变更后，在 `reviews/character-psychube-regression-001/` 重新生成 139 份正式角色和 1 份参考档案，`audit/comparison.json` 显示 282 个档案和媒体文件均与 `build-005` 一致。

### 阶段 3 · 材料与物品

- [x] 以三种偏振、利齿子儿、饕餮和贪欲验证独立实体、图片绑定和心相反查。覆盖范围限于心相样本内的升维和增幅。
- [ ] 调查货币、角色养成、心相强化与升维、增幅、合成、活动、消耗品和特殊道具。保留多用途与跨类型同号的情况。
- [ ] 按实际来源记录名称、说明、稀有度、图片、配方、关卡掉落、商店兑换及其他获取途径。按角色或心相的具体阶段记录消耗。
- [ ] 用反查材料用途、指定养成阶段和累计花费核验全量档案，避免重复累计和混算不同养成方式。

#### 材料页面核对 · 002

数据盘 `temp/网页结构/材料页面核对-002/结构核对.md` 记录最新结果。补抓的 222 页正好覆盖首轮缺页。228 页按模板和编号去重，225 页与快照数据表的名称和编号一致。爱丝琳、诺格青枝、波泽蒂的造像已取得正文与主图，仍缺旧快照数据，不回填旧批次。

- 221 页使用物品模板。79 页含来源，共 402 行。40 页来源内嵌匣子的「内含」。41 页的配方共 121 项材料及货币，名称和数量与快照一致。143 件造像均有关联角色，十四行诗的造像还列出来源。栏目允许组合。
- 7 页使用心相模板。饕餮、贪欲无印刻栏目。掠影和启寤Ⅰ至Ⅳ的印刻经验依次为 100、400、1,000、4,000、10,000。极频偏振在物品页显示荒原合成来源，但没有展示配方。
- 主图均有抓包响应。曲娘和灰调蓝的关联头像已从页面原图地址补齐，见 `补抓/关联头像-曲娘与灰调蓝.har`。143 个关联头像均与快照原图一致。全部 412 项图片中，399 项原图与快照一致，9 项仅有可用缩略图，3 项缺快照记录，星标有两个同宽版本。全页核查见 `image-audit-supplemented.json`，独立于脚本筛选的 258 张图片。

#### 材料页面核对 · 001

数据盘 `temp/网页结构/材料页面核对-001/` 存放结构核对记录、228 项采集清单和经过筛选的图片 HAR。范围包括物品列表六类材料 220 项、利齿子儿、心相表里的 5 件经验材料和 2 件增幅材料。225 项有快照模板，221 项有核验通过的主图。爱丝琳、诺格青枝、波泽蒂的造像缺少对应快照页。当前不生成独立档案。

- 普通物品已核对分别善恶之果、长青剑、幼龙骨标本、祝圣秘银。来源里的匣子悬浮层有独立的内含清单。直接子栏目与嵌套说明必须分开。极频偏振在心相材料分类内，当前升维记录未引用。
- 心相模板已核对贪欲、掠影。经验材料有印刻经验，增幅材料无此栏目。掠影的实体编号为 999，立绘和画廊取图片字段 1006。
- [离线核对](../../scripts/audit_huiji_material_har.py) 需要 beautifulsoup4。读取根目录及 `补抓/` 中的 HAR，以响应 URL、状态及正文判定覆盖。导出的图片包不含请求头或 Cookie。原始 HAR 留在数据盘。
- [按清单补抓](../../scripts/capture_huiji_material_har.cjs) 使用前端已有的 Playwright 和 Chromium，默认每次最多 20 页。匿名请求遇到 HTTP 403 时停止。手动运行可添加 `--interactive`，由操作人在独立浏览器中处理站点验证。保存成功后按页跳过。补抓后更换核对目录重跑离线命令。

```powershell
$harDir = 'D:/1999Wiki/temp/网页结构'
$raw = 'D:/1999Wiki/data/huiji/res1999_2026120223'
$check = "$harDir/材料页面核对-003"
python -B -X utf8 -m scripts.audit_huiji_material_har --har-dir $harDir --raw-root $raw --output-dir $check
node scripts/capture_huiji_material_har.cjs "$check/capture-plan.json" --list
```

### 阶段 4 · 其他领域

- [ ] P0 优先核对状态、机制、技能与版本。用薪血、洞知、术具等验证条件、触发、资源和技能替换。
- [ ] P1 调查衣着、活动与复刻、卡池、关卡和敌人。P2 再覆盖组织、地点、剧情和时间线。
- [ ] 各领域先盘点现有快照，列出需要补采的页面和字段，再决定独立成档或关联到现有档案。

### 阶段 5 · 切片与跨领域关联

- [ ] 完整档案保留 Markdown 和实体 JSON。切片 JSONL 渲染成可复盘的 Markdown，关系 JSONL 和媒体表独立保存。
- [ ] 按角色概览、技能组、分支与阶数、替换条件、传承与塑造、心相增幅、材料消耗、状态与机制、版本与活动设计切片。
- [ ] 验证父子展开和跨实体引用。检索正文与内部编号、来源、媒体元数据分别管理。用技能总览和洞悉前后比较验证不同的取证范围。

### 阶段 6 · 本体建模

- [ ] 定义角色与形态、技能与版本、状态、机制、心相、物品、衣着、活动、卡池、关卡、敌人和剧情事件的身份边界。
- [ ] 明确拥有、施加、消耗、替换、修改、参与、推荐、合成和实装等关系的方向、范围和约束。保留触发、持续时间、有效版本与证据。
- [ ] 验证同名技能、整组替换、主动选择与自动触发、多形态和队伍归属。区分明确事实、编辑推荐和推断。

### 阶段 7 · 知识图谱

- [ ] 评估已有图谱实验和存储方案，导入稳定实体、别名、带证据的关系和限定条件。未消歧的候选单列。
- [ ] 用双生舞伶的「高效转化」和「聚合射线」验证多跳查询，检查关系方向、循环、悬空引用、重新切片后的证据定位与增量更新。

### 阶段 8 · RAG 重构与评测

- [ ] 先建立固定题集，覆盖单事实、机制、比较、配队、统计、养成、版本、多跳和证据不足的问题。旧检索保留作比较基线。
- [ ] 根据意图、别名、形态和多轮上下文选择精确查询、BM25、向量、结构化查询、图谱或统计聚合，按问题展开和去重证据。
- [ ] 验证数值、条件、出处和不确定性表达。隐藏内部编号及灰机链接，附件按本地哈希解析。比较覆盖率、引用准确性、串版本、延迟和回退能力。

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

快照名标记抓取批次，构建号标记加工批次。游戏版本收录与实体实装日期分别保存。下图为规划布局，切片、索引和图谱等目录按后续阶段建立。

```text
corpus-v2/<快照名>/build-005/
├── README.md              本批可查阅的档案目录和覆盖范围
├── manifest.json          来源修订和哈希、代码提交、规则与格式版本、各类数量及校验结果
├── documents/             完整 Markdown 档案，日常查阅从这里开始
├── entities/              结构化 JSON，保存原字段、实体标识、关联及来源
├── reference/characters/  未实装参考档案，Markdown 和 JSON 放在一起，默认不进入正式角色统计
├── media/bindings.jsonl   正式角色的图片与录音引用，按用途、技能、衣着或录音事件区分
├── reference/media/       参考角色单独的绑定表
├── chunks/                父块与子块 JSONL，供检索和展开
├── chunk_previews/        由同批实际切片渲染的 Markdown 核对稿
├── relations/             实体、引用关系、时间记录 times.jsonl 和版本目录 versions.json
├── indexes/               BM25 索引、向量任务及对应集合清单
├── graph/                 图谱导出、节点与证据映射
├── audit/                 字段覆盖、缺项、异常与版本差异
└── evaluation/            本次查询、召回证据与评测结果
```

档案和实体按内容类型分子目录，先试 `characters/`、`psychubes/`、`materials/`。后续视数据增加衣着、状态、机制、组织、剧情和活动。档案文件名沿用「编号-原名」，例如 `characters/3149-双生舞伶.md`。同一快照更换规则时另建批次。记录改动涉及哪些实体和切片后，再决定需要重建哪些索引。

## 从原始数据到可引用的答案

1. **保留来源。** 从 `data_pages.jsonl`、`wikitext.jsonl` 和资源清单解析。页面目录 `pages.jsonl` 留给采集校验。区分源数据缺项、未解析、仅供展示、未切片和未入索引。
2. **一次解析，多种视图。** 实体数据同时支持完整档案、按业务对象切片和关系提取。Markdown 便于人工复盘。切片核对稿和检索输入使用同一批记录。技能按配置、分支、阶数展开，心相增幅和材料获取各自确定边界。
3. **分开身份和版本。** 实体标识由来源命名空间与稳定原始编号确定，保留原名和别名。技能版本记录栏位、阶数、分支和生效条件。切片 ID 与实体 ID、图谱节点 ID 单独映射，调整切片粒度后仍能回查同一个实体。
4. **区分检索和展示。** `search_text` 面向召回，`text` 作为回答证据。`source_fields`、`source_refs` 留给后端筛选和回查。默认只把可读证据和必要引用交给模型，保留玩家关心的数值、条件和版本。
5. **按证据建关系。** 记录主体、关系、对象、条件、原字段路径和修订。区分已证实、推断和待核实。仅有同名或相邻排版时保留候选。先验证「角色消耗材料」「技能提供同阶选项」「塑造改变某个分支」等关系。

## 共用入口与领域边界 · 2026-12-24

一个构建入口选择快照、批次和处理领域。角色档案、心相档案和心相核对稿共用 `src.corpus.core.snapshot.Snapshot` 和 `resolve_material`。角色生成器保留兼容适配，负责角色专用的 Wiki 页面选择。心相每次重新解析，增量和批次对比参数当前只支持角色。

| 共用能力 | 由各领域决定 |
| --- | --- |
| 快照索引、页面修订、来源引用、媒体绑定、校验和输出批次 | 角色形态和技能替换、心相增幅与升维、材料用途及获取方式 |
| 日期格式、时区、日期精度和空值表达 | 角色或心相实装、卡池开放与结束、活动复刻等时间各自归属的事件 |
| 物品按 `类型/编号` 解析，多个档案可以引用同一物品 | 消耗量、适用条件和证据属于具体阶段的消耗关系，不能写成物品的固定属性 |

实体类型由来源字段和业务规则共同判定。角色和心相可以关联到同一个版本，实装日期仍各自保存。需要跨档案查询的版本、活动或卡池可以独立建模，重复开放用不同的时间区间记录。页面修订时间、快照采集时间与游戏时间分开保存。例如本批「心音墓志铭」页面的实装日期为空，保留缺项，不用修订时间补齐。

### 心相升维核对

本轮核对稿在数据盘 `corpus-v2/res1999_2026120223/reviews/psychube-ascension/`。`README.md` 供人工阅读，`review.json` 保存分类、规则和来源。独立于角色构建 `build-002`，未接入问答索引。

1. 从 `Data:Psych/map.json` 枚举编号。按 `模块:Equip/List` 修订 `220170` 中的 `id < 10000` 确定列表范围，范围外单列。范围内按 `isExpEquip` 和 `isSpRefine` 区分经验材料、增幅材料和心相。保留原始标记和数据页引用。
2. `模块:Equip/Infobox` 修订 `288040` 对两个标记均为 0 的记录展示升维素材。读取 `material_map[rare]`，保留原始 `rare`，不转换成显示星数再查表。模块内第 159 至 212 行定义等级、材料和货币数量，第 227 行给出货币编码。行号仅供本次核对，解析器按字段和表达式定位，不执行 Lua。
3. 每组规则只存一份。通过 `records[].rule_key` 关联 `rules`。`source_ref` 指向等级或物品名称，`cost_ref` 指向消耗字段，`currency_ref` 指向货币编码表达式。`sources` 记录快照文件、行号、页面身份、修订号、修订时间、采集时间和内容 SHA-256。更新快照时重新解析，遇到无法识别的规则或缺失物品时停止核对。
4. 本批共 4 组规则、12 行配置，覆盖 128 件心相的 384 个升维阶段。升维、强化和增幅分别核算。列表收录仅用于确定本轮核对范围，不能据此推定正式服实装时间。

从仓库根目录用 Python 复查，已有快照对象时可直接复用。

```python
from pathlib import Path
from src.corpus.core.snapshot import Snapshot
from src.corpus.parsers.psychube import WIKI_PAGES, review_ascension

snapshot = Snapshot(Path("D:/1999Wiki/data/huiji/res1999_2026120223"))
snapshot.index("wikitext.jsonl", WIKI_PAGES)
review = review_ascension(snapshot)
print(len(review["records"]), review["sources"]["模块:Equip/Infobox"]["revision"])
```

## 媒体映射和问答链接 · 2026-12-18

**问答要求**　正文、引用、媒体卡片和流式响应都不向用户返回灰机页面或灰机静态资源链接，包括 `huijiwiki.com`、`huijistatic.com` 及其子域。保留可读的资料名称和栏目，例如「APPLe · 初始衣着」。原始来源地址、快照路径和修订供内部追溯。以下是新版问答的接入方案，尚未切换现有服务。

| 环节 | 处理方式 |
| --- | --- |
| 档案与切片 | 内部档案保留原始证据。生成检索文本和模型上下文时，将图片、语音等附件与正文拆开，保留角色名、衣着名、卡名或台词。正文中的跨页链接只保留可读名称，来源引用使用内部编号。 |
| 资源与归属 | 复用 [Media v3 的标识规则](../../src/huiji_rag/build/contracts.py)。用快照、源文件名和 SHA-1 核对资源。用文件内容的 SHA-256 确定 `resource_id`，用 `binding_id` 区分所属角色、衣着、技能、语言和用途。多处引用同一图片时保留各自的关联。 |
| 存储与迁移 | 由资源清单将编号解析为快照根目录下的 `local_relpath` 或对象存储的 `object_key`。整库迁移只改根目录或服务配置。单个文件改名或移动时按内容校验并更新清单。内容更新后建立新资源版本，旧快照保留原关联。 |
| 用户可见输出 | 后端根据已验证的资源编号生成本站媒体地址，前端直接展示图片或播放器。仅允许配置的自有媒体服务，缺失时省略附件，保留文字，记录待补项。禁止回退到灰机、暴露本机路径或通过重定向跳转到灰机。 |

### 当前实现

1. [采集清单](../../src/huijiwiki/models.py)在取得有效的 SHA-1 后写入 `media_id`。新旧快照都可用原始 `sha1` 字段。文件名用于从页面定位当时的清单条目。后续查找本地文件不再依赖原文件名。
2. [下载器](../../src/huijiwiki/resource_downloader.py)对新下载和复用的文件校验大小、SHA-1 和已知的 SHA-256。通过后在回执保存 `media_id`、`content_resource_id` 和 `local_relpath`。回执的 `resource_id` 沿用下载任务原编号，可能只有预下载标识。档案的 `resource_id` 一律使用内容 SHA-256。
3. [位置索引](../../scripts/index_huiji_media.py)按字节重扫指定目录，合并内容相同的文件。共享表 `corpus-v2/media/locations.jsonl` 保存哈希、大小、逻辑根目录和相对路径，另保留旧版清单的对象键作为待验证候选。该表可以独立刷新。构建清单记录所用索引的摘要。
4. [档案绑定](../../src/corpus/dossier_media.py)在每个媒体位置保存 `ref_id`、`media_id`、`resource_id`、`binding_id` 和 `media_status`。`ref_id` 指向本批 JSON 中的一处引用。只在知道内容 SHA-256 时生成 `binding_id`。不同角色或技能复用同一张图时各有一条绑定。文件搬家不影响这些编号，档案结构变化后应重建绑定，用角色、技能等原始编号做跨批次关联。
5. 技能组卡面记录该组直属的各阶技能编号，塑造里每张卡只关联实际引用的技能。衣着保留 `skin_id`，材料、心相保留相应物品或心相编号。合并展示的台词按录音事件和语言分别绑定，并用 `record_indices` 回查原始语音。无简中台词的事件在 `voice_records` 中留档。

`build-002` 使用 `huiji-character-document/v3`。Markdown 展示用途和语言标签，跨页引用保留名称。灰机原始地址只在 JSON 的 `sources` 内供内部复核。正式角色从 `manifest.json` 的 `documents` 和 `media.official` 读取，斯奈德的记录单独在 `reference/` 下。

| 正式档案 | 本地核验通过 | 仅旧目录候选 | 仅来源哈希 | 未匹配源文件名 |
| --- | ---: | ---: | ---: | ---: |
| 图片 | 382 | 1,618 | 2,098 | 3 |
| 语音 | 2,012 | 16,159 | 947 | 4,668 |

前 3 个数字列按来源哈希去重，共 23,216 项。末列按文件名去重，未取得可信哈希。76,018 处引用包含重复用途和未匹配项。`local_verified` 表示建表时文件通过核验，`catalog_only` 只表示旧清单有记录。`source_only` 仅有来源哈希，补齐文件后可直接用 `media_id` 查询新位置表。`unmatched` 保留待核对的来源文件名。发生 `conflict` 时暂停该条自动绑定，本批未发现冲突。

### 建表和查找

在工作树根目录执行。只换整库根目录时沿用逻辑名，查找时传入新目录即可。单个文件移动或改名后，重新运行建表命令，带齐要保留的根目录和旧清单。脚本只读输入目录，原子替换位置表。文件字节变化会产生新内容编号。

```powershell
$data = 'D:/1999Wiki/data'
$locations = "$data/processed/corpus-v2/media/locations.jsonl"
$roots = @('--root', "dec=$data/huiji/res1999_2026120223/assets", '--root', "oct=$data/huiji/incremental-20261020/assets")
$old = @('--media-v3', "$data/processed/huiji/crawler-v3-20260721t051246z/runtime/media_assets.v3.jsonl",
         '--media-v3', "$data/processed/huiji/offline-20261021/runtime/media_assets.v3.jsonl")
python -B -X utf8 -m scripts.index_huiji_media --index $locations @roots @old
$id = 'resource:sha256:6fcdda7fe6a333ead10c2a0ee4fd89b23abf32ca17cc75d538b234d59dfb7cbb'
python -B -X utf8 -m scripts.index_huiji_media --index $locations @roots --find $id
```

**问答接入待验证**　读取附件时再次校验文件哈希，未命中时只给出文字。后续复用[访问地址生成](../../src/assets/public_url.py)，在[问答响应](../../src/rag/serializers.py)和流式发送前检查正文、来源字段和附件，覆盖 Markdown、裸链接、分段到达的 URL 和最终响应。小瑞安侬档案中的「梅蕾尔」可作跨页引用样本。旧问答服务尚未切换到这批档案。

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

## 正式角色与参考资料 · 2026-12-16

沿用 `res1999_2026120223/build-001`。本次逐条核对了 152 个数字编号页，其中 142 条进入 `Data:Char/map.json`，其余 10 页保留在 `audit/source-inventory.json`。单人导出和全量构建共用 [character_scopes](../../scripts/build_huiji_character_document.py) 的判断。

| 快照内的记录 | 数量 | 去向及判断依据 |
| --- | ---: | --- |
| 正式角色 | 139 | `isOnline=1`，按原编号保留。银装小春雀儿和狩勋女巫红弩箭各自保留 SP 关系。缺少实装日期也不影响收录。 |
| 未实装参考 | 1 | 斯奈德（3029）有独立技能、34 条语音和 7 条人物资料。`isOnline=0`，版本模块收录于 1.0。快照没有说明这些数据来自哪个测试阶段。 |
| 复用记录 | 1 | 残留影像（3999）未实装，无 SP 或原版关联、语音和人物资料，英文名、基础神秘术、至终的仪式和默认模型均与 APPLe（3028）相同。保留核对依据，不生成档案，不据此创建别名。 |
| 占位记录 | 1 | `???`（9998）未实装。它与玛丽莲共用默认模型，单项匹配无法确认身份。 |

**后续检索与建图**默认遍历 `manifest.json` 的 `documents`，配队和技能统计使用同一范围。明确需要查未实装资料时，再读取 `reference_documents` 并随答案保留未实装说明。构建清单为 `corpus-v2-character-build/v3`，`is_online` 是布尔值。`counts` 和 `reference_counts` 分开统计，`excluded` 记录复用、占位和索引外条目。档案 JSON 格式仍为 `huiji-character-document/v2`。

**复查新快照**时查看 `audit/character-mechanism-audit.json` 的 `roles[].scope` 和 `matches`。比较字段为 `nameEng`、`activeSkill`、`exSkill` 和按 `skinId` 定位的 `skin.spine`。只有四个字段都有值、同时匹配同一个实装角色，且未实装记录无 SP 关联、语音和人物资料时才归为复用。实装状态缺失或无法识别时构建会报错。原始页和修订仍可从来源清单回查。

正式档案含 7,709 条原始语音，正文展示 5,974 条。另有斯奈德 34 条。三个实装角色《湖边的女人》、纳西索斯和伊芙琳的原页未填实装日期。

## 角色档案复核 · 2026-12-13

当时沿用 `res1999_2026120223/build-001` 的查阅路径。用 `manifest.json` 中的代码提交、脚本哈希和 `document_schema` 区分两次构建。当时格式为 `huiji-character-document/v2`。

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
$out = 'D:/1999Wiki/data/processed/corpus-v2/res1999_2026120223/reviews/legacy-character-recheck'
$locations = 'D:/1999Wiki/data/processed/corpus-v2/media/locations.jsonl'
python -B -X utf8 -m scripts.build_huiji_character_corpus --raw-root $raw --output-dir $out --media-index $locations
```

全量和单角色脚本均支持 `--media-index`。省略该参数时按来源 SHA-1 建立引用，不判断文件是否已落盘。

12 月 13 日的 141 份档案保留 7,743 条原始语音，正文合并展示 6,008 条。狂想和流变分别有 1,809 和 24 个不同的替换目标，效果均能回查。仍需留意部分替换前的技能定义或说明缺失、同名状态歧义、资源清单缺项。校验覆盖本地证据和结构，不验证实战启用条件。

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

首批全量导出曾保留斯奈德和残留影像两条 `isOnline=0` 记录，跳过缺少普通页的 `9998`。现行范围见上文「正式角色与参考资料」。10 个索引外数据页另列，其中维尔汀是独立普通页，后续可单独设计。

首批复核修正了 14 份官设补充中被嵌套模板打断的段落，以及红弩箭一张带 `File:` 前缀的剧情立绘。旧样本保留历史结果。曲娘的传承替换缺页和部分媒体清单缺项仍需核对。全量多类别导出入口、正式新索引和图谱接入仍待实现。
