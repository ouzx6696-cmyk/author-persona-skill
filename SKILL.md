---
name: author-persona-skill
description: >-
  Deconstructs Chinese novel prose into a transferable, desensitized writing-mechanism blueprint
  (Reader Contract, Biber 5-Axis Register & Stylometric Fingerprint, Style Anchors & Craft Cards,
  Narrative Mind & Scene Grammar), compiles writer-persona prompts, calibrates fidelity via
  Hellinger-Cosine Delta & author-aware anti-slop linting, and exports standalone downstream writer
  skills. Trigger whenever the user asks to analyze a novel's writing style, extract an author's
  craft techniques, build a writer persona, check style imitation fidelity, or package an author
  style into an installable writing skill or downstream style pack.
compatibility: "Python 3.10+ (stdlib only)"
license: LicenseRef-MITNC-1.0
metadata:
  version: "13.1.0"
---

# Author Persona Skill (v13.1)

把一部小说解构为**脱敏、可量化证伪、可导出为独立写作 Skill** 的行文机制蓝图。

## 边界与铁律

- **负责**：L1–L4 四层文风解构（含 Biber 5 轴语域、134 维 Hellinger-Cosine 指纹、去实词骨架、原著基线豁免型反 AI 腔）、作家分身编译、Critic-Refiner 收敛校准与下游独立作家 Skill 打包。
- **不负责**：不替新故事设计剧情；严禁复刻原著设定、人名或概念专名。
- **五条铁律**：
  1. **只学行文机制**：技法卡须落在词格、语域、句法、段落、标点与对白生态；情节设定将被内容闸门拦截。
  2. **公私严格隔离**：原文短引与精读笔记（`reading_coverage`）仅存私有台账 `private/evidence_ledger.json`；公开产物只保留脱敏骨架、范文与统计值。
  3. **材料边界**：严禁调用模型对该作的既有记忆；一切结论必须来自 `survey.json`（含精读窗口与去实词骨架）和 `slice` 切片，并记录 ≥60% 精读窗口覆盖率。
  4. **单一真源**：只需编写 `profile.json`（`schema_version: "13.0"`）；公开报告 `style_profile.md` / `.json` 由 `build` 确定性渲染，并自动对 `style_anchors` 做防传话失真自检。
  5. **零外部依赖**：全链路基于 Python ≥ 3.10 标准库，通过 [aps.py](./scripts/aps.py) 执行。

---

## 六阶段工作流

### Phase 1 · 全书测绘与法医文风基准

完成降噪、Arc-Block 五时期采样、七维计量、134 维 Hellinger-Cosine 自相似带、原著 AI-Slop 豁免基线与去实词节奏骨架提取：

```bash
python ./scripts/aps.py survey <小说.txt> --work-dir <work_dir> --author "<作者>" --title "<书名>"
```

- **检查点**：确认 `<work_dir>/survey.json` 与 `<work_dir>/windows/W01.txt..WNN.txt` 已生成。

### Phase 2 · 可审计精读与定向追读

1. 按需查阅 [方法论手册](./references/methodology.md)。
2. 分批精读 ≥60%（且跨 ≥3 时期）的 `<work_dir>/windows/W*.txt`，对照 `survey.json["structural_skeletons"]` 与五轴语域坐标整理精读观察（将填入 `profile.json` 的 `reading_coverage`）。
3. 使用 `slice` 主动拉取 8 类焦点切片证实/证伪假设：

```bash
python ./scripts/aps.py slice <work_dir> --focus monologue --era ERA_3 --limit 3
```

可选焦点：`dialogue` / `action` / `ending` / `opening` / `simile` / `short_burst` / `long_sentence` / `monologue`。

### Phase 3 · 结构化建模（撰写 `profile.json`）

对照 [Schema 契约](./references/profile-schema.md)、[脱敏与示范规范](./references/desensitization-and-demos.md) 与 [骨架模板](./assets/profile_skeleton.json)，编写 `<work_dir>/profile.json`：

- `contract`（L1）：定位、读者契约、叙事声音、2–5 条反面美学禁写项。
- `prose_texture`（含 **5 轴 `register_axes`**）+ `rhythm_diagnosis`（L2）。
- `style_anchors`（2–3 段 200–600 字全场景范文，≥2 种场景）+ `craft_cards`（L3）。
- `narrative_mind`、`scene_grammar`、`voiceprint_rules`（L4）、`desensitization_map` 与 `reading_coverage`。

### Phase 4 · 确定性校验、防传话自检与渲染

```bash
python ./scripts/aps.py build <work_dir> --profile <work_dir>/profile.json --out-dir <out_dir>
```

- 可加 `--strict-anchors` 将 `style_anchors` 的 AI-Slop 超标或文风距离严重偏离升级为阻断级门禁。
- 失败（exit 1）时读取 `<out_dir>/errors.json` 局部修补后重跑。

### Phase 5 · 分身编译与 Critic-Refiner 校准闭环

1. **编译作家分身提示词**：`python ./scripts/aps.py persona <out_dir>/style_profile.json --scene conflict --out <out_dir>/persona_conflict.md`
2. **A/B 对照与迭代收敛**：参照 [保真校准指南](./references/calibration-guide.md)，用留出章节纯梗概（可加 `--single-scene` / `--held-out`）或跨题材探针生成无风格基线与分身试写，执行 Hellinger-Cosine 文风距离 + 分层节拍 + 原著豁免 Anti-Slop 校验（加 `--require-beat-baseline` 强制 $D_{\text{HC}}$ 严格优于基线），并按 `revision_directives` 最多精修 2 轮（支持 `--prev` 验证收敛）：

```bash
python ./scripts/aps.py calibrate --profile-json <out_dir>/style_profile.json --trial <trial.txt> --baseline <baseline.txt> --require-beat-baseline --work-dir <work_dir> --out <out_dir>/cal_r1.json
```

### Phase 6 · 导出独立作家 Skill 或下游工作室风格包

1. **导出可安装作家写作 Skill**（内置零依赖校准尺 `scripts/check_style.py`）：

```bash
python ./scripts/aps.py export-skill <out_dir>/style_profile.json --out-dir ./my-author-writer --name my-author-writer --title "冷硬战术派写作风格"
```

2. **导出 `fanqie-novel-studio` 可插拔风格包**（生成 `设定/风格.md`、`参考/借用.md`、`设定/style_gate.json`）：

```bash
python ./scripts/aps.py export-pack <out_dir>/style_profile.json --format fanqie --out-dir <fanqie_book_dir> --title "靶向冷硬流"
# 若目标目录已存在非空 风格.md 或 借用.md，需显式加 --force 才允许覆盖
```

---

## 按需参考索引（Progressive Disclosure）

| 阶段 | 何时读取 | 路径 |
|---|---|---|
| Phase 2 | 精读前了解 Biber 五轴语域、七维指标与去实词骨架 | [references/methodology.md](./references/methodology.md) |
| Phase 3 | 撰写 `profile.json` 时核对字段契约、`register_axes` 与 `reading_coverage` | [references/profile-schema.md](./references/profile-schema.md) |
| Phase 3 | 编写 `desensitization_map`、`style_anchors` 与防传话边界 | [references/desensitization-and-demos.md](./references/desensitization-and-demos.md) |
| Phase 3 | 复制结构模板或参照成品格式时 | [assets/profile_skeleton.json](./assets/profile_skeleton.json) / [范例](./assets/examples/sample_style_profile.md) |
| Phase 5–6 | 设计留出盲测、解读 `D_HC`/Anti-Slop、执行 Critic-Refiner 收敛与导出 Skill | [references/calibration-guide.md](./references/calibration-guide.md) |
