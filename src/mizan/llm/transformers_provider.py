"""In-process Hugging Face transformers provider, used on ZeroGPU Spaces.

When `xgrammar` is installed (it is in the `ml` extra), JSON replies are constrained to the
requested schema token by token, like Ollama's `format`. Small models then cannot return
the wrong shape; without it the schema is only described in the prompt.
"""

from __future__ import annotations

import json
from typing import Any

from mizan.llm.base import ChatMessage, LLMError, LLMProvider


class TransformersProvider(LLMProvider):
    """Runs a chat model with `transformers`. Requires the `ml` extra."""

    name = "transformers"

    def __init__(
        self, model: str, device: str | None = None, think: bool = False, **kwargs: Any
    ) -> None:
        super().__init__(model, **kwargs)
        try:
            import torch  # noqa: PLC0415
            from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: PLC0415
        except ImportError as exc:
            raise LLMError("Install the transformers extra: uv sync --extra ml") from exc
        self._torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.think = think
        self._tokenizer = AutoTokenizer.from_pretrained(model)
        self._model = AutoModelForCausalLM.from_pretrained(model, torch_dtype="auto").to(
            self.device
        )
        self._compiler = _grammar_compiler(self._tokenizer, self._model.config.vocab_size)
        self._grammars: dict[str, Any] = {}

    def _constraint(self, json_schema: dict[str, Any] | None) -> list[Any]:
        """A fresh logits processor that only allows JSON valid for the schema."""
        if json_schema is None or self._compiler is None:
            return []
        import xgrammar as xgr  # noqa: PLC0415

        key = json.dumps(json_schema)  # keep property order: the model writes fields in order
        if key not in self._grammars:
            self._grammars[key] = self._compiler.compile_json_schema(
                key, any_whitespace=False, strict_mode=True
            )
        return [xgr.contrib.hf.LogitsProcessor(self._grammars[key])]

    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        chat = [m.model_dump() for m in messages]
        if json_schema is not None:
            instruction = (
                "Reply with only a JSON object that validates against this JSON schema:\n"
                + json.dumps(json_schema)
            )
            chat = [
                *chat[:-1],
                {"role": "user", "content": f"{chat[-1]['content']}\n\n{instruction}"},
            ]
        prompt = self._tokenizer.apply_chat_template(
            chat, tokenize=False, add_generation_prompt=True, enable_thinking=self.think
        )
        inputs = self._tokenizer([prompt], return_tensors="pt").to(self.device)
        with self._torch.no_grad():
            output = self._model.generate(
                **inputs,
                max_new_tokens=self.max_tokens,
                do_sample=self.temperature > 0,
                temperature=max(self.temperature, 1e-5),
                logits_processor=self._constraint(json_schema) or None,
            )
        new_tokens = output[0][inputs["input_ids"].shape[1] :]
        return str(self._tokenizer.decode(new_tokens, skip_special_tokens=True))


def _grammar_compiler(tokenizer: Any, vocab_size: int) -> Any:
    try:
        import xgrammar as xgr  # noqa: PLC0415
    except ImportError:
        return None
    info = xgr.TokenizerInfo.from_huggingface(tokenizer, vocab_size=vocab_size)
    return xgr.GrammarCompiler(info)
