# Author Persona Skill (v13.1.0)

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

> Agent-Native 中文小说文风解构、法医级保真闭环与下游作家 Skill 编译器。

`author-persona-skill` v13.1.0 将一部长篇小说从**“印象流点评”**彻底重构为**100% 纯 Python ≥ 3.10 标准库（零第三方依赖）**支撑的六阶段工程流水线：客观计量测绘 → 可审计分层精读 → 结构化脱敏建模 → 防传话自检渲染 → Critic-Refiner 收敛校准 → 编译导出为独立可安装的下游作家写作 Skill 或可插拔风格包。

---

## 核心特性

- **零外部依赖 Agent-Native 架构**：彻底移除重型批处理脚本、内置分词包（原 12MB `jieba`）与冗余封装；全部脚本基于纯 Python ≥ 3.10 标准库运行，由 [SKILL.md](./SKILL.md) 按渐进披露原则驱动 Agent 执行定性分析。
- **七维高信噪比计量 + 134 维法医级文风距离（[stylometry.py](./scripts/aps_core/stylometry.py)）**：
  - 计量前自动剥离独立卷章标题、通过严格配对引号与上下文过滤排除句中短概念引号（如`“占卜家”`）；
  - 围绕 **48 双字虚词 + 49 单字功能字 + 11 标点 + 17 标点二元转移 + 8 桶句长分布 + 1 句长跃变率 = 134 维去主题特征**，计算 **Hellinger-Cosine 距离 ($D_{\text{HC}}$)**，并基于均匀切片 Leave-One-Out 推导**作者自相似带**，提供客观可证伪的 Top-K 漂移特征归因。
- **原著基线豁免型中文 Anti-Slop Linter（[slop_lint.py](./scripts/aps_core/slop_lint.py)）**：
  - 精准拦截六大中文小说 AI 腔：**微表情/肢体模板、翻译腔/说明文套话、对称排比套路、抽象升华尾句、节拍器均质化连排、二阶 AI 套路（伪钩子/上帝视角/冷意象）**；
  - 对原著先行建库 `slop_baseline`，按 `max(floor, 2 × 原著基线)` 自动豁免作者原生行文习惯，只杀模型通用 AI 味。
- **防偷懒 & 防传话失真双防线**：
  - **ZeroStylus 去实词节奏骨架**（[sampler.py](./scripts/aps_core/sampler.py)）：保留标点、换行与结构虚词，折叠实词与专名为 `[叙·N]` / `[话·N]` 槽位，实现零版权泄露的结构对照；
  - **Biber 五轴语域坐标 + `reading_coverage` 门禁**（[schema.py](./scripts/aps_core/schema.py)）：强制 1–5 分五轴文本锚定与 ≥60%（跨 ≥3 时期）精读覆盖记录，原始精读观察仅落盘私有台账；
  - **锚点范文防传话自检 + Fail-Closed 隐私审计**（[renderer.py](./scripts/aps_core/renderer.py)）：`build` 直接对 Agent 自写的 `style_anchors` 运行 $D_{\text{HC}}$ 与 `slop_lint`（可选 `--strict-anchors` 阻断），同时四路专名警戒池递归终检任何公开泄漏。
- **Critic-Refiner 闭环 & Skill-as-Output（[calibrate.py](./scripts/aps_core/calibrate.py) / [skill_exporter.py](./scripts/aps_core/skill_exporter.py)）**：
  - `calibrate` 支持 `--baseline` A/B 收敛对比、`--prev` 跨轮收敛追踪及具体到句段与特征的 `revision_directives`；
  - `export-skill` 直接将验证通过的 `style_profile.json` 编译打包为**独立可安装的作家写作 Skill**（含内嵌指纹与基线的零依赖单文件校准尺 `scripts/check_style.py`）。

---

## 六阶段端到端工作流

```mermaid
flowchart LR
    P1["Phase 1: survey\n降噪/Arc-Block/7维计量\n134维指纹/Slop基线/骨架"] --> P2["Phase 2: 精读 + slice\n读取 >=60% 窗口\n8焦点切片定向取证"]
    P2 --> P3["Phase 3: 建模\nAgent 编写脱敏\nprofile.json (v13.0)"]
    P3 --> P4["Phase 4: build\n证据/五轴/覆盖/锚点自检\nFail-Closed 公私隔离渲染"]
    P4 --> P5["Phase 5: persona & calibrate\n分身编译 + 留出盲测\nCritic-Refiner 收敛闭环"]
    P5 --> P6["Phase 6: export-skill / export-pack\n编译独立作家 Skill\n或番茄工作室风格包"]
```

