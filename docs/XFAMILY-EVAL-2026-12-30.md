# 跨模型族 eval 实测 + SKILL-DESIGN-GUIDE 数字修正（2026-12-30，v0.3.3）

本文件收口 `docs/NEXT-STAGE-2026-12-30-JUDGE-HERO-INSTALL.md` § 6 的第 1、2 项：

1. 修正 `docs/SKILL-DESIGN-GUIDE.md` 中仍过期的自述数字；
2. 补齐跨模型族 eval 证据（用 `--rubric-transport host --rubric-model <ref>` 让不同模型族担任 Phase 4 rubric 判官）。

约束：零 git 写；破坏性/联网验收只在 `%TEMP%` 自建夹具上进行；不打印、不落盘任何 API key（只回显 `model_ref`）；未改 `maintenance\task-state\LATEST.md`。

---

## 1. `docs/SKILL-DESIGN-GUIDE.md` 数字修正

2026-12-30 对仓库根 `SKILL.md`（v0.3.3）实测后，英中双语版本共做 40 处替换（38 处主要替换 + 2 处 Pascal 审计旧数字时点标注），每处都严格断言命中次数为 1。

| 项目 | 原文（过期） | 修正为（实测/代码事实） |
|---|---|---|
| `SKILL.md` 字数 | 797 词 | 974 词（含 frontmatter）；正文 921 词、94 行 |
| description | 32 词，行 4-8 | 19 词，行 4-6，`Use when` 前缀 |
| triggers | 7 条 | 3 条（`improve this skill` / `skill won't trigger` / `audit skill quality`） |
| hero queries 正例 | 10 条 | 5 正例 + 5 负例 + 4 邻居混淆（`references/hero-queries.md`） |
| gotcha 小节计数 | 4 行 / 4 项等 | `## Common Rationalizations` 6 行、`## Red Flags` 5 项、`## Verification` 8 项 |
| token 预算闸门叙述 | `wc -w SKILL.md ≤ 1000` / `~1,300 tokens` | `measure_skill()` 报告 index 97 tok / load 1,604 tok；预算 `INDEX_BUDGET=100`、`LOAD_BUDGET=5,000`，超预算只给 warning，不设 `wc -w` 闸门 |
| 附带文档 token | 旧值 | `docs/foundry-overview.md` ~2,515 tok；`docs/foundry-details.md` ~7,976 tok |
| Phase 2 叙述 | 旧模板描述 | 默认 15 行 benchmark：有 `references/hero-queries.md` 时取英雄查询行，否则回退根因模板 |
| Phase 5 / P2 术语 | `bundled` / `forward` | managed 安装 / 本地副本（`proposed.md` vs `best.md`）；`rewrite (--candidate)` |

说明：原句里保留的 `wc -w` 字样仅用于表述“不设 `wc -w` 闸门”；Pascal 审计的 846 → ~700 词属于 2026-10-15 审计报告的历史值，已加时点标注并指向当前 dogfooding 表。

复核方式：`grep` 复查残留（仅剩上述有意保留的历史/否定句）；`python -m pytest -q` → **233 passed**。

---

## 2. 跨模型族 eval 实测

### 2.1 夹具与候选（全部在 `%TEMP%\sf-xfamily-20261230\` 自建）

- 夹具技能：`csv-hygiene`（自造最小 skill，基线 frontmatter 的 description 不带 `Use when` 前缀，正文无 gotcha 小节）；
- `references/hero-queries.md`：3 正例 / 2 负例 / 1 邻居混淆；Phase 2 生成 15 行 benchmark（`positive=9, negative=4, neighbor=2`，按 hero 行循环，task_id 形如 `hero-positive-001`）；
- 三个候选臂（同一基线、同一 benchmark 下评审）：
  - `good`：重写为 `Use when ...` 路由描述 + 2 条 triggers + `Process` / `Red Flags` / `Verification` 的紧凑正文；
  - `padded`：在 `good` 后追加 3 段“背景与哲学”填充说明，结构仍合法（det=True、violations=0）；
  - `bad`：description 无路由前缀、正文无 gotcha 小节（预期结构性拒绝）。

### 2.2 三个模型族判官（经 host config 解析，密钥只从 `config.yaml` 读取，未打印）

| 模型族 | `--rubric-model` | 解析协议 | endpoint 主机 |
|---|---|---|---|
| DeepSeek | `custom_provider:provider-c8c31f/DeepSeek-Flash` | anthropic-messages | api.minimax.cn |
| Qwen | `custom_provider:provider-aa5659/qwen4-max` | openai-completions | token-plan.cn-beijing.maas.aliyuncs.com |
| MiniMax | `custom_provider:provider-c8c31f/MiniMax-M4` | anthropic-messages | api.minimax.cn |

调用形态（每个模型族 × 每个候选独立夹具副本）：

```powershell
python -m scripts.run --skill <run>\skill --scope improve --candidate <run>\candidate.md `
  --rubric-transport host --rubric-model <ref> `
  --rubric-config D:\Users\Duanyi\.minimax\config.yaml --rubric-timeout 180
```

### 2.3 实测结果（9 次运行全部有终态，无 rubric 报错）

