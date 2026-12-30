"""P0-2: the pluggable LLM channel that backs the Phase 4 rubric judge.

The rubric judge must be able to talk to a real model, and that model
should be a DIFFERENT source from whoever authored the candidate — a
judge that shares the author's blind spots is not a review, it is an
echo. The channel therefore always names the model explicitly, and
run.py echoes that name in the Phase 4 marker, so the operator can see
which model judged which candidate.

v0.3.3 adds the **host-configured channel**: the app that invokes the
skill (MiniMax Code) already has a configured model in its data dir
`config.yaml` (`defaultModel`, `provider`, `custom_provider`). The judge
can reuse that exact model + endpoint + key instead of requiring a
separate `ANTHROPIC_BASE_URL` env or the llm-call script. Nothing is
printed or logged from the config; only the resolved model ref is echoed.

Degradation contract (RULING-1): an ABSENT judge is skipped, never a
failure. This module keeps two kinds of absence distinct:

- **no judge configured / no script on this host** → `make_llm_call`
  returns `None` → the caller passes `llm_call=None` → the rubric is
  SKIPPED (RULING-1's original case).
- **a judge that IS configured but errors** (network, auth, an
  unparseable answer) → `RubricError`. The error is never silently
  converted into a score of 0.0, because 0.0 means "the judge said no"
  — a different claim from "the judge could not answer". The caller
  decides, and it must make the failure visible.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

__all__ = [
    "RubricError",
    "HostJudgeSpec",
    "make_llm_call",
    "make_http_llm_call",
    "make_openai_llm_call",
    "make_host_judge_call",
    "http_channel_from_env",
    "find_host_config",
    "resolve_host_judge_config",
    "parse_score",
    "discover_rubric_script",
    "default_launcher",
]


class RubricError(RuntimeError):
    """Raised when the judge channel is configured but could not deliver a
    score. Distinct from "no judge configured" (which is a skip)."""


# A bare number, optionally signed, not glued to word characters. The
# lookarounds keep "0.2.0" and "3-item" from being mis-read.
_SCORE_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])")


def parse_score(text: str) -> float:
    """Extract a 0..1 score from the judge's answer.

    Accepts a bare number, a labelled number ("SCORE: 0.72"), or a
    number inside prose. The LAST such number wins: a judge that
    reasons out loud tends to state its verdict last, and the verdict is
    what we asked for.

    Raises RubricError when no number can be found — an answer we cannot
    read is an error, not a zero.
    """
    matches = _SCORE_RE.findall(text or "")
    if not matches:
        raise RubricError(
            f"no score found in judge answer: {(text or '').strip()[:200]!r}"
        )
    value = float(matches[-1])
    return max(0.0, min(1.0, value))


def default_launcher() -> list[str]:
    """The Python launcher used to run the judge script.

    Windows: `py -3` (a bare `python` may not exist on a default
    install). Elsewhere: `python3`.
    """
    if os.name == "nt":
        return ["py", "-3"]
    return ["python3"]


def discover_rubric_script() -> Path | None:
    """Find the llm-call script on this host, or None.

    The script is a plain .py file shipped with the llm-call skill; the
    skill's own SKILL.md documents the invocation contract.
    """
    candidates = [
        Path.home() / ".minimax" / ".builtin-skills" / "llm-call" / "scripts" / "llm_call.py",
        Path.home() / ".claude" / "skills" / "llm-call" / "scripts" / "llm_call.py",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _as_text(value: str | bytes | None) -> str:
    """Normalize a subprocess stream to str.

    `text=True` normally yields str, but a caller may swap in a runner
    that yields bytes; the channel must not explode on that.
    """
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return value


# ---------------------------------------------------------------------------
# HTTP protocol plumbing
# ---------------------------------------------------------------------------

def _anthropic_messages_url(base_url: str) -> str:
    """Build the Anthropic Messages endpoint from a base URL.

    Anthropic SDK style appends `/v1/messages` to a base such as
    `https://api.anthropic.com` or `https://api.minimax.cn/anthropic`.
    Some hosts already include `/v1` (AI-SDK-style), in which case only
    `/messages` is appended.
    """
    base = base_url.rstrip("/")
    if base.endswith("/messages"):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _openai_chat_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _post_json(url: str, headers: dict[str, str], payload: dict,
               timeout: int) -> dict:
    """POST JSON, mapping transport/HTTP failures to RubricError."""
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        raise RubricError(f"judge HTTP {e.code}: {detail}") from e
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise RubricError(f"judge channel failed: {e}") from e


def make_http_llm_call(*, base_url: str | None, api_key: str | None, model: str | None,
                       timeout: int = 120, max_tokens: int = 2048,
                       extra_headers: dict[str, str] | None = None) -> Callable[[str], float] | None:
    """Build the rubric's llm_call over an Anthropic-compatible HTTP endpoint.

    Why this exists alongside the script channel: the llm-call script on
    this host needs a MiniMax token that only the MiniMax app can refresh,
    so a standalone call 401s. The session's own Anthropic-compatible
    endpoint IS authenticated and synchronous — and its model pool is
    layered, so the judge can run on a DIFFERENT model from the one the
    candidate's author used (e.g. ANTHROPIC_DEFAULT_OPUS_MODEL vs
    ANTHROPIC_MODEL). An independent reviewer, in its own process, with
    no shared context.

    Only the `text` blocks of the response are read. A thinking block
    carries numbers of its own; the verdict is the text block.
    """
    if not (base_url and api_key and model):
        return None
    url = _anthropic_messages_url(base_url)
    headers = {
        "content-type": "application/json",
        "x-api-key": api_key,
        "authorization": f"Bearer {api_key}",
        "anthropic-version": "2023-06-01",
        **(extra_headers or {}),
    }

    def llm_call(prompt: str) -> float:
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        data = _post_json(url, headers, payload, timeout)
        text = "\n".join(
            block.get("text", "")
            for block in data.get("content", [])
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if not text.strip():
            raise RubricError("judge returned no text block")
        return parse_score(text)

    return llm_call


def make_openai_llm_call(*, base_url: str | None, api_key: str | None,
                         model: str | None, timeout: int = 120,
                         max_tokens: int = 2048,
                         extra_headers: dict[str, str] | None = None,
                         temperature: float | None = None) -> Callable[[str], float] | None:
    """Build the rubric's llm_call over an OpenAI-compatible chat endpoint."""
    if not (base_url and api_key and model):
        return None
    url = _openai_chat_url(base_url)
    headers = {
        "content-type": "application/json",
        "authorization": f"Bearer {api_key}",
        **(extra_headers or {}),
    }

    def llm_call(prompt: str) -> float:
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if temperature is not None:
            payload["temperature"] = temperature
        data = _post_json(url, headers, payload, timeout)
        choices = data.get("choices") or []
        text = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = msg.get("content")
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                text = "\n".join(
                    str(part.get("text", ""))
                    for part in content
                    if isinstance(part, dict) and part.get("type") in ("text", "output_text")
                )
        if not text.strip():
            raise RubricError("judge returned no text content")
        return parse_score(text)

    return llm_call


