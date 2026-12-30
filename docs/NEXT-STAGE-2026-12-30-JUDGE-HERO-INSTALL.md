# 下一阶段落地报告 · LLM judge 通道 + 英雄查询 benchmark + MiniMax Code 安装

- 日期：2026-12-30
- 仓库：`F:\soft\00selfmade\skill-forge`（v0.3.2 → v0.3.3；**零 git 写**）
- 上游依据：`docs/REVIEW-2026-12-30-SKILL-FORGE.md` § 6 第 1/2/5 项；`docs/PLAN-2026-12-30-GBRAIN-DECOUPLING.md`
- 用户要求：继续推进复核报告 § 6，优先「接通 LLM judge 通道」，其次「benchmark 升级为英雄查询集并接进评分提示词」，再次「装进 MiniMax Code 技能目录」；LLM judge 直接采用调用 skill 的软件已配置好的大模型；结论写入本仓库 `docs/`；单轮工具调用 ≤ 10；破坏性验收只碰自建夹具。

---

## 1. 背景与起点

复核报告（v0.3.2）确认闸门与自身合规度已修好，但 § 6 仍开放：

1. LLM 评分通道缺失：无 `ANTHROPIC_BASE_URL` / 可用 llm-call 通道，Phase 4 只能 `rubric-skipped`；
2. benchmark 15 行只是模板循环（3 条 × 5），Phase 4 未消费；
3. `docs/SKILL-DESIGN-GUIDE.md` 自述数字过期（文档债）；
4. 跨模型族 eval 无证据；
5. `D:\Users\Duanyi\.minimax\skills\` 下没有 skill-forge 副本。

本轮目标 = 1 + 2 + 5。第 3/4 项仍开放（见 § 6）。

## 2. 裁决与设计

### 2.1 Host 配置的 LLM judge 通道（直接复用调用方已配置模型）

- 新增 `find_host_config()`：按顺序定位 MiniMax Code 的活动 `config.yaml`
  1. 显式覆盖 `SKILL_FORGE_JUDGE_CONFIG`（或 CLI `--rubric-config <path>`）；
  2. 运行时数据目录环境变量 `__MAVIS_PARENT_DATA_DIR` / `MINIMAX_DATA_DIR` / `MINIMAX_HOME`；
  3. 否则在候选路径中取 **mtime 最新** 的 `config.yaml`：`~/.minimax/config.yaml`、`~/minimax/config.yaml`，Windows 上再扫其它盘符的 `<X>:\Users\<user>\.minimax\config.yaml`。
  - 本机实测：`Path.home()` 在 `C:\Users\Duanyi`，C 盘 config 是 2026-09-28 的旧配置（`defaultModel=minimax/MiniMax-M3`）；活动配置在 `D:\Users\Duanyi\.minimax\config.yaml`（2026-12-30 更新），因此 mtime 规则正确选中 D 盘。
- `resolve_host_judge_config()` 解析 `defaultModel` 与 provider：
  - `custom_provider:<id>/<model>`（如 `custom_provider:provider-c8c31f/DeepSeek-Flash`）读 `custom_provider[id]`；`provider/<model>` 读 `provider[id]`（`npm` 含 anthropic / openai 映射协议）；
  - 支持 `api: anthropic-messages` → Anthropic Messages HTTP，`api: openai-completions` → OpenAI Chat Completions HTTP；
  - `apiKey` 支持字面值以及 `$ENV` / `env:ENV` 引用；**key 永不打印**，Phase 4 只回显解析出的 `model_ref`；
  - 协议/密钥/地址不可用 → 返回 `None`（按 RULING-1 视为无 judge，跳过 rubric 并警告）。
- Anthropic endpoint 组 URL 规则：base 以 `/v1` 结尾只补 `/messages`；否则补 `/v1/messages`（兼容 `https://api.minimax.cn/anthropic` 与 `https://.../v1`）。
- CLI：
  - `--rubric-transport` 新增 `host`（choices: `auto|host|http|script`）；`host` 单独使用即启用已配置 `defaultModel`，`auto` 依次尝试 host → http env → script；
  - `--rubric-model auto|host|default` 等价取配置的 `defaultModel`；显式 ref（如 `minimax/MiniMax-M3`）可指定另一模型；
  - `--rubric-config <path>` 覆盖配置文件路径；
  - **保留 RULING-1**：既不给 `--rubric-model` 也不给 `--rubric-transport host` 时仍跳过 rubric（测试不会误触网络；旧契约不变）。
  - Phase 4 marker 回显解析后的模型：`llm=0.95@custom_provider:provider-c8c31f/DeepSeek-Flash`。

