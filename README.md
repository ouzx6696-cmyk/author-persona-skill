# Author Persona Skill

**把一部长篇小说，解构成可验证、可复用的中文写作风格蓝图。**

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](scripts/aps.py)
[![Version 13.1.0](https://img.shields.io/badge/Version-13.1.0-2ea44f.svg)](SKILL.md)
[![Zero dependencies](https://img.shields.io/badge/Dependencies-0-6f42c1.svg)](scripts/aps.py)

`author-persona-skill` 是一个面向 AI Agent 的中文小说文风解构工具包。它把“文风像不像”从主观印象变成可计量、可证伪、可复用的证据：从全书语料中提取风格指纹与原著基线，经过分层精读和脱敏建模，最终编译成可独立安装的作家 Writing Skill，或供 [fanqie-novel-studio](https://github.com/ouzx6696-cmyk/fanqie-novel-studio) 使用的风格包。

## 核心能力

- **量化文风，不靠印象** — 从 48 个双字虚词、49 个功能字、标点、句长分布等提取 **134 维去主题特征**，以 Hellinger-Cosine 距离和 Leave-One-Out 自相似带判断漂移，并给出可解释的 Top-K 归因。
- **原著基线豁免的 Anti-Slop** — 六簇中文小说 AI 腔检测；先为原著建立 `slop_baseline`，只拦截偏离作者习惯的模型套路，避免把原生风格误判为 AI 味。
- **防泄密、防抄袭** — 四路专名警戒池、递归脱敏终检、Fail-Closed 隐私审计、ZeroStylus 去实词节奏骨架与全窗口 5-gram 精确 LCS 防复制检测。
- **可证伪的校准闭环** — Biber 五轴语域、跨时期精读证据覆盖、留出盲测与 Critic-Refiner 多轮收敛，输出具体到句段与特征的 `revision_directives`。
- **从风格报告直接到成品** — `export-skill` 生成独立作家 Skill 与零依赖 `check_style.py`；`export-pack --format fanqie` 生成给番茄小说工作室的可插拔风格包。
- **Agent-Native、纯标准库** — Python 3.10+，无需安装第三方依赖；[SKILL.md](SKILL.md) 负责渐进式披露与定性分析，CLI 负责确定性计量、取证与校验。

## 工作流

```text
survey → slice + 分层精读 → style_profile.json → build → persona / calibrate → export-skill / export-pack
```

| 阶段    | 入口                                                         | 做什么                                                                    |
| ------- | ------------------------------------------------------------ | ------------------------------------------------------------------------- |
| 1. 测绘 | `survey`                                                     | 清洗语料、分时期采样，计算七维指标、134 维文风指纹、Slop 基线与去实词骨架 |
| 2. 精读 | `slice` + [SKILL.md](SKILL.md)                               | 按时期、章节与 8 类风格焦点取证，达到跨时期阅读覆盖要求                   |
| 3. 建模 | [references/profile-schema.md](references/profile-schema.md) | Agent 在私有台账中完成精读，并写出脱敏的 `profile.json`                   |
| 4. 校验 | `build`                                                      | 校验 Schema、证据覆盖、`style_anchors`、脱敏与隐私后渲染风格档案          |
| 5. 校准 | `persona` / `calibrate`                                      | 编译作家分身，进行留出盲测、A/B 对比与多轮收敛                            |
| 6. 导出 | `export-skill` / `export-pack`                               | 输出独立作家 Skill，或给番茄小说工作室的可插拔风格包                      |

## 快速开始

环境要求：Python 3.10+，零第三方依赖。把 [SKILL.md](SKILL.md) 交给 Agent，可由 Agent 按阶段引导完成精读和建模；也可以直接运行 CLI：

```bash
git clone https://github.com/ouzx6696-cmyk/author-persona-skill.git
cd author-persona-skill

# 1. 全书测绘：输出语料窗口、量化指标、Slop 基线与去实词骨架
python scripts/aps.py survey 小说.txt --work-dir ./work --author "作者" --title "书名"

# 2. 定向精读取证
python scripts/aps.py slice ./work --focus monologue --era ERA_3 --limit 3

# 3. 依据 references/profile-schema.md 写出 ./work/profile.json

# 4. 校验 Schema、证据与隐私后渲染
python scripts/aps.py build ./work --profile ./work/profile.json --out-dir ./out --strict-anchors

# 5. 编译分身并做留出校准
python scripts/aps.py persona ./out/style_profile.json --scene conflict --out ./out/persona.md
python scripts/aps.py calibrate --profile-json ./out/style_profile.json --trial trial_r1.txt --baseline baseline.txt --require-beat-baseline --work-dir ./work --out ./out/cal_r1.json

# 6. 导出独立作家 Skill，或给番茄小说工作室的风格包
python scripts/aps.py export-skill ./out/style_profile.json --out-dir ./exported-writer --name my-writer --title "靶向风格写作"
python scripts/aps.py export-pack ./out/style_profile.json --format fanqie --out-dir ./my-fanqie-book --title "靶向冷硬流"
```

## 文档

| 入口                                                                               | 内容                                           |
| ---------------------------------------------------------------------------------- | ---------------------------------------------- |
| [SKILL.md](SKILL.md)                                                               | Agent 执行入口：六阶段流程、建模规则与验收标准 |
| [references/methodology.md](references/methodology.md)                             | 方法论、五轴语域与精读取证指南                 |
| [references/profile-schema.md](references/profile-schema.md)                       | `profile.json` Schema 契约与质量闸门           |
| [references/calibration-guide.md](references/calibration-guide.md)                 | 留出盲测、三维校准与 Critic-Refiner 收敛指南   |
| [references/desensitization-and-demos.md](references/desensitization-and-demos.md) | 公私隔离、专名防线与示范防失真                 |
| [scripts/aps.py](scripts/aps.py)                                                   | CLI 入口；核心实现位于 `scripts/aps_core/`     |
| [assets/profile_skeleton.json](assets/profile_skeleton.json)                       | 风格档案骨架模板                               |
| [tests/](tests/)                                                                   | 纯标准库回归测试套件                           |

## 开发与验证

```bash
python -W error::SyntaxWarning -m compileall -q scripts tests
python -W error::SyntaxWarning -m unittest discover -s tests -t . -v
```

## 相关项目

想把风格包直接用于长篇创作？搭配 [fanqie-novel-studio](https://github.com/ouzx6696-cmyk/fanqie-novel-studio) 使用。

## 许可证

本项目自 2026-12-20 起按 [MIT + NO CLAUDE License（MITNC-1.0）](LICENSE) 提供。该许可证属于 **source-available（源代码可用）** 许可证，而非 OSI 认可的开源许可证；此前已发布的版本仍按其发布时随附的许可证提供。