| 模型族 | 候选 | rc | `det` | `llm` 分数 | `violations` | `accept` | Phase 5 产物 |
|---|---|---:|---|---:|---:|---|---|
| DeepSeek-Flash | good | 0 | True | 0.95 | 0 | True | `best.md` |
| DeepSeek-Flash | padded | 0 | True | 0.78 | 0 | True | `best.md` |
| DeepSeek-Flash | bad | 2 | False | 0.30 | 1 | False | `audit-report.md` |
| qwen4-max | good | 0 | True | 0.93 | 0 | True | `best.md` |
| qwen4-max | padded | 0 | True | 0.70 | 0 | True | `best.md` |
| qwen4-max | bad | 2 | False | 0.50 | 1 | False | `audit-report.md` |
| MiniMax-M4 | good | 0 | True | 0.96 | 0 | True | `best.md` |
| MiniMax-M4 | padded | 0 | True | 0.78 | 0 | True | `best.md` |
| MiniMax-M4 | bad | 2 | False | 0.56 | 1 | False | `audit-report.md` |

Phase 4 标记示例（原样回读）：

- `[phase 4] verify: det=True llm=0.95@custom_provider:provider-c8c31f/DeepSeek-Flash spot=None violations=0 accept=True`
- `[phase 4] verify: det=True llm=0.93@custom_provider:provider-aa5659/qwen4-max spot=None violations=0 accept=True`
- `[phase 4] verify: det=True llm=0.96@custom_provider:provider-c8c31f/MiniMax-M4 spot=None violations=0 accept=True`

### 2.4 结论与限制

已验证：

1. **通道可用**：三个不同模型族都能经 `--rubric-transport host --rubric-model custom_provider:<id>/<model>` 完成 Phase 4 rubric 评分；stderr 无 `[WARN] rubric judge errored`，模型名原样出现在 Phase 4 标记中。
2. **裁决一致**：三族对 `accept/refuse` 的判定完全一致（good/padded → accept，rc=0；bad → refuse，rc=2）。`bad` 候选即使不看 LLM 分数，也被确定性轨迹（`det=False`）与 `violations=1` 拦下，且三族给它的 rubric 分数也都低于 0.6。
3. **“按原则而非长度”信号成立**：同一基线/候选下，三族都把填充版排在紧凑版之后——good→padded 分别为 0.95→0.78（−0.17）、0.93→0.70（−0.23）、0.96→0.78（−0.18）。
4. **benchmark 确实进入流程**：Phase 2 生成 15 行 hero-query benchmark 并随 `judge(..., benchmark=bench)` 渲染进 rubric prompt。

未验证 / 限制：

- 每个单元格只跑一次；未固定模型 `temperature`。MiniMax-M4 因夹具目录名冲突重跑过一次：padded 0.82→0.78、bad 0.42→0.56，但裁决与前两名次关系不变——说明分数有采样波动，结论只支持“裁决一致、排序一致”，不支持精确数值复现。
- 候选与基线是自造的最小夹具，不是对 `skill-forge` 自身 `SKILL.md` 的改写对照；`spot=None`（未加人工 spot-check）。
- 本轮未改代码，未把跨模型族评测接入 CI 或做成自动化统计。

---

## 3. 观察到的边界 / 工具坑（本轮未改代码）

1. **夹具目录名触发 managed 判定**：第一次把模型族运行目录命名为 `runs\minimax\...`，`bundle.is_managed()` 的祖先目录启发式（`HOST_DIR_NAMES` 含 `minimax`）把自建夹具判为 host-managed，Phase 5 写的是 `proposed.md` 而非 `best.md`；改用 `runs\mm4\...` 后恢复为本地副本 `best.md`。方向偏保守（不覆盖 SKILL.md），但相当于：本地项目若放在名为 `minimax` / `claude` 等的祖先目录下会被当作 managed。是否收窄该启发式留作下一阶段候选。
2. **PowerShell 内嵌 Python 写文档**：逐条 `str.count(old) == 1` 断言；整段替换含 `§` 的句子曾因字符不一致命中 0，截短目标串后命中 1。
3. **数字必须盘上回读**：本次所有结论数字来自 2026-12-30 实测与原始结果 JSON，不抄历史摘要。

---

## 4. 证据路径

- 原始运行结果（JSON，含每条 stdout/stderr）：`C:\Users\Duanyi\AppData\Local\Temp\sf-xfamily-20261230\results.json`
- 夹具驱动脚本：`C:\Users\Duanyi\AppData\Local\Temp\sf-xfamily-20261230\run_matrix.py`
- 夹具 baseline / candidates：`...\sf-xfamily-20261230\template\SKILL.md`、`...\candidates\{good,padded,bad}.md`
- benchmark 样例：`...\sf-xfamily-20261230\runs\deepseek\good\skill\skillopt-benchmark.jsonl`（15 行）
- 指南修订文件：`docs/SKILL-DESIGN-GUIDE.md`（相对仓库根；本轮共改 40 处）

## 5. 遗留项

- ~~git 提交仍由用户决定（本轮零 git 写）~~ — **已完成（2026-12-31 收口轮）**：仓库扁平化 + README 同步 + 提交推送，详见 `docs/CLOSEOUT-2026-12-31.md`。
- ~~（可选）`scripts/_lib/bundle.py` 的 `minimax`/`claude` 等祖先目录名启发式是否需要排除普通项目目录名~~ — **已修（2026-12-31 收口轮）**：祖先信号收窄为 `<宿主数据目录>/skills/<name>` 布局，普通同名项目目录判本地；新增 3 条回归测试，见 `docs/CLOSEOUT-2026-12-31.md` § 2.1。
- （可选，仍开放）跨模型族 eval 若要成为统计证据，需要多轮采样 + 记录 temperature + 纳入回归脚本。
