# 试写探针、Critic-Refiner 收敛闭环与 Skill/风格包导出指南 (v13.1)

本指南用于 Phase 5（`aps.py calibrate` 与迭代精修）和 Phase 6（`aps.py export-skill` / `export-pack`）。

---

## 1. 留出梗概盲写回测与探针设计

推荐两类互补测试：
1. **留出章纯梗概盲写回测（Held-out Backtest）**：取未写入锚点范文的章节，剥离全部专名与修辞后压成约 120 字纯事件梗概；对比 **无风格基线 (`--baseline`)** 与 **分身试写 (`--trial`)** 各自到原著的 `D_HC` 距离与误差收敛度（支持 `--single-scene` / `--held-out` 与 `--require-beat-baseline`）。
2. **跨题材多场景探针**：用全新题材与人物写 2–3 个场景（`---` 或 `# 场景N：类型` 分隔，每场景 **≥800 字**），覆盖 ≥2 类场景类型。

```bash
python ./scripts/aps.py calibrate --profile-json ./out/style_profile.json --trial trial_r1.txt --baseline baseline.txt --require-beat-baseline --work-dir ./work --out ./out/cal_r1.json
```

---

## 2. 三维量化验收与原著基线豁免

`calibrate` 同时评估三套互补防线：

| 防线 | 判定标准 | 说明 |
|---|---|---|
| **Hellinger-Cosine 文风距离 ($D_{\text{HC}}$)** | `excellent` ≤ `ideal_ceiling`；`passed` ≤ `acceptable_ceiling`；`>` `hard_fail_ceiling` 阻断 | 对照原著均匀切片 Leave-One-Out 自相似带；自动归因 Top 过度/缺失虚词与标点转移 |
| **分层节拍对照** | **Hard**：`avg_sent_len` / `short_sent_ratio` / `avg_para_len`<br>**Advisory**：`dialogue_ratio` / `bare_dialogue_ratio` / `metaphor_density` | 优先使用 `natural_bands` 并集保底半宽；对白/比喻随场景波动只提示不误杀 |
| **Author-Aware 中文 Anti-Slop** | 6 类 AI 腔（微表情模板/翻译腔/对称排比/升华尾句/节拍均质/二阶 AI 套路）超标 ≥3 处且 ≥2.5/千字则阻断 | **原著自身密度 ≤2× 容差内自动豁免**，不洗白作者本色 |

---

## 3. Critic-Refiner 最多两轮收敛闭环

1. **读取 `revision_directives`**：报告末尾直接列出最多 6 条带行号/特征名的外科手术式修改指令（如「压低 `虚词「仿佛」(3.9x)`」「砍掉第 12 行 `空气仿佛凝固`」「补回 `破折号` 与 `6-10字短句`」）。
2. **局部定向重写并验证单调收敛（`--prev`）**：
   ```bash
   python ./scripts/aps.py calibrate --profile-json ./out/style_profile.json --trial trial_r2.txt --baseline baseline.txt --prev ./out/cal_r1.json --work-dir ./work --out ./out/cal_r2.json
   ```
3. **停止条件（防死磕）**：若连续两轮精修后 `convergence_delta.converged == false`（距离未降或硬指标仍失败），说明**问题不在写作发挥而在蓝图**，应回退重写 `style_anchors` 与 `craft_cards` 后重跑 `build`。
4. **五维人工/Agent 盲测**：将去标签的 `baseline.txt` 与最终 `trial.txt` 并列，按 `blind_review_rubric` 逐项盲测。

---

## 4. Phase 6：打包独立作家 Skill 或导出番茄风格包

### 6a. 编译独立可安装作家 Skill

```bash
python ./scripts/aps.py export-skill ./out/style_profile.json --out-dir ./my-writer-skill --name my-writer-skill --title "目标文风写作"
```

导出目录包含精简 `SKILL.md`、`references/*`（风格锚点与骨架 / 机制卡 / 场景与声纹 / 反 AI 腔编辑测试）以及内嵌指纹与基线的零依赖单文件校准尺 `scripts/check_style.py`，长篇连载每写一章即可随时运行 `python ./scripts/check_style.py chapter.txt` 防止文风衰减。

### 6b. 导出 `fanqie-novel-studio` 可插拔风格包

```bash
python ./scripts/aps.py export-pack ./out/style_profile.json --format fanqie --out-dir ./my-fanqie-book --title "靶向冷硬流"
```

向既有或新建长篇作品目录写入 `设定/风格.md`、`参考/借用.md` 与 `设定/style_gate.json`（已存在非空 `风格.md`/`借用.md` 时默认保护不覆盖，确认覆盖须加 `--force`），可直接在 `fanqie-novel-studio` 中通过 `novel.py style-drift` 与工作台实时监测长篇文风漂移。
