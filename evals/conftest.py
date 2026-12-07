"""Setup for the golden-dataset evals.

Two modes:
  * offline (default, used in CI): Gemini is replaced by a stub that always
    fails, so every agent takes its deterministic path. This checks the
    graph wiring and business rules on every push.
  * live (EVAL_LIVE=1 and GEMINI_API_KEY set): real Gemini calls. Run this
    before switching models, e.g.
        EVAL_LIVE=1 GEMINI_MODEL=gemini-2.5-flash pytest evals -v
    to catch regressions from an LLM model version update.
"""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

LIVE = os.getenv("EVAL_LIVE") == "1" and bool(os.getenv("GEMINI_API_KEY"))


def _install_offline_gemini_stub() -> None:
    google = types.ModuleType("google")
    genai = types.ModuleType("google.generativeai")
    models = types.ModuleType("google.generativeai.generative_models")

    def configure(**_: object) -> None:
        return None

    class GenerativeModel:
        def __init__(self, *_: object, **__: object) -> None:
            pass

        def generate_content(self, prompt: str):
            raise RuntimeError("offline eval mode: no LLM calls")

    genai.configure = configure
    models.GenerativeModel = GenerativeModel
    genai.generative_models = models
    google.generativeai = genai
    sys.modules.update(
        {
            "google": google,
            "google.generativeai": genai,
            "google.generativeai.generative_models": models,
        }
    )


if not LIVE:
    _install_offline_gemini_stub()