def http_channel_from_env(model: str | None) -> Callable[[str], float] | None:
    """Build the HTTP judge from the ambient Anthropic-compatible env.

    Uses ANTHROPIC_BASE_URL and ANTHROPIC_AUTH_TOKEN (or ANTHROPIC_API_KEY).
    Returns None when the environment does not carry a usable endpoint —
    the caller then falls back to the script channel or skips the rubric.
    """
    base_url = os.environ.get("ANTHROPIC_BASE_URL")
    api_key = os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY")
    return make_http_llm_call(base_url=base_url, api_key=api_key, model=model)


# ---------------------------------------------------------------------------
# Host-configured judge channel (v0.3.3)
# ---------------------------------------------------------------------------

HOST_CONFIG_ENV = "SKILL_FORGE_JUDGE_CONFIG"


@dataclass(frozen=True)
class HostJudgeSpec:
    """Resolved judge endpoint from the host app's config.yaml."""
    protocol: str      # "anthropic" | "openai"
    base_url: str
    api_key: str
    model: str         # model id sent to the API
    model_ref: str     # display ref echoed in the Phase 4 marker
    config_path: str


def _host_config_candidates(home: Path, *, scan_drives: bool) -> list[Path]:
    out: list[Path] = [
        home / ".minimax" / "config.yaml",
        home / "minimax" / "config.yaml",
    ]
    if scan_drives:
        try:
            parts = home.parts
            home_drive = home.drive.upper()
            if len(parts) > 1 and home_drive:
                tail = Path(*parts[1:])
                for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                    drive = f"{letter}:"
                    if drive == home_drive:
                        continue
                    out.append(Path(drive + os.sep) / tail / ".minimax" / "config.yaml")
        except (OSError, ValueError):
            pass
    return out


