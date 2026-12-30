# 复核报告 · skill-forge v0.3.0 → v0.3.2

- 日期：2026-12-30
- 仓库：`F:\soft\00selfmade\skill-forge`（未提交，零 git 写）
- 触发：用户要求「复核优化后的 skill-forge，确保确实能起到优化 skill、让 skill 符合最优化实践的作用」
- 方法：**读码 + 实测 + 独立审查器交叉验证**。所有结论都有跑过的命令或实机输出，不是读代码推测的。
- 结论：**v0.3.0 修掉了「依赖 gbrain」这个硬故障，但它作为"优化器"是不合格的**——闸门形同虚设、评分表自己的标准会被自己的工具拒绝、自己给自己发假绿灯。v0.3.2 修掉了这一层。

---

## 1. 复核前的状态（实测）

| 项 | v0.3.0 实测 |
|---|---|
| 测试 | 199 passed |
| 自身 index 层 | **130 tok（预算 ~100，OVER）**，`validate_skill_frontmatter()` 返回 1 条 warning |
| 自身 `SKILL.md` 自审 | `audit(Path('.'))` → `root_cause=contract`，"audit.py imports undefined" |
| 判定闸门 | 只查 `name` 存在 + description 以 `use when` 开头 + 正文无 `TODO`/`TBD` |
| LLM 评分 | 本机无 judge 通道 → `rubric-skipped`（**闸门实际只有 1 个真判官**） |
| 第三判官（人工抽查） | `--spot-check N` 被写死成 `{"verdict": True}`——**盖章不看东西** |
| benchmark | 15 行 = 3 条模板循环 5 遍，**Phase 4 从不消费它** |
| 审计的"证据" | `AuditReport.evidence` 收集了原则违规，**但从头到尾没有打印到任何地方** |

## 2. 实测复现（三个决定性实验）

夹具：自造的坏技能 `%TEMP%\sf-review-bad`（description 是关键词堆砌、无 triggers、无 Gotchas、含 TODO）。

| 实验 | v0.3.0 结果 | 判定 |
|---|---|---|
| **A**：合格候选（Use when + Gotchas + 阶段 + 校验清单） | accept，best.md = 候选内容 | 改写通道本身是通的 ✓ |
| **B**：description 写 `Load when …` 的**评分表合规**候选 | `det=False` → **refuse (rc=2)** | ✘ 工具拒绝了自己评分表允许的写法（评分表第 2 行明说 "Load when" 与 "Use when" 等价） |
| **C**：臃肿、无 Gotchas、无阶段、纯教程话的候选 | **accept (rc=0)，best.md 落盘** | ✘ 闸门无法区分好坏：**这正是"不符合最优化实践却被放行"** |

实验 C 是本轮复核的核心证据：一个"明显不合格"的技能被放行了，因为 (1) LLM 评分通道没配、(2) 抽查判官是盖章的、(3) 确定性闸门只查三件事。

## 3. 独立审查器交叉验证（verifier 子会话，按仓库自带评分表评 SKILL.md）

- **B1/B2（阻塞）**：`SKILL.md` 自己的验证清单第 81-82 行写着「`validate_skill_frontmatter()` 返回 `[]`」「index ≤ ~100 tok」——**两行都是假的**（实测 1 条 warning、130 tok）。一个以"可测量"为卖点的元技能，给用户发假绿灯。
- **B3（阻塞）**：全文 **0 条 read-conditions**——从未说明"什么条件下读哪个附属文件"，hub→spoke 的加载契约断链。
- **M7**：description 与 `when_to_use:` 语义重复（评分表第 3 行不过），且**该行没有任何代码实现**。
- **N7**：契约扫描的字面量 `"does_not_exist"` 就写在 `audit.py` 自己的扫描行里 ⇒ **skill-forge 审计自己 = 契约损坏**。
- **M3**：benchmark 15 行只有 3 个不同 task，且不被任何闸门消费。
- **M1**：「v3 specifics」272 词的 changelog 留在正文，与 `docs/SKILL_REFERENCE.md` 主题重复 7/7。
- 评分表 14 行：通过 5 / 部分 1 / **不通过 6** / 无证据 1 / 不适用 2。**VERDICT: FAIL**。

## 4. 本轮修复清单（全部已落地并实测）

### 4.1 判定闸门（这是"确保真的能优化"的核心）

| # | 缺陷 | 修复 | 证据 |
|---|---|---|---|
| F1 | 闸门只查 3 件事，坏技能照样放行 | 新增**核心实践闸门** `core_violations()`：缺路由触发前缀 / description 超 50 词 / 无 Gotchas 小节 / 有 `TODO`·`TBD` → **拒绝**，并在报告里逐条列出 | 实验 C 由 accept 翻转为 `violations=1 accept=False rc=2` |
| F2 | `Load when` 被误判（违反自家评分表） | `frontmatter.has_routing_prefix()` 统一判据，`Use when`/`Load when` **等价**；审计与闸门同步 | 实验 B 由 refuse 翻转为 `accept=True rc=0` |
| F3 | 审计证据从不打印 | 报告新增 **`## Findings`** 段：`[target]` 审计证据 / `[candidate]` 候选的 frontmatter+body 警告 / `[gate]` 闸门违规 | 报告实测列出 13 条 finding |
| F4 | 抽查判官被写死成通过 | `--spot-check` 只表示"人看过"；**裁决必须用 `--spot-verdict accept\|reject` 显式给出**，不给就**跳过**（绝不默认通过） | 新增 2 条回归测试 |
| F5 | 基线记的是候选的 SHA → 每次 `--candidate` 都误报"SKILL.md 漂移" | 基线改为记**目标 SKILL.md** 的 SHA（与 `docs/SKILL_REFERENCE.md` 的承诺一致） | 第二次运行不再出现漂移告警 |
| F6 | 契约扫描自匹配、误伤 | 改为匹配**真实 import 语句**（`^\s*(from\|import)\s+[\w.]*does_not_exist\b`），不再匹配任何"提到"该字面量的地方 | `audit(自身)` 不再报 contract；提及型夹具不再被误伤 |
| F7 | 闸门从未消费 benchmark，调用方误以为它参与判定 | Phase 2 明确标注为"待人工评审产物，Phase 4 不据此打分" | SKILL.md + 参考文档均已改写 |