---

## CLI 命令与参数速查（`scripts/aps.py`）

| 阶段 | 子命令 | 核心作用 | 关键参数 |
|---|---|---|---|
| Phase 1 | `survey <小说.txt>` | 语料清洗、五时期 Arc-Block 采样、七维计量、134 维 $D_{\text{HC}}$ 自距离带、Slop 基线与去实词骨架 | `--work-dir` `--author` `--title` `--budget` `--windows` `--json` |
| Phase 2 | `slice <work_dir>` | 按时期/章节/8 类风格焦点拉取实证文本切片（含 `monologue`/`short_burst`/`long_sentence` 等） | `--era` `--chapter` `--focus` `--limit` `--chars` `--json` |
| Phase 4 | `build <work_dir>` | 校验 v13.0 Schema、回验跨 ≥3 时期去重证据、`style_anchors` 防传话自检、脱敏终检与渲染 | `--profile` `--out-dir` `--raw` `--strict-anchors` |
| Phase 5a | `persona <style_profile.json>` | 将脱敏档案编译为语感锚点优先、含五轴语域与反 AI 腔禁令的作家分身系统提示词 | `--scene (daily\|dialogue\|conflict\|emotion)` `--out` |
| Phase 5b | `calibrate` | 分层节拍校验、134 维 $D_{\text{HC}}$ 距离、Anti-Slop 扫描、防抄袭检测、定向指令与跨轮收敛 | `--profile-json` `--trial` `--baseline` `--prev` `--work-dir` `--strict-stylometry` `--single-scene`/`--held-out` `--require-beat-baseline` `--out` `--md-out` |
| Phase 6a | `export-skill <style_profile.json>` | 编译独立可安装下游作家 Skill（`SKILL.md` + `references/*` + 单文件 `scripts/check_style.py`） | `--out-dir` `--name` `--title` `--json` |
| Phase 6b | `export-pack <style_profile.json>` | 导出下游长篇工作室可插拔风格包（如 `设定/风格.md`、`参考/借用.md`、`设定/style_gate.json`） | `--format fanqie` `--out-dir` `--title` `--force` `--json` |

### 典型调用示例

```bash
# Phase 1: 全书测绘
python scripts/aps.py survey 小说.txt --work-dir ./work --author "作者" --title "书名"

# Phase 2: 分批精读 ./work/windows/W*.txt（覆盖 >=60%），并用 8 焦点 slice 追读取证
python scripts/aps.py slice ./work --focus monologue --era ERA_3 --limit 3

# Phase 3: 对照 references/profile-schema.md 写出 ./work/profile.json (schema_version "13.0")

# Phase 4: 校验与渲染（开启 --strict-anchors 严防范文自带 AI 腔）
python scripts/aps.py build ./work --profile ./work/profile.json --out-dir ./out --strict-anchors

# Phase 5: 分身编译与两轮对比收敛校准（单章盲写可加 --single-scene，强制胜过基线加 --require-beat-baseline）
python scripts/aps.py persona ./out/style_profile.json --scene conflict --out ./out/persona.md
python scripts/aps.py calibrate --profile-json ./out/style_profile.json --trial trial_r1.txt --baseline baseline.txt --require-beat-baseline --work-dir ./work --out ./out/cal_r1.json
python scripts/aps.py calibrate --profile-json ./out/style_profile.json --trial trial_r2.txt --baseline baseline.txt --prev ./out/cal_r1.json --work-dir ./work --out ./out/cal_r2.json

# Phase 6: 导出独立下游作家写作 Skill，或直接导出给 fanqie-novel-studio 的可插拔风格包
python scripts/aps.py export-skill ./out/style_profile.json --out-dir ./exported-writer --name my-writer --title "靶向风格写作"
python ./exported-writer/scripts/check_style.py ./chapter_01.txt
python scripts/aps.py export-pack ./out/style_profile.json --format fanqie --out-dir ./my-fanqie-book --title "靶向冷硬流"
```

---

## 仓库目录结构