def find_host_config(home: Path | None = None, *,
                     scan_drives: bool | None = None) -> Path | None:
    """Locate the active MiniMax Code `config.yaml`, or None.

    Resolution order:
    1. `SKILL_FORGE_JUDGE_CONFIG` (explicit path override);
    2. data-dir env vars set by the runtime (`__MAVIS_PARENT_DATA_DIR`,
       `MINIMAX_DATA_DIR`, `MINIMAX_HOME`);
    3. otherwise the most recently modified of the candidate configs:
       `~/.minimax/config.yaml`, `~/minimax/config.yaml`, and on Windows
       the same user path on other drives (this host keeps its live data
       dir on D: while `Path.home()` is on C:; the C: copy is stale, so
       mtime picks the live one).
    """
    explicit = os.environ.get(HOST_CONFIG_ENV)
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
    for var in ("__MAVIS_PARENT_DATA_DIR", "MINIMAX_DATA_DIR", "MINIMAX_HOME"):
        raw = os.environ.get(var)
        if raw:
            p = Path(raw) / "config.yaml"
            if p.is_file():
                return p
    if home is None:
        home = Path.home()
    if scan_drives is None:
        scan_drives = os.name == "nt"
    found: list[tuple[float, Path]] = []
    seen: set[str] = set()
    for p in _host_config_candidates(Path(home), scan_drives=scan_drives):
        key = os.path.normcase(str(p))
        if key in seen:
            continue
        seen.add(key)
        try:
            if p.is_file():
                found.append((p.stat().st_mtime, p))
        except OSError:
            continue
    if not found:
        return None
    found.sort(key=lambda t: t[0], reverse=True)
    return found[0][1]


