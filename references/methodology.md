# L1–L4 文风解构方法论与精读指南 (v13.1)

本手册供 Phase 2（多窗口分层精读）与 Phase 3（撰写 `profile.json`）按需查阅。

---

## 1. 四层文风能力模型（L1–L4）

1. **L1 · 读者契约与反面美学（Contract & Anti-Style）**
   - 明确这是给谁看的什么叙事、每章最低交付什么体验回报；
   - **反面美学**：从稳定缺席项与原著 `slop_baseline` 低频项反推禁写边界。
2. **L2 · Biber 五轴语域、七维节奏指纹与法医文风带**
   - `survey` 自动剥离章节标题并剔除句中短概念引号污染（同时输出 `dialogue_ratio` 与 `pure_han_dialogue_ratio` 纯对话汉字占比），除七维高信噪比计量外新增两项客观标尺：
     - **Hellinger-Cosine 文风指纹 (`stylometry`)**：在 48 双字虚词 + 49 单字功能字 + 11 标点与 17 标点转移 + 8 桶句长分布与 1 句长跃变率（共 134 维分块平衡特征）上，用均匀切片 Leave-One-Out 计算**作者自相似天花板**（`ideal_ceiling` / `acceptable_ceiling` / `hard_fail_ceiling`）。
     - **中文小说 AI-Slop 原著豁免基线 (`slop_baseline`)**：记录微表情模板、翻译腔、对称排比、升华尾句、节拍器均质化与二阶 AI 套路（伪钩子/上帝视角/冷意象）六类结构在原著的实测千字频率。
   - **Biber 五轴语域坐标 (`prose_texture.register_axes`)**：在 `1–5` 分刻度上显式锚定：
     1. `colloquial_vs_literary`（市井口语 `1` ↔ 书面文言 `5`）
     2. `concrete_vs_abstract`（白描物象 `1` ↔ 抽象阐释 `5`）
     3. `camera_vs_intrusive`（镜头隐身 `1` ↔ 叙述介入 `5`）
     4. `elliptical_vs_elaborate`（压缩留白 `1` ↔ 绵密铺陈 `5`）
     5. `restrained_vs_expressive`（冷峻克制 `1` ↔ 浓烈外放 `5`）
3. **L3 · 去实词节奏骨架、整段风格锚点与行文机制卡**
   - **去实词句段节奏骨架 (`structural_skeletons`)**：ZeroStylus 思路的零泄露落盘——保留标点、换行、引号及核心衔接虚词，将实词与专名折叠为 `[叙·N]` / `[话·N]` 字数槽位，供精读与下笔前对照呼吸结构。
   - **整段风格锚点 (`style_anchors`)**：2–3 段 200–600 字全场景范文。`build` 会直接拿这些范文对照原著指纹跑 `D_HC` 与 `slop_lint`，拦截“带着 AI 腔教写作”的传话失真。
   - **行文机制卡 (`craft_cards`)**：4–7 张可照做的操作协议，绑定私有核验短引与局部正反示范。
4. **L4 · 宏观叙事心智与场景语法（Narrative Mind & Scene Grammar）**
   - 7 维叙事心智 + 4 类场景（`daily` / `dialogue` / `conflict` / `emotion`）切换语法 + `voiceprint_rules`。

---

## 2. 可审计精读与 `slice` 主动取证流程

1. **读 `survey.json` 基线**：重点核对 `prose_texture_signals`、`stylometry.self_distance_band`、`slop_baseline`、`cross_era` 与 `structural_skeletons`。
2. **分批精读窗口（`windows/W*.txt`）并填报 `reading_coverage`**：
   - 必须实读 **≥60% 精读窗口**且覆盖 **≥3 个时期**（非 fallback 语料下），在 `profile.json["reading_coverage"]` 为每个已读窗口留下 ≥12 字具体发现（该字段在 `build` 时只写入私有台账 `private/evidence_ledger.json`，不会泄漏至公开文件）。
3. **8 焦点定向取证（`aps.py slice`）**：用 `opening` / `ending` / `long_sentence` / `short_burst` / `dialogue` / `monologue` / `action` / `simile` 验证跨期变化与机制边界。