### 2.2 benchmark 升级为英雄查询集并接入评分提示词

- `scripts/bootstrap_benchmark.py`：
  - 优先读取目标技能的 `references/hero-queries.md`（与 `scripts/author.py` 生成的表结构一致），`parse_hero_queries()` 解析三张表：Positive（`expected=match`）、Negative（`no-match`）、Neighbor-confusion（`no-match`）；跳过表头/分隔行/`_(none yet)_` 占位行；
  - 每行 JSONL 携带 `task_id=hero-<kind>-NNN`、`kind`、`expected`、`query`、`why`、`task`（含查询与期望路由决策）、`judge`（保留 `kind: rule`）；
  - `n_tasks` 仍严格等于行数（英雄查询不足时确定性循环）；
  - 无 `references/hero-queries.md` 的目标回退旧 root-cause 模板桶（旧测试与无英雄文件技能不破）；
  - 哨兵更新为 `# HERO_QUERY_EVAL_SET`。
- `scripts/judge_triple.py`：
  - `rubric_prompt(..., benchmark=...)` 与 `judge(..., benchmark=...)` 新增 benchmark 入参；
  - 读取 JSONL（跳过 `#` 注释行，最多 20 行），渲染 `HERO QUERIES / BENCHMARK (routing eval set; ...)` 块进评分提示词；评分标准新增「Hero-query routing」一条：描述+triggers 必须命中 POSITIVE、避开 NEGATIVE/NEIGHBOR；
  - benchmark 文件缺失/不可读时安静省略该块，不崩溃；不传 benchmark 时行为与旧版一致。
- `scripts/run.py`：把 Phase 2 产出的 `bench` 路径传给 `judge(..., benchmark=bench)`。

### 2.3 安装进 MiniMax Code 技能目录

- 创建目录 junction：`D:\Users\Duanyi\.minimax\skills\skill-forge` → `F:\soft\00selfmade\skill-forge`（与 Claude 侧一致，实时跟随仓库，不复制过期副本）。
- 实测：`SKILL.md visible => True`，`LinkType=Junction`，读取到的版本为 `version: 0.3.3`。

## 3. 改动文件

| 文件 | 变更 |
|---|---|
| `scripts/_lib/llm_channel.py` | 新增 host config 发现/解析、OpenAI 兼容调用、`make_host_judge_call()`、Anthropic URL 规则、统一 `_post_json()` |
| `scripts/run.py` | `--rubric-transport host` / `--rubric-config` / `--rubric-model auto\|host`、Phase 4 回显解析模型、把 benchmark 传入 `judge()` |
| `scripts/bootstrap_benchmark.py` | 英雄查询解析与行生成（回退模板保留）、新哨兵 `# HERO_QUERY_EVAL_SET` |
| `scripts/judge_triple.py` | benchmark 读入/渲染进评分提示词、`judge()`/`rubric_prompt()` 新入参 |
| `SKILL.md` | version 0.3.3；Run it 增加 `--rubric-transport host`；Phase 2/4 与验证清单更新；新增一条 Rationalization |
| `docs/SKILL_REFERENCE.md` | 输出契约、benchmark 格式、host judge 通道、英雄查询说明 |
| `docs/REVIEW-2026-12-30-SKILL-FORGE.md` | § 6 顶部加状态更新指向本文件 |
| `README.md`、`docs/foundry-details.md`、`docs/DEPLOYMENT.md`（含 SKILL.md 快照重建）、`tests/test_run.py` | 移除旧哨兵/旧 benchmark 叙述，同步 v0.3.3 |
| `tests/test_bootstrap_benchmark.py` | 哨兵断言更新为 `# HERO_QUERY_EVAL_SET` |
| `tests/test_host_judge_channel.py`（新） | 16 条：发现优先级、最新 mtime、custom_provider anthropic/openai、builtin npm、禁用 provider、`$ENV` key、缺失文件、真实 HTTP 形态（mock urlopen）、v1 不重复 |
| `tests/test_hero_benchmark.py`（新） | 7 条：解析三张表、英雄行生成+循环、无英雄文件回退、提示词包含英雄查询、缺失 benchmark 容错、judge 传 benchmark、run 的 `--rubric-transport host` 接线 |

## 4. 验证证据（全部本轮实跑）