```text
author-persona-skill/
├── SKILL.md                           # Agent Skill 主指令与渐进披露入口
├── README.md                          # 本说明文档
├── LICENSE
├── scripts/
│   ├── aps.py                         # 统一 CLI（survey / slice / build / persona / calibrate / export-skill / export-pack）
│   └── aps_core/                      # 纯 Python >=3.10 标准库核心引擎 (v13.1.0)
│       ├── __init__.py                # 全局常量、五轴语域定义与原子写入
│       ├── io_corpus.py               # BOM/编码检测 / 降噪 / 卷章索引 / 标题剥离与掩码
│       ├── sampler.py                 # Arc-Block 采样 / 均匀切片 / 8 焦点 slice / 去实词节奏骨架
│       ├── metrics.py                 # 七维计量（含纯对话汉字占比）/ 跨期矩阵 / Median±MAD 自然波动带
│       ├── rhetoric.py                # 显式比喻 / 反问 / 排比检测
│       ├── dialogue.py                # 严格配对引号 / 概念引号过滤 / 无标签对白率 / 纯标准库声纹
│       ├── stylometry.py              # 免分词 134 维 Hellinger-Cosine 文风距离与自相似带
│       ├── slop_lint.py               # 原著基线豁免型中文小说 6 簇 Anti-Slop 结构检测器
│       ├── evidence.py                # 偏移回验 / 时期重推导 / 全局>=3时期覆盖 / 跨卡去重
│       ├── privacy.py                 # 四路专名警戒 / 递归泄漏终检 / 全窗口 5-gram 精确 LCS 防复制检测
│       ├── schema.py                  # v13.0 契约校验 / Biber 5 轴语域 / reading_coverage 门禁
│       ├── renderer.py                # 单一真源渲染 / style_anchors 防传话审计 / fail-closed
│       ├── persona.py                 # 语感锚点 + 五轴语域 + 反 AI 腔分身提示词编译
│       ├── calibrate.py               # 分层节拍 / 法医距离 / Anti-Slop / 定向指令 / --prev 收敛
│       └── skill_exporter.py          # 下游独立作家 Skill（check_style.py）与番茄风格包编译器
├── references/                        # 按需读取的深度规范
│   ├── methodology.md                 # L1-L4 方法论、五轴语域与精读取证指南
│   ├── profile-schema.md              # v13.0 profile.json Schema 契约与质量闸门
│   ├── desensitization-and-demos.md   # 公私隔离、专名防线与三重示范防失真法则
│   └── calibration-guide.md           # 留出盲测、三维校准与 Critic-Refiner 收敛指南
├── assets/
│   ├── profile_skeleton.json          # v13.0 profile.json 标准骨架模板
│   └── examples/
│       └── sample_style_profile.md    # 公开脱敏风格档案范例
└── tests/                             # 纯 stdlib unittest 全量测试套件
```

---

## 版本演进摘要

- **v11 → v12（Agent-Native 架构重塑）**：剥离内置 `jieba` 与批处理硬编码链路，确立“脚本负责高信噪比计量/证据回验/脱敏终检/确定性渲染，Agent 负责四层深度解构与示范合成”的分工；引入语言质地信号、整段 `style_anchors`、全时期矩阵与分层校准。
- **v13.0.0（客观证伪闭环与 Skill-as-Output 跃迁）**：补齐 **134 维免分词 Hellinger-Cosine 文风距离与 Leave-One-Out 自相似带**、**原著基线豁免型中文小说 Anti-Slop Linter**、**ZeroStylus 去实词节奏骨架**、**Biber 五轴语域与 ≥60% 可审计精读门禁**、**`style_anchors` 防传话自检**、**`--prev` Critic-Refiner 收敛闭环**，以及 **`export-skill`**。
- **v13.1.0（下游组合联动与工程精度对齐）**：新增 **`export-pack --format fanqie`** 导出可插拔番茄工作室风格包（`设定/风格.md`、`参考/借用.md`、`设定/style_gate.json`）；对齐独立 `check_style.py` 与 `aps_core` 100% 运行时一致性（降噪/标题掩码/6 簇 Anti-Slop/归因指令）；新增第 6 簇 `second_order_ai_slop` 与 `pure_han_dialogue_ratio` 纯对话汉字占比；`calibrate` 支持 `--single-scene` / `--held-out` 与 `--require-beat-baseline`，并修复 5-gram 全文精确 LCS 防抄袭、滑窗高频词截断漏检及分块权重对称对齐。

---

## 本地测试与校验

```bash
python -W error::SyntaxWarning -m compileall -q scripts tests
python -W error::SyntaxWarning -m unittest discover -s tests -t . -v
```

---

## 许可证

本项目自 2026-12-20 起按 [MIT + NO CLAUDE License（MITNC-1.0）](LICENSE) 提供。该许可证属于 **source-available（源代码可用）** 许可证，而非 OSI 认可的开源许可证；此前已发布的版本仍按其发布时随附的许可证提供。
