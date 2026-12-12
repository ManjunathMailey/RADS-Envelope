"""
LLM extractor: a local model served by Ollama, constrained to the Extraction JSON schema.

The model reads text and fills feature states with verbatim evidence. It never assigns a
category. `sample()` draws several stochastic extractions for the self-consistency estimate
used in consensus.py.
"""
from __future__ import annotations

import hashlib
import os
import time

from .schema import Extraction

MODEL = os.environ.get("RADS_MODEL", "qwen2.5:7b-instruct")
KEEP_ALIVE = "60m"
THINKING_PREFIXES = ("qwen3", "deepseek-r1", "gpt-oss")
SAMPLE_TEMPERATURE = 0.7
SAMPLE_SEED = 42                 # deterministic call: temperature 0 plus a fixed seed
NUM_CTX = 4096                   # fixed context window, so results do not depend on server defaults

# Prompt changes are allowed only in response to a development-set error and must cite the LI-RADS
# v2018 definition they implement (docs/error_analysis_dev_before.md lists the errors behind these).
_APHE = (
    # LI-RADS v2018 CT/MRI lexicon, nonrim APHE: "nonrim-like enhancement in arterial phase unequivocally
    # greater in whole or in part than liver"; rim APHE is an LR-M feature, not APHE. (dev error: PMC001)
    "- aphe = NONRIM arterial phase hyperenhancement. It includes \"hyperenhancement on late arterial phase images\" "
    "and \"hypervascular on the arterial phase\". Rim arterial phase hyperenhancement, rim enhancement or ring "
    "enhancement is NOT aphe: state absent.\n")
_WASHOUT = (
    # LI-RADS v2018 CT/MRI lexicon, nonperipheral washout: "visually assessed temporal reduction in enhancement
    # in whole or in part relative to composite liver tissue from earlier to later phase resulting in
    # hypoenhancement in the extracellular phase". Iso-enhancement is not washout. (dev error: RP001)
    "- washout = nonperipheral washout: a reduction in enhancement relative to the surrounding liver from an earlier "
    "to a later phase, so that the lesion becomes HYPOenhancing to liver. Fading to iso-enhancement (\"fades to "
    "background\", \"isointense to liver\", \"isoenhancing\") is NOT washout: state absent, unless hypoenhancement is "
    "described. Peripheral washout is NOT washout: state absent.\n")
_GROWTH = (
    # LI-RADS v2018 CT/MRI core, threshold growth: size increase of a mass >= 50 % in <= 6 months, assessed on
    # CT or MRI; ultrasound examinations are not used to assess growth. (dev error: PMC002)
    "- growth = threshold growth versus a prior CT or MRI. Growth seen only on ultrasound, or a size change without "
    "a prior CT or MRI comparison, is not_documented. \"No prior imaging\" means not_documented. \"Stable\" or "
    "\"unchanged\" means absent.\n")

SYSTEM = """You extract LI-RADS imaging features for ONE liver observation from a radiology report.
For each feature return a state and the exact supporting words.
- present: the report states the feature is there.
- absent: the report explicitly says it is not there (e.g. "no washout").
- uncertain: hedged language ("possible", "probable", "questionable", "subtle", "equivocal", "cannot be excluded").
- not_documented: the feature is not mentioned at all.
Definitions:
""" + _APHE + _WASHOUT + "- capsule = enhancing capsule.\n" + _GROWTH + """\
- af_malignant = ancillary features favouring malignancy (e.g. restricted diffusion, mild-moderate T2 hyperintensity, fat in mass).
- af_benign = ancillary features favouring benignity (e.g. size stability over 2 years, marked T2 hyperintensity).
- size_mm = largest diameter in millimetres (convert cm to mm). Use only a number written in the report.
  size_mm must be the exact number written, with its decimal point (e.g. "9.5 mm" -> 9.5, "2.5 cm" -> 25).
  If no numeric size is written (e.g. only "small"), size_mm must be null. Never estimate a size.
- size_evidence = the exact size words from the report (e.g. "18 mm"), or "" if none.
- evidence must be copied word for word from the report as one continuous piece of text.
- When a feature is not_documented, its evidence must be the empty string "".
Never assign a LI-RADS category."""


def prompt_hash(system: str | None = None, model: str | None = None) -> str:
    """sha256 of the system prompt and model name; stored with every result so a run can be
    tied to the exact extractor configuration that produced it."""
    return hashlib.sha256(f"{system if system is not None else SYSTEM}\n{model or MODEL}".encode("utf-8")).hexdigest()


def _error_text(e: Exception) -> str:
    msg = getattr(e, "error", None) or str(e) or type(e).__name__
    return f"{type(e).__name__}: {msg}"


def available(model: str = MODEL) -> tuple[bool, str]:
    try:
        import ollama
        listing = ollama.list()
        models = listing["models"] if "models" in listing else []
        names = [(m["model"] if "model" in m else m["name"]) for m in models]
        want = model if ":" in model else model + ":latest"
        if want not in names:
            return False, f"Model '{model}' is not installed. Run: ollama pull {model}"
        return True, model
    except Exception as e:
        return False, f"Ollama not reachable ({_error_text(e)})"


USAGE: list[dict] = []          # per-call token and timing counts reported by Ollama (cost accounting only)
_USAGE_KEYS = ("prompt_eval_count", "eval_count", "total_duration", "load_duration", "prompt_eval_duration",
               "eval_duration")


def record_usage(resp, kind: str) -> None:
    """Keep the usage counts Ollama returns with every response; never changes the answer."""
    get = (lambda k: resp.get(k)) if isinstance(resp, dict) else (lambda k: getattr(resp, k, None))
    USAGE.append({"kind": kind, **{k: get(k) for k in _USAGE_KEYS}})
    del USAGE[:-10000]


def _chat(text: str, temperature: float, seed: int | None, model: str) -> Extraction:
    import ollama
    options = {"temperature": temperature, "num_ctx": NUM_CTX,
               "seed": SAMPLE_SEED if seed is None else seed}
    kwargs = dict(model=model,
                  messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
                  format=Extraction.model_json_schema(), options=options, keep_alive=KEEP_ALIVE)
    if model.lower().startswith(THINKING_PREFIXES):
        kwargs["think"] = False
    try:
        resp = ollama.chat(**kwargs)
    except Exception as e:
        raise RuntimeError(_error_text(e)) from e
    record_usage(resp, "extraction")
    content = resp["message"]["content"] if isinstance(resp, dict) else resp.message.content
    return Extraction.model_validate_json(content)


def extract(text: str, model: str = MODEL) -> tuple[Extraction, float]:
    """One deterministic extraction (temperature 0)."""
    t = time.time()
    return _chat(text, 0.0, None, model), time.time() - t


def sample(text: str, k: int, model: str = MODEL) -> tuple[list[Extraction], float]:
    """The deterministic extraction plus k-1 stochastic ones with fixed seeds (reproducible)."""
    t = time.time()
    out = [_chat(text, 0.0, None, model)]
    out += [_chat(text, SAMPLE_TEMPERATURE, 1000 + i, model) for i in range(k - 1)]
    return out, time.time() - t