| 验证 | 结果 |
|---|---|
| `python -m pytest -q` | **233 passed in 3.07s**（v0.3.2 为 210；新增 23 条并更新 1 条旧断言） |
| host 配置解析 | `protocol=anthropic`、`base_url=https://api.minimax.cn/anthropic`、`model=DeepSeek-Flash`、`model_ref=custom_provider:provider-c8c31f/DeepSeek-Flash`、`config_path=D:\Users\Duanyi\.minimax\config.yaml`（key 仅打印长度 125） |
| 真实 judge 最小调用 | 提示词要求只回 `0.5` → 返回 **0.5（1.3s）**，走 `custom_provider:provider-c8c31f/DeepSeek-Flash` |
| 端到端夹具（自建 `%TEMP%\sf-e2e-v033`，含 `references/hero-queries.md`） | `--scope improve --candidate candidate.md --rubric-transport host`：Phase 2 生成 `hero-positive-001/002/003` 行；Phase 4 `det=True llm=0.95@custom_provider:provider-c8c31f/DeepSeek-Flash spot=None violations=0 accept=True`；Phase 5 写 `best.md`；`EXIT=0`；`audit-report.md` `verdict: accept` |
| 自身成本/合规 | `index=97tok`（预算 ~100）、`load=1604tok`（预算 ~5000）、`validate_skill_frontmatter()` 返回 `[]`（0 warning） |
| MiniMax Code 安装 | `D:\Users\Duanyi\.minimax\skills\skill-forge` junction 可见，`SKILL.md` 版本 0.3.3 |
| 残留旧哨兵引用 | 仅 `docs/foundry-details.md:134` 的历史说明（“it was `# BOOTSTRAP_PENDING_REVIEW` before…”），非依赖 |
| git 写 | 无（未 `git add` / `commit` / `push`；`git status` 中的大量改动是上一轮 gbrain 解耦遗留，本轮未触碰） |

## 5. 已验证 / 推断 / 未验证

- **已验证**：上述测试、真实模型调用、端到端夹具、junction 可见、成本与 frontmatter 校验。
- **推断**：唯一实验性的点是评分提示词新增 hero-query 路由标准对模型打分的稳定影响；单次夹具得 0.95 不能证明跨样本稳定性。
- **未验证**：未单独用真实模型跑「明显更差候选被 <0.6 拒绝」的新夹具（拒绝阈值仍由 `tests/test_judge_triple.py` 的单测覆盖）；未跑跨模型族 eval（§ 6 第 4 项）。

## 6. 仍开放 / 下一阶段候选

1. ~~`docs/SKILL-DESIGN-GUIDE.md` 自述数字过期~~ — **已修（2026-12-30 后续轮）**：英中双语共 40 处替换（`SKILL.md` 974 词/正文 921 词 94 行、description 19 词行 4-6、3 条 triggers、5 正例、index 97 tok/load 1,604 tok、gotcha 6/5/8 等），详见 `docs/XFAMILY-EVAL-2026-12-30.md` § 1。
2. ~~跨模型族 eval 无证据~~ — **已补（2026-12-30 后续轮）**：DeepSeek-Flash / qwen4-max / MiniMax-M4 三族 × good/padded/bad 三候选共 9 次实测，裁决一致（good/padded accept rc=0、bad refuse rc=2）且三族均为 good > padded，详见 `docs/XFAMILY-EVAL-2026-12-30.md` § 2。
3. ~~git 提交仍由用户决定（本轮零 git 写）~~ — **已完成（2026-12-31 收口轮）**：commit/push 到 GitHub + README 同步，详见 `docs/CLOSEOUT-2026-12-31.md`。

## 7. 回归命令

```powershell
cd 'F:\soft\00selfmade\skill-forge'
python -m pytest -q                       # 期望 233 passed
python -c "from scripts._lib.llm_channel import resolve_host_judge_config as r; s=r(None); print(s.protocol, s.base_url, s.model_ref, s.config_path)"
python -m scripts.run --skill "$env:TEMP\sf-e2e-v033\skill" --scope improve --candidate "$env:TEMP\sf-e2e-v033\candidate.md" --rubric-transport host
```

## 8. 本轮工具坑（勿重试）

- 本机存在两份 `config.yaml`：C 盘 `C:\Users\Duanyi\.minimax\config.yaml`（2026-09-28，旧模型）与 D 盘 `D:\Users\Duanyi\.minimax\config.yaml`（活动）；不能用 `Path.home()` 单点推断，也不能只读第一份，需按 mtime 选最新并允许环境变量/CLI 覆盖。
- 测试机自身有活动 `config.yaml`：若在缺省 `--rubric-model` 时自动接 host judge，现有测试会真实联网；因此保留 RULING-1 的「缺省跳过」，用显式 `--rubric-transport host` / `--rubric-model auto` 启用。
- 上下文里从摘要抄的数字不可信：本轮最终验证全部回读盘上产物（233 passed、index=97、load=1604、junction 可见）。
- 文档批量同步用 Python 严格断言每处替换次数为 1，避免静默 NO MATCH。
