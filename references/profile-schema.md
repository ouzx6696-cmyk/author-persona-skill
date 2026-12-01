# `profile.json` (Schema v13.0) 字段契约与质量闸门

`build` 命令以 Agent 编写的 `profile.json` 为唯一分析输入，与 `survey.json` 合并校验、审计并渲染。

---

## 1. 顶层结构

只允许以下 11 个顶层键（出现未知键将被拒绝）：

```json
{
  "schema_version": "13.0",
  "contract": { ... },
  "prose_texture": { ... },
  "rhythm_diagnosis": { ... },
  "style_anchors": [ ... ],
  "craft_cards": [ ... ],
  "narrative_mind": { ... },
  "scene_grammar": { ... },
  "voiceprint_rules": [ ... ],
  "desensitization_map": { ... },
  "reading_coverage": [ ... ]
}
```

模板见 [assets/profile_skeleton.json](../assets/profile_skeleton.json)。

---

## 2. 逐块校验规范

### 2.1 `contract`（L1）
- `positioning`（≥8 字）、`reader_promise`（≥12 字）、`narrative_voice`（≥12 字）
- `anti_style`（2–5 条，每条 ≥6 字）

### 2.2 `prose_texture`（L2，含 Biber 五轴语域）
- 4 个定性字段：`lexical_register`（≥25 字）、`syntactic_habits`（≥25 字）、`narratorial_stance`（≥25 字）、`imagery_palette`（≥20 字）
- **`register_axes`（v13.0 必填）**：必须完整包含 `colloquial_vs_literary`、`concrete_vs_abstract`、`camera_vs_intrusive`、`elliptical_vs_elaborate`、`restrained_vs_expressive` 五轴，每轴含 `score`（`1–5` 整数）与 `anchor`（≥8 字文本依据）。

### 2.3 `rhythm_diagnosis`（L2）
6 个诊断键（`sentence_cadence` / `paragraph_breathing` / `dialogue_ecology` / `punctuation_valve` / `narration_and_description` / `rhetoric_and_evolution`），每个 ≥50 字。

### 2.4 `style_anchors`（L3，2–3 段）+ 防传话自检
- 须提供 2–3 段 200–600 字全新中性场景正文，至少覆盖 **2 种不同 `scene_mode`**。
- `build` 会合并全部 `style_anchors[*].passage` 执行 **Hellinger-Cosine 文风距离检测**与 **Author-Aware AI-Slop 检测**（写入 `validation_summary.anchor_audit`）；传入 `--strict-anchors` 时，超标直接阻断 `build`。

### 2.5 `craft_cards`（L3，4–7 张；语料 <15,000 字时放宽至 3–7 张）
每张卡需过行文机制闸门、绑定合法 `metric_anchors`（合法前缀：`text_summary.*` / `sentence_cadence.*` / `paragraph_breathing.*` / `dialogue_ecology.*` / `punctuation_valve.*` / `narration_and_description.*` / `explicit_rhetoric.*` / `prose_texture_signals.*` / `cross_era`）、配全 `isomorphic_demo`，且满足单卡跨期 + 全书 ≥3 时期覆盖 + 跨卡引用去重。

### 2.6 `narrative_mind` / `scene_grammar` / `voiceprint_rules`（L4）
- `narrative_mind`：7 维齐全（每维 ≥20 字），`long_arc` 建议引用 ≥2 个时期 `[Wxx]` 锚点。
- `scene_grammar`：4 种模式全覆盖。
- `voiceprint_rules`：检出 ≥2 名高置信说话人时至少 2 条。

### 2.7 `reading_coverage`（v13.0 可审计精读门禁）
- 非空数组，每项含 `window_id`（必须真实存在于 `survey.json["windows"]`）与 `observation`（≥12 字）。
- 去重窗口覆盖率必须 **≥60%**（`ceil(total_windows * 0.6)`），且在非 fallback ≥3 时期语料中须覆盖 **≥3 个时期**。
- 为防精读笔记携带原著人名污染公开产物，`reading_coverage` 原文**只落盘私有 `evidence_ledger.json`**，公开 `style_profile.json` 仅保留覆盖统计数字。
