"""The only file that knows which AI company is in use. LangChain gives every model the same interface."""

import os

import frappe
from frappe import _

from prime_ai.model_config import DEFAULT, MODELS
from prime_ai.tools import registry


class ModelError(Exception):
	"""A problem with the AI service, worded for the user."""


def setting(name: str) -> str | None:
	return frappe.conf.get(name) or os.environ.get(name.upper())


def not_set_up(reason: str) -> ModelError:
	"""The user cannot fix this, so the reason goes to the administrator's log."""
	frappe.log_error(title="AI assistant is not set up", message=reason)
	return ModelError(_("The assistant is not set up correctly. Please contact support."))


def get_key(name: str) -> str:
	if key := setting(name):
		return key
	raise not_set_up(f"{name} is missing from site_config.json, and {name.upper()} from the environment.")


def active():
	"""The model in use. Read on every request, so a change needs no restart and applies to existing chats too."""
	name = setting("prime_ai_model") or DEFAULT
	if name not in MODELS:
		raise not_set_up(f"prime_ai_model is {name!r}. It must be one of: {', '.join(MODELS)}.")
	return MODELS[name]


def get_model():
	"""A streaming chat model with our tools attached.

	Saved chats work with either provider: LangChain passes on the text, the tool calls and their results, and
	leaves out the other provider's private reasoning.
	"""
	model = active()
	return {"anthropic": claude, "openai": openai}[model.provider](model)


def claude(model):
	from langchain_anthropic import ChatAnthropic

	return ChatAnthropic(
		model=model.model_id,
		api_key=get_key("anthropic_api_key"),
		effort=model.effort,
		thinking={
			"type": "adaptive",
			"display": "omitted",  # never shown, so do not ask for a summary of it
			# Claude refuses its earlier thinking once the tools have changed, as an update of this app can do.
			# Drop that thinking then, instead of failing every older chat.
			"block_binding": {"prefix_mismatch_behavior": "drop_block"},
		},
		betas=["thinking-binding-controls-2026-08-01"],
		max_tokens=model.max_output_tokens,
		timeout=120,
		max_retries=2,
	).bind_tools(
		tool_definitions(),
		strict=True,  # LangChain drops the flag inside the definitions for this provider
		cache_control={"type": "ephemeral"},
	)


def openai(model):
	from langchain_openai import ChatOpenAI

	return ChatOpenAI(
		model=model.model_id,
		api_key=get_key("openai_api_key"),
		use_responses_api=True,
		output_version="responses/v1",
		store=False,  # OpenAI must not keep the conversation for later retrieval
		reasoning={"effort": model.effort},
		max_tokens=model.max_output_tokens,
		timeout=120,
		max_retries=2,
	).bind_tools(tool_definitions())


def tool_definitions() -> list[dict]:
	return [
		{
			"type": "function",
			"function": {
				"name": t.name,
				"description": t.description,
				"parameters": t.schema,
				"strict": True,  # LangChain ignores bind_tools(strict=True) for ready-made definitions
			},
		}
		for t in registry.REGISTRY.values()
	]


# Both the OpenAI and Anthropic packages use these class names.
MESSAGES = {
	"AuthenticationError": "The assistant is not set up correctly. Please contact support.",
	"PermissionDeniedError": "The assistant is not set up correctly. Please contact support.",
	"NotFoundError": "The assistant is not set up correctly. Please contact support.",
	"RateLimitError": "The AI service is busy. Please try again in a minute.",
	"APITimeoutError": "The AI service took too long to answer. Please try again.",
	"APIConnectionError": "The AI service cannot be reached right now. Please try again later.",
	"InternalServerError": "The AI service has a problem right now. Please try again later.",
	"BadRequestError": "The AI service refused this request. Try starting a new chat.",
}


def out_of_credit(e: Exception) -> bool:
	"""OpenAI sends a code, under several class names. Claude sends a billing error, or an ordinary bad request."""
	return (
		getattr(e, "code", None) in ("credit_balance_exhausted", "insufficient_quota")
		or getattr(e, "type", None) == "billing_error"
		or "credit balance is too low" in str(e).lower()
	)


def translate_error(e: Exception) -> str | None:
	if out_of_credit(e):
		return _("The AI service account has run out of credit. Please contact your administrator.")
	for cls in type(e).__mro__:
		if cls.__name__ in MESSAGES:
			return _(MESSAGES[cls.__name__])
	return None


def check_complete(message):
	"""A refused or cut-off reply may hold half a tool call, so it must never be used."""
	meta = message.response_metadata or {}
	reason = str((meta.get("incomplete_details") or {}).get("reason") or meta.get("stop_reason") or "")
	blocks = message.content if isinstance(message.content, list) else []
	refused = message.additional_kwargs.get("refusal") or any(
		isinstance(b, dict) and b.get("type") == "refusal" for b in blocks
	)
	if refused or reason in ("content_filter", "refusal"):
		raise ModelError(_("The AI declined this request. Please rephrase it."))
	if meta.get("status") in ("incomplete", "failed") or reason in ("max_output_tokens", "max_tokens"):
		raise ModelError(_("The answer was cut off. Please ask for something smaller."))
	if reason == "model_context_window_exceeded":
		raise ModelError(_("This chat has become too long. Please start a new chat."))
	# Claude names why it stopped. Any other reason, known or new, means the reply is not usable.
	if reason and reason not in ("end_turn", "tool_use", "stop_sequence"):
		raise ModelError(_("The AI service returned an unusable answer. Please try again."))


def usage(message) -> dict:
	"""Input tokens include cached ones, for every LangChain provider."""
	data = message.usage_metadata or {}
	details = data.get("input_token_details") or {}
	total, output = data.get("input_tokens") or 0, data.get("output_tokens") or 0
	cached, written = details.get("cache_read") or 0, details.get("cache_creation") or 0
	return priced(total, cached, written, output)


def estimate(messages, reply) -> dict:
	"""Roughly four characters per token."""
	size = sum(len(str(m.content)) for m in messages)
	return priced(size // 4, 0, 0, len(str(reply.content)) // 4 + 1)


def priced(total: int, cached: int, written: int, output: int) -> dict:
	model = active()
	cost = (
		max(total - cached - written, 0) * model.input_price
		+ cached * model.cached_input_price
		+ written * model.cache_write_price
		+ output * model.output_price
	) / 1_000_000
	return {
		"model": model.model_id,
		"input_tokens": total,
		"cached_tokens": cached,
		"cache_write_tokens": written,
		"output_tokens": output,
		"cost": cost,
	}
