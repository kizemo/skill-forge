"""v0.3.3: the host-configured LLM judge channel (MiniMax Code config.yaml).

The judge can reuse the exact model + endpoint + key already configured
by the app that invokes the skill, instead of requiring a separate
ANTHROPIC_BASE_URL env or the llm-call script.
"""
import json
import os
from pathlib import Path

import pytest
import yaml

from scripts._lib import llm_channel as ch


class _FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload
        self.status = 200

    def read(self) -> bytes:
        return json.dumps(self._payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _write_cfg(p: Path, cfg: dict) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return p


def _cfg_anthropic() -> dict:
    return {
        "defaultModel": "custom_provider:prov-an/DeepSeek-Flash",
        "custom_provider": {
            "prov-an": {
                "name": "MiniMax (minimax.cn)",
                "kind": "custom",
                "enabled": True,
                "api": "anthropic-messages",
                "options": {
                    "baseURL": "https://api.example/anthropic",
                    "apiKey": "secret-key",
                    "authMode": "api-key",
                },
                "models": {"DeepSeek-Flash": {"name": "DeepSeek-Flash"}},
            }
        },
    }


def _cfg_openai() -> dict:
    return {
        "defaultModel": "custom_provider:prov-oa/gpt-judge",
        "custom_provider": {
            "prov-oa": {
                "name": "OpenAI-compatible",
                "kind": "custom",
                "enabled": True,
                "api": "openai-completions",
                "options": {
                    "baseURL": "https://oa.example/v1",
                    "apiKey": "oa-secret",
                    "authMode": "api-key",
                },
                "models": {"gpt-judge": {"name": "gpt-judge"}},
            }
        },
    }


def _clear_host_env(monkeypatch):
    for var in ("SKILL_FORGE_JUDGE_CONFIG", "__MAVIS_PARENT_DATA_DIR",
                "MINIMAX_DATA_DIR", "MINIMAX_HOME"):
        monkeypatch.delenv(var, raising=False)


# --- discovery -------------------------------------------------------------

def test_find_host_config_prefers_explicit_env(tmp_path, monkeypatch):
    _clear_host_env(monkeypatch)
    cfg = _write_cfg(tmp_path / "explicit.yaml", _cfg_anthropic())
    monkeypatch.setenv("SKILL_FORGE_JUDGE_CONFIG", str(cfg))
    assert ch.find_host_config(home=tmp_path / "home", scan_drives=False) == cfg


def test_find_host_config_uses_runtime_data_dir(tmp_path, monkeypatch):
    _clear_host_env(monkeypatch)
    data = tmp_path / "data"
    cfg = _write_cfg(data / "config.yaml", _cfg_anthropic())
    monkeypatch.setenv("MINIMAX_DATA_DIR", str(data))
    assert ch.find_host_config(home=tmp_path / "home", scan_drives=False) == cfg


def test_find_host_config_picks_newest_candidate(tmp_path, monkeypatch):
    _clear_host_env(monkeypatch)
    home = tmp_path / "home"
    old = _write_cfg(home / ".minimax" / "config.yaml", {})
    new = _write_cfg(home / "minimax" / "config.yaml", {})
    os.utime(old, (1000, 1000))
    os.utime(new, (2000, 2000))
    assert ch.find_host_config(home=home, scan_drives=False) == new


def test_find_host_config_returns_none_without_config(tmp_path, monkeypatch):
    _clear_host_env(monkeypatch)
    assert ch.find_host_config(home=tmp_path / "home", scan_drives=False) is None


# --- resolution ------------------------------------------------------------

def test_resolve_host_judge_config_uses_default_model(tmp_path):
    cfg = _write_cfg(tmp_path / "config.yaml", _cfg_anthropic())
    spec = ch.resolve_host_judge_config(None, config_path=cfg)
    assert spec is not None
    assert spec.protocol == "anthropic"
    assert spec.base_url == "https://api.example/anthropic"
    assert spec.api_key == "secret-key"
    assert spec.model == "DeepSeek-Flash"
    assert spec.model_ref == "custom_provider:prov-an/DeepSeek-Flash"


def test_resolve_host_judge_config_auto_means_default(tmp_path):
    cfg = _write_cfg(tmp_path / "config.yaml", _cfg_anthropic())
    spec = ch.resolve_host_judge_config("auto", config_path=cfg)
    assert spec is not None and spec.model == "DeepSeek-Flash"


def test_resolve_host_judge_config_builtin_provider_npm(tmp_path):
    cfg = _write_cfg(tmp_path / "config.yaml", {
        "defaultModel": "minimax/MiniMax-M3",
        "provider": {
            "minimax": {
                "name": "MiniMax",
                "npm": "@ai-sdk/anthropic",
                "options": {"baseURL": "https://agent.example/mavis/v1", "apiKey": "sixish"},
                "models": {"MiniMax-M3": {"name": "M3"}},
            }
        },
    })
    spec = ch.resolve_host_judge_config(None, config_path=cfg)
    assert spec is not None
    assert spec.protocol == "anthropic"
    assert spec.model == "MiniMax-M3"
    assert spec.model_ref == "minimax/MiniMax-M3"


def test_resolve_host_judge_config_openai_completions(tmp_path):
    cfg = _write_cfg(tmp_path / "config.yaml", _cfg_openai())
    spec = ch.resolve_host_judge_config(None, config_path=cfg)
    assert spec is not None
    assert spec.protocol == "openai"
    assert spec.base_url == "https://oa.example/v1"
    assert spec.model == "gpt-judge"


def test_resolve_host_judge_config_unknown_provider_is_none(tmp_path):
    cfg = _write_cfg(tmp_path / "config.yaml", _cfg_anthropic())
    assert ch.resolve_host_judge_config("nope/model", config_path=cfg) is None


def test_resolve_host_judge_config_disabled_custom_provider_is_none(tmp_path):
    raw = _cfg_openai()
    raw["custom_provider"]["prov-oa"]["enabled"] = False
    cfg = _write_cfg(tmp_path / "config.yaml", raw)
    assert ch.resolve_host_judge_config(None, config_path=cfg) is None


def test_resolve_host_judge_config_api_key_env_reference(tmp_path, monkeypatch):
    raw = _cfg_anthropic()
    raw["custom_provider"]["prov-an"]["options"]["apiKey"] = "$MY_JUDGE_KEY"
    cfg = _write_cfg(tmp_path / "config.yaml", raw)
    monkeypatch.delenv("MY_JUDGE_KEY", raising=False)
    assert ch.resolve_host_judge_config(None, config_path=cfg) is None
    monkeypatch.setenv("MY_JUDGE_KEY", "resolved-key")
    spec = ch.resolve_host_judge_config(None, config_path=cfg)
    assert spec is not None and spec.api_key == "resolved-key"


def test_resolve_host_judge_config_missing_file_is_none(tmp_path):
    assert ch.resolve_host_judge_config(None, config_path=tmp_path / "nope.yaml") is None


# --- calls -----------------------------------------------------------------

def test_host_judge_call_anthropic_posts_and_parses(tmp_path, monkeypatch):
    cfg = _write_cfg(tmp_path / "config.yaml", _cfg_anthropic())
    seen: dict = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["headers"] = dict(req.headers)
        seen["body"] = json.loads(req.data)
        return _FakeResponse({
            "content": [
                {"type": "thinking", "thinking": "candidate thinking 1 2 3"},
                {"type": "text", "text": "SCORE: 0.80"},
            ]
        })

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    got = ch.make_host_judge_call(config_path=cfg)
    assert got is not None
    call, spec = got
    assert call("judge this") == pytest.approx(0.80)
    assert seen["url"] == "https://api.example/anthropic/v1/messages"
    assert seen["body"]["model"] == "DeepSeek-Flash"
    assert seen["body"]["messages"][0]["content"] == "judge this"
    assert "secret-key" in str(seen["headers"])
    assert spec.model_ref == "custom_provider:prov-an/DeepSeek-Flash"


def test_host_judge_call_openai_posts_and_parses(tmp_path, monkeypatch):
    cfg = _write_cfg(tmp_path / "config.yaml", _cfg_openai())
    seen: dict = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        seen["headers"] = dict(req.headers)
        seen["body"] = json.loads(req.data)
        return _FakeResponse({"choices": [{"message": {"content": "0.25"}}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    got = ch.make_host_judge_call(config_path=cfg)
    assert got is not None
    call, spec = got
    assert call("judge this") == pytest.approx(0.25)
    assert seen["url"] == "https://oa.example/v1/chat/completions"
    assert seen["body"]["model"] == "gpt-judge"
    assert "oa-secret" in str(seen["headers"])
    assert spec.protocol == "openai"


def test_host_judge_call_returns_none_without_config(tmp_path):
    assert ch.make_host_judge_call(config_path=tmp_path / "missing.yaml") is None


def test_anthropic_url_does_not_double_v1(monkeypatch):
    seen: dict = {}

    def fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        return _FakeResponse({"content": [{"type": "text", "text": "0.5"}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    fn = ch.make_http_llm_call(base_url="https://agent.example/v1",
                               api_key="k", model="m")
    fn("p")
    assert seen["url"] == "https://agent.example/v1/messages"
