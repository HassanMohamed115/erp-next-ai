"""The models the assistant can run on. Change them here: they are deliberately not a setting on any screen."""

from types import SimpleNamespace

# Used unless `prime_ai_model` in site_config.json (or PRIME_AI_MODEL) names another one from the list.
DEFAULT = "claude-sonnet"

# Prices are USD per million tokens, from the providers' pricing pages (December 2026):
# https://platform.claude.com/docs/en/about-claude/pricing and https://developers.openai.com/api/docs/pricing
# The monthly limit per user is counted with these, so change them together with model_id.
MODELS = {
	"claude-sonnet": SimpleNamespace(
		provider="anthropic",
		model_id="claude-sonnet-5-6",
		effort="medium",
		max_output_tokens=16000,
		input_price=2,
		cached_input_price=0.1,
		cache_write_price=2.5,
		output_price=10,
	),
	# Stronger and twice the price. Anthropic requires 30-day data retention for this model.
	"claude-opus": SimpleNamespace(
		provider="anthropic",
		model_id="claude-opus-5-6",
		effort="medium",
		max_output_tokens=16000,
		input_price=4,
		cached_input_price=0.2,
		cache_write_price=5,
		output_price=20,
	),
	"openai": SimpleNamespace(
		provider="openai",
		model_id="gpt-6.2-sol",
		effort="medium",
		max_output_tokens=16000,
		input_price=2,
		cached_input_price=0.1,
		cache_write_price=2.5,
		output_price=10,
	),
}
