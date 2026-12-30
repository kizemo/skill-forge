"""v0.3.3: hero-query benchmark + rubric prompt integration + host transport."""
import json
from pathlib import Path

from scripts.audit import AuditReport
from scripts.bootstrap_benchmark import SENTINEL, bootstrap, parse_hero_queries
from scripts.judge_triple import judge, rubric_prompt

HERO = """# Hero queries for demo

## Positive queries (this skill SHOULD match)

| # | Query | Why this matches |
|---|---|---|
| 1 | "improve this skill" | matches the `triggers:` entry |
| 2 | "audit skill quality" | matches the `triggers:` entry |

## Negative queries (this skill should NOT match)

| # | Query | Why this skill is wrong |
|---|---|---|
| 1 | "create a brand-new skill from scratch" | creator lane |

## Neighbor-confusion queries (could match but is NOT this skill's lane)

| # | Query | Closer skill / why |
|---|---|---|
| — | _(none yet — the dangerous kind)_ | |
"""


def _pair(tmp_path: Path) -> tuple[Path, Path]:
    base = tmp_path / "base.md"
    cand = tmp_path / "cand.md"
    base.write_text("---\nname: x\ndescription: Use when A.\n---\n# base body\n", encoding="utf-8")
    cand.write_text(base.read_text(encoding="utf-8"), encoding="utf-8")
    return base, cand


def _bench(tmp_path: Path) -> Path:
    bench = tmp_path / "bench.jsonl"
    row = {
        "task_id": "hero-positive-001",
        "kind": "positive",
        "expected": "match",
        "query": "improve this skill",
        "task": 'Routing eval [positive] — query "improve this skill". Expected: match.',
        "judge": {"kind": "rule"},
    }
    bench.write_text(json.dumps(row) + "\n" + SENTINEL + "\n", encoding="utf-8")
    return bench


def test_parse_hero_queries_extracts_three_kinds_with_expectations():
    rows = parse_hero_queries(HERO)
    assert [(r["kind"], r["expected"], r["query"]) for r in rows] == [
        ("positive", "match", "improve this skill"),
        ("positive", "match", "audit skill quality"),
        ("negative", "no-match", "create a brand-new skill from scratch"),
    ]
    assert rows[0]["source"].endswith("#positive")


def test_bootstrap_builds_hero_query_rows_when_hero_file_exists(tmp_path):
    (tmp_path / "references").mkdir()
    (tmp_path / "references" / "hero-queries.md").write_text(HERO, encoding="utf-8")
    out = bootstrap(tmp_path, AuditReport("routing", 0.85, [], "improve"), n_tasks=5)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[-1] == SENTINEL
    payload = [json.loads(line) for line in lines[:-1]]
    assert len(payload) == 5
    assert all(row["task_id"].startswith("hero-") for row in payload)
    assert all(row["judge"]["kind"] == "rule" for row in payload)
    assert any(row["query"] == "improve this skill" for row in payload)
    # n_tasks > hero rows -> deterministic cycle across the three kinds
    assert [row["kind"] for row in payload[:4]] == [
        "positive", "positive", "negative", "positive",
    ]


def test_bootstrap_falls_back_to_templates_without_hero_file(tmp_skill_tree, tmp_path):
    out = bootstrap(tmp_skill_tree, AuditReport("prompt", 0.8, [], "improve"), n_tasks=3)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[-1] == SENTINEL
    payload = [json.loads(line) for line in lines[:-1]]
    assert len(payload) == 3
    assert all(row["task_id"].startswith("prom") for row in payload)
    assert "kind" not in payload[0]


def test_rubric_prompt_includes_hero_queries(tmp_path):
    base, cand = _pair(tmp_path)
    bench = _bench(tmp_path)
    prompt = rubric_prompt(cand, base, benchmark=bench)
    assert "HERO QUERIES" in prompt
    assert "improve this skill" in prompt
    assert "positive" in prompt and "match" in prompt


def test_rubric_prompt_survives_missing_benchmark(tmp_path):
    base, cand = _pair(tmp_path)
    prompt = rubric_prompt(cand, base, benchmark=tmp_path / "missing.jsonl")
    assert "HERO QUERIES / BENCHMARK (routing eval set" not in prompt
    assert "# base body" in prompt


def test_judge_passes_benchmark_to_the_llm_call(tmp_path):
    base, cand = _pair(tmp_path)
    bench = _bench(tmp_path)
    seen: list[str] = []

    def llm_call(prompt: str) -> float:
        seen.append(prompt)
        return 0.9

    judge(cand, base, AuditReport("prompt", 0.8, [], "improve"),
          llm_call=llm_call, benchmark=bench)
    assert seen
    assert "improve this skill" in seen[0]
    assert "HERO QUERIES" in seen[0]


def test_rubric_transport_host_uses_configured_model(tmp_path, monkeypatch, capsys):
    from scripts import run as run_mod
    from scripts._lib.llm_channel import HostJudgeSpec

    seen: dict = {}

    def fake_host(model=None, *, config_path=None, timeout=180, max_tokens=2048):
        def call(prompt: str) -> float:
            seen["prompt"] = prompt
            return 0.9
        return call, HostJudgeSpec(
            "anthropic", "https://api.example", "k", "judge-m",
            "custom_provider:p/judge-m", "cfg",
        )

    monkeypatch.setattr(run_mod, "make_host_judge_call", fake_host)

    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\n"
        "name: demo-skill\n"
        "description: Use when the demo needs a measurable check.\n"
        "triggers:\n"
        "  - check the demo\n"
        "---\n\n"
        "# demo-skill\n\n"
        "## Process\n\n"
        "1. Audit the target.\n"
        "2. Rewrite into a separate candidate file.\n"
        "3. Run the gate and materialize the report.\n\n"
        "## Gotchas\n\n"
        "- Never write the candidate into SKILL.md itself.\n"
        "- A skipped rubric is not proof of quality.\n",
        encoding="utf-8",
    )
    (skill / "references").mkdir()
    (skill / "references" / "hero-queries.md").write_text(HERO, encoding="utf-8")

    rc = run_mod.main([
        "--skill", str(skill), "--scope", "improve",
        "--rubric-transport", "host",
    ])
    assert rc == 0
    out = capsys.readouterr()
    assert "HERO QUERIES" in seen.get("prompt", "")
    assert "improve this skill" in seen.get("prompt", "")
    assert "llm=0.90@custom_provider:p/judge-m" in out.out