### 4.2 SKILL.md 自身（按自家评分表重写）

- **frontmatter 瘦身**：index 层 **130 → 92 tok**（预算 100），`validate_skill_frontmatter()` **0 warning**（之前 1 条）；删掉与 description 语义重复的 `when_to_use` 措辞、`tools:` 列表下沉到正文。
- **补上 0 → 3 条 read-conditions**：新增「Read these files when」三行表（SKILL_REFERENCE / PRINCIPLES / foundry-overview）。
- **补「When to use」小节**（PRINCIPLES § 2.2 要求 to-use 与 NOT-to-use 并重）。
- **新增「Run it」小节**：给出唯一正确的调用方式 `python -m scripts.run --skill <dir> --scope improve --candidate <rewritten.md>`——**之前全文没有任何可执行命令**。
- **修正一条说反的 Red Flag**：原文写"直接改 SKILL.md 会导致 Phase 4 判定未改动的文件"（与代码相反）。真实的坑是反过来的：**改写写进目标文件 → 基线=改写 → 这一轮什么都没测**；正确做法是写独立文件 + `--candidate`。
- **删掉死句**："No external tool is required."（Pascal 不过）、"v0 gate was 500 words…" 段。
- **「v3 specifics」272 词 changelog 下沉**到 `docs/SKILL_REFERENCE.md`（正文 970 → 874 词，load 1554 → 1369 tok）。
- **`docs/DEPLOYMENT.md` 内嵌快照**同步为实时文件。
- **`docs/PRINCIPLES.md`** 修正一条虚报代码能力的表述（原文称 audit.py 会检查 `## Output Format` 小节，实际没有）。

### 4.3 测试

新增 `tests/test_review_v032.py`（11 条回归测试，逐条钉住上面每个缺陷），
并修正 1 条编码旧契约的旧测试（契约扫描的语义从"提到字面量"改成"真实 import"）。
**210 passed**（v0.3.0 为 199）。

## 5. 复核后的实测结论

| 问题 | v0.3.0 | v0.3.2 |
|---|---|---|
| 合格候选能被接受并落地 | ✓ | ✓ |
| 评分表合规的 `Load when` 写法 | ✘ 被拒 | ✓ 通过 |
| 明显不合格的候选 | ✘ 被放行 | ✓ 被拒（`violations=1`） |
| 报告说清"哪里不合规" | ✘ 只有 root_cause | ✓ `## Findings` 三类来源 |
| 抽查判官 | 盖章 | 显式裁决，缺省跳过 |
| 自身合规度 | 假绿灯 | index 92/100、0 warning |

## 6. 仍未解决 / 下一阶段候选

> 状态更新（2026-12-30 后续轮）：第 1、2、5 项已落地并实测，见 `docs/NEXT-STAGE-2026-12-30-JUDGE-HERO-INSTALL.md`；第 3、4 项也已在后续轮收口，见 `docs/XFAMILY-EVAL-2026-12-30.md`。

1. **LLM 评分通道缺失**：本机无 `ANTHROPIC_BASE_URL`/`ANTHROPIC_AUTH_TOKEN`，只能走 `--rubric-script`（`llm-call` 技能）。闸门现在会**显式警告**"只按结构与核心实践放行，质量未经独立验证"——但要真正判"是否更好"，仍需接一个 judge 通道。**这是当前最大的能力缺口。**
2. **benchmark 仍未参与判定**：15 行模板（3 条循环）只作待评审产物。要让它真正有用，需要把它变成英雄查询集并接进评分提示词。
3. **`docs/SKILL-DESIGN-GUIDE.md` 的自述数字过期**（写 797 词/32 词/7 条 triggers/10 条正例，实测 874 词/19 词/3 条/5 条）——文档债，不影响功能。
4. **跨模型族 eval** 无证据；`--rubric-model` 只能指定单一模型。
5. **安装面**：本机 `D:\Users\Duanyi\.minimax\skills\` 下仍**没有** skill-forge 副本（Claude 侧 junction 已修好）。要真正"用起来"，还需把它装进 MiniMax Code 的技能目录。

## 7. 复核方法论（可复用）

复核一个"优化器"型 skill，不能只读它的规则，必须：
1. **造一个"明显不合格"的靶子**（自建夹具，不碰用户数据），
2. **造一个"合格"的靶子**，含边界写法（如 `Load when`），
3. 跑全流程，看**通过/拒绝是否与自家评分表一致**，
4. 看**报告是否说清为什么**（有证据、无静默），
5. 再让**独立审查器**按自家评分表复评，防止自己给自己发绿灯。