def _load_host_config(path: Path) -> dict | None:
    try:
        import yaml
    except Exception:
        return None
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _resolve_api_key(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw:
        return None
    if raw.startswith("env:"):
        return os.environ.get(raw[4:].strip()) or None
    if raw.startswith("$") and len(raw) > 1:
        return os.environ.get(raw[1:].strip()) or None
    return raw


def _protocol_for_provider(pconf: dict) -> str | None:
    npm = str(pconf.get("npm") or "").lower()
    api = str(pconf.get("api") or "").lower()
    blob = f"{npm} {api}"
    if "anthropic" in blob:
        return "anthropic"
    if "openai" in blob or "completions" in blob:
        return "openai"
    if "gemini" in blob or "google" in blob:
        return "gemini"
    return None


def _provider_index(cfg: dict) -> dict[str, tuple[dict, str, str]]:
    """provider id -> (provider_conf, protocol, ref_prefix)."""
    index: dict[str, tuple[dict, str, str]] = {}
    for pid, pconf in (cfg.get("provider") or {}).items():
        if not isinstance(pconf, dict):
            continue
        proto = _protocol_for_provider(pconf)
        if proto:
            index[str(pid)] = (pconf, proto, str(pid))
    for cid, cconf in (cfg.get("custom_provider") or {}).items():
        if not isinstance(cconf, dict) or cconf.get("enabled") is False:
            continue
        proto = _protocol_for_provider(cconf)
        if proto:
            index[str(cid)] = (cconf, proto, f"custom_provider:{cid}")
    return index


def _provider_has_model(pconf: dict, model: str) -> bool:
    models = pconf.get("models")
    return isinstance(models, dict) and model in models


def resolve_host_judge_config(model: str | None = None, *,
                              config_path: Path | str | None = None) -> HostJudgeSpec | None:
    """Resolve a judge model from the host app's config.yaml.

    `model` may be:
    - None / "auto" / "host" / "default" → the config's `defaultModel`;
    - `custom_provider:<id>/<model>` or `<provider>/<model>` → that entry;
    - a bare model id → the defaultModel's provider if it lists it, else
      the first provider that lists it.

    Returns None when no usable config/provider/key/protocol is found
    (the caller treats it as "no judge" per RULING-1). Never raises.
    """
    try:
        path = Path(config_path) if config_path is not None else find_host_config()
        if path is None or not path.is_file():
            return None
        cfg = _load_host_config(path)
        if not cfg:
            return None
        index = _provider_index(cfg)
        if not index:
            return None
        ref = model
        if ref in (None, "", "auto", "host", "default"):
            ref = cfg.get("defaultModel")
        if not isinstance(ref, str) or not ref.strip():
            return None
        ref = ref.strip()

        pid: str | None = None
        model_id: str | None = None
        if ref.startswith("custom_provider:") and "/" in ref:
            pid, model_id = ref[len("custom_provider:"):].split("/", 1)
        elif "/" in ref:
            pid, model_id = ref.split("/", 1)

        if pid is not None:
            entry = index.get(pid)
            if entry is None:
                return None
            pconf, proto, prefix = entry
        else:
            entry = None
            chosen: str | None = None
            default_ref = cfg.get("defaultModel")
            if isinstance(default_ref, str):
                dref = default_ref[len("custom_provider:"):] if default_ref.startswith("custom_provider:") else default_ref
                if "/" in dref:
                    dpid, _ = dref.split("/", 1)
                    cand = index.get(dpid)
                    if cand and _provider_has_model(cand[0], ref):
                        entry = cand
                        chosen = dpid
            if entry is None:
                for k, cand in index.items():
                    if _provider_has_model(cand[0], ref):
                        entry = cand
                        chosen = k
                        break
            if entry is None:
                return None
            pconf, proto, prefix = entry
            pid = chosen
            model_id = ref

        if not model_id or proto not in ("anthropic", "openai"):
            return None
        opts = pconf.get("options") or {}
        base_url = opts.get("baseURL")
        api_key = _resolve_api_key(opts.get("apiKey"))
        if not isinstance(base_url, str) or not base_url or not api_key:
            return None
        return HostJudgeSpec(
            protocol=proto,
            base_url=base_url,
            api_key=api_key,
            model=model_id,
            model_ref=f"{prefix}/{model_id}",
            config_path=str(path),
        )
    except Exception:
        return None


def make_host_judge_call(
    model: str | None = None, *,
    config_path: Path | str | None = None,
    timeout: int = 120,
    max_tokens: int = 2048,
) -> tuple[Callable[[str], float], HostJudgeSpec] | None:
    """Build the judge call using the host app's configured model."""
    spec = resolve_host_judge_config(model, config_path=config_path)
    if spec is None:
        return None
    if spec.protocol == "anthropic":
        fn = make_http_llm_call(
            base_url=spec.base_url, api_key=spec.api_key, model=spec.model,
            timeout=timeout, max_tokens=max_tokens,
        )
    else:
        fn = make_openai_llm_call(
            base_url=spec.base_url, api_key=spec.api_key, model=spec.model,
            timeout=timeout, max_tokens=max_tokens,
        )
    if fn is None:
        return None
    return fn, spec


def make_llm_call(*, model: str | None, script: Path | None,
                  timeout: int = 180,
                  launcher: list[str] | None = None,
                  extra_args: list[str] | None = None) -> Callable[[str], float] | None:
    """Build the rubric's llm_call, or None when no judge is configured.

    Returns a callable with the judge's signature
    `llm_call(prompt: str) -> float` (score in 0..1), or None when
    `model` is unset or `script` is missing — the RULING-1 "no judge"
    case, which the caller turns into a skipped rubric.

    The returned callable raises RubricError when the channel is
    configured but fails (non-zero exit, timeout, unreadable answer).
    """
    if not model:
        return None
    if script is None or not Path(script).is_file():
        return None
    cmd_prefix = [*(launcher if launcher is not None else default_launcher()),
                  str(script)]
    args_prefix = [*(extra_args or []), "--model", model]

    def llm_call(prompt: str) -> float:
        cmd = [*cmd_prefix, *args_prefix, "--prompt", prompt]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=timeout, text=True)
        except subprocess.TimeoutExpired as e:
            raise RubricError(f"judge timed out after {timeout}s") from e
        except (OSError, subprocess.SubprocessError) as e:
            raise RubricError(f"judge channel failed: {e}") from e
        stdout = _as_text(getattr(r, "stdout", ""))
        stderr = _as_text(getattr(r, "stderr", ""))
        if getattr(r, "returncode", 0) != 0:
            detail = (stderr or stdout).strip()[:300]
            raise RubricError(f"judge exited {r.returncode}: {detail}")
        return parse_score(stdout)

    return llm_call
