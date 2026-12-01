# 脱敏边界、公私产物隔离与同构示范法则 (v13.1)

---

## 1. 公私产物物理边界

| 产物 | 路径 | 包含内容 | 可否公开/交予创作模型 |
|---|---|---|---|
| 公开 Markdown 档案 | `<out_dir>/style_profile.md` | L1–L4 分析 + 实测表 + **Biber 五轴语域** + 法医指纹带 + `style_anchors` + `isomorphic_demo` | ✅ 是（`public_sanitized`） |
| 公开机器档案 | `<out_dir>/style_profile.json` | Schema v13.0 完整结构 + `stylometry` + `slop_baseline` + **`structural_skeletons` 去实词骨架** + 脱敏 `voiceprint` | ✅ 是（`public_sanitized`） |
| 私有证据台账 | `<out_dir>/private/evidence_ledger.json` | 作者名、书名、警戒池、映射表、**`reading_coverage` 精读观察原文**、核验通过的原文短引与偏移 | ❌ 否（仅限本地审计） |

---

## 2. 专名警戒池与漏网专名防线

`survey.json["watchlist"]` 从四路收口警戒词条：作者/书名、`character`、`《...》`、`quoted_term`（句中反复出现的概念引号专名）。`build` 对全部公开 JSON 与 Markdown 执行递归终检，任何命中均触发 fail-closed 删除公开产物并落盘 `errors.json`。

---

## 3. 三重协同防失真示范体系

1. **ZeroStylus 去实词节奏骨架（`structural_skeletons`，最多 8 条）**：
   - 自动对 `dialogue` / `action` / `ending` / `opening` 四类切片折叠全部实词与专名为 `[叙·N]` / `[话·N]` 槽位，只留标点、换行与高频语法连接词，供下游模型零风险对齐句段呼吸。
2. **整段风格锚点（`style_anchors`，2–3 段，每段 200–600 字）**：
   - 使用全新中性题材写就完整场景，并在 `build` 阶段接受 `D_HC` 文风距离与 `slop_lint` 双重自检（可加 `--strict-anchors` 强制拦截自带 AI 味的范文）。
3. **局部技法正反示范（`craft_cards[*].isomorphic_demo`）与防抄袭底线**：
   - `style_anchors` 与 `isomorphic_demo` 均经过全窗口字符 LCS（阈值 18 字）与 5-gram 重叠（阈值 0.30）检测，严禁换人名洗稿原著段落。
