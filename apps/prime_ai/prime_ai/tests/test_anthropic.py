"""The real LangChain and Anthropic packages, talking to a local stand-in for Anthropic's server."""

import json
from unittest.mock import patch

import frappe

from prime_ai import api
from prime_ai.agent import providers
from prime_ai.model_config import DEFAULT, MODELS
from prime_ai.tests import test_openai
from prime_ai.tests.service import ServiceTestCase
from prime_ai.tests.test_loop import ChatTestCase

THINKING = {"type": "thinking", "thinking": "", "signature": "SIGNED"}


def text(value):
	return {"type": "text", "text": value}


def tool_use(name, args, id="toolu_1"):
	return {"type": "tool_use", "id": id, "name": name, "input": args}


def events(*blocks, stop=None):
	"""A Messages API stream holding these content blocks."""
	stop = stop or ("tool_use" if blocks[-1]["type"] == "tool_use" else "end_turn")
	usage = {"input_tokens": 200, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 300}
	message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-6", "content": [],
		"stop_reason": None, "stop_sequence": None, "usage": {**usage, "output_tokens": 1}}
	yield {"type": "message_start", "message": message}
	for i, block in enumerate(blocks):
		if block["type"] == "thinking":
			empty = {**block, "signature": ""}
			deltas = [{"type": "thinking_delta", "thinking": ""}, {"type": "signature_delta", "signature": block["signature"]}]
		elif block["type"] == "text":
			empty = {**block, "text": ""}
			deltas = [{"type": "text_delta", "text": word + " "} for word in block["text"].split(" ")]
		else:
			empty, args = {**block, "input": {}}, json.dumps(block["input"])
			deltas = [{"type": "input_json_delta", "partial_json": part} for part in (args[:5], args[5:])]
		yield {"type": "content_block_start", "index": i, "content_block": empty}
		for delta in deltas:
			yield {"type": "content_block_delta", "index": i, "delta": delta}
		yield {"type": "content_block_stop", "index": i}
	yield {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {**usage, "output_tokens": 50}}
	yield {"type": "message_stop"}


class TestAnthropic(ServiceTestCase):
	model = "claude-sonnet"

	def test_full_conversation(self):
		name = self.run_chat(
			"Which types?", events(THINKING, text("Looking"), tool_use("find_doctype", {})), events(THINKING, text("You can use Lead"))
		)
		self.assertEqual(self.status(name), ("Idle", None))
		path, first = self.requests[0]
		self.assertEqual(path.split("?")[0], "/v1/messages")
		self.assertIs(first["stream"], True)
		self.assertEqual(first["model"], "claude-sonnet-5-6")
		self.assertEqual(first["max_tokens"], 16000)
		self.assertEqual(first["output_config"], {"effort": "medium"})
		self.assertEqual(first["thinking"]["type"], "adaptive")
		self.assertEqual(first["thinking"]["block_binding"], {"prefix_mismatch_behavior": "drop_block"})
		self.assertEqual(first["cache_control"], {"type": "ephemeral"})
		self.assertTrue(first["tools"] and all(t["strict"] is True for t in first["tools"]))
		for removed in ("temperature", "top_p", "top_k", "tool_choice"):
			self.assertNotIn(removed, first)
		# the thinking, the call and its result go back unchanged
		reply, result = self.requests[1][1]["messages"][-2:]
		self.assertEqual([b["type"] for b in reply["content"]], ["thinking", "text", "tool_use"])
		self.assertEqual(reply["content"][0], THINKING)
		self.assertEqual(reply["content"][2]["input"], {})
		self.assertEqual(result["content"][0]["tool_use_id"], "toolu_1")
		self.assertIn("You can use Lead", api.get_conversation(name)["messages"][-1]["html"])

		self.run_chat("Thanks", events(THINKING, text("Welcome")), conversation=name)
		# Claude checks that a chat only ever grows. Dropping its thinking is for updates of this app, not a habit.
		for (_, before), (_, after) in zip(self.requests, self.requests[1:], strict=False):
			self.assertEqual(after["messages"][: len(before["messages"])], before["messages"])
			self.assertEqual((after["system"], after["tools"]), (before["system"], before["tools"]))

	def test_cost(self):
		name = self.run_chat("Go", events(text("Hi")))
		row = frappe.get_last_doc("AI Usage Log", {"conversation": name})
		self.assertEqual(row.model, "claude-sonnet-5-6")
		self.assertEqual((row.input_tokens, row.cached_tokens, row.cache_write_tokens, row.output_tokens), (1500, 1000, 300, 50))
		self.assertAlmostEqual(row.cost, (200 * 2 + 1000 * 0.1 + 300 * 2.5 + 50 * 10) / 1e6)
		self.use("claude-opus")
		name = self.run_chat("Go", events(text("Hi")))
		row = frappe.get_last_doc("AI Usage Log", {"conversation": name})
		self.assertEqual((row.model, self.requests[-1][1]["model"]), ("claude-opus-5-6", "claude-opus-5-6"))
		self.assertAlmostEqual(row.cost, (200 * 4 + 1000 * 0.2 + 300 * 5 + 50 * 20) / 1e6)

	def test_unusable_replies(self):
		for stop, expected in (
			("max_tokens", "cut off"),
			("refusal", "declined"),
			("model_context_window_exceeded", "too long"),
			("schema_enforcement_failed", "unusable"),
			("pause_turn", "unusable"),
		):
			with self.subTest(stop):
				name = self.run_chat("Go", events(text("Hm"), tool_use("find_doctype", {}), stop=stop))
				self.assertIn(expected, self.status(name)[1])
				self.assertEqual(frappe.db.count("AI Message", {"conversation": name}), 1)  # the call never ran
				self.assertEqual(frappe.db.count("AI Usage Log", {"conversation": name}), 1)

	def test_errors(self):
		credit = {"type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API."}
		for replies, expected in (
			((401,), "not set up"),
			((404,), "not set up"),
			((400,), "refused"),
			((429,) * 3, "busy"),
			((500,) * 3, "problem"),
			((529,) * 3, "problem"),
			(((400, credit),), "run out of credit"),
			(((402, {"type": "billing_error", "message": "x"}),), "run out of credit"),
		):
			with self.subTest(replies[0]):
				self.assertIn(expected, self.status(self.run_chat("Go", *replies))[1])

	def test_logs_hold_no_key_and_no_chat_text(self):
		self.run_chat("Very private question", 400)
		log = frappe.get_last_doc("Error Log")
		self.assertEqual(log.method, "AI request failed")
		for secret in ("test-key", "Very private question", "You are the assistant"):
			self.assertNotIn(secret, log.error)


class TestSwitching(ServiceTestCase):
	model = "openai"

	def test_a_chat_continues_on_the_other_provider(self):
		name = self.run_chat(
			"Which types?",
			test_openai.events(test_openai.REASONING, test_openai.function_call("find_doctype", {})),
			test_openai.events(test_openai.message("From OpenAI")),
		)
		self.use("claude-sonnet")
		self.run_chat("And now?", events(THINKING, tool_use("find_doctype", {})), events(THINKING, text("From Claude")), conversation=name)
		self.assertEqual(self.status(name), ("Idle", None))
		path, body = self.requests[2]
		self.assertEqual(path.split("?")[0], "/v1/messages")
		sent = json.dumps(body["messages"])
		for kept in ("Which types?", "From OpenAI", "And now?", '"tool_use_id": "call_1"'):
			self.assertIn(kept, sent)
		self.assertNotIn("ENCRYPTED", sent)

		self.use("openai")
		self.run_chat("And again?", test_openai.events(test_openai.message("Back")), conversation=name)
		self.assertEqual(self.status(name), ("Idle", None))
		path, body = self.requests[-1]
		self.assertEqual(path, "/v1/responses")
		sent = json.dumps(body["input"])
		for kept in ("Which types?", "From OpenAI", "From Claude", "ENCRYPTED", '"call_id": "toolu_1"'):
			self.assertIn(kept, sent)
		self.assertNotIn("SIGNED", sent)
		used = frappe.get_all("AI Usage Log", {"conversation": name}, pluck="model")
		self.assertEqual(sorted(used), ["claude-sonnet-5-6"] * 2 + ["gpt-6.2-sol"] * 3)

	def test_choosing_the_model(self):
		self.assertEqual(MODELS[DEFAULT].model_id, "claude-sonnet-5-6")
		with patch.dict("os.environ", {"PRIME_AI_MODEL": "openai"}):
			self.use("claude-opus")
			self.assertEqual(providers.active(), MODELS["claude-opus"])  # the site's own setting wins
			self.use(None)
			self.assertEqual(providers.active(), MODELS["openai"])
		with patch.dict("os.environ", {"PRIME_AI_MODEL": ""}):  # what Docker passes when it is not set
			self.assertEqual(providers.active(), MODELS[DEFAULT])

	def test_a_wrong_name_is_explained_to_the_administrator_only(self):
		self.use("gpt-9")
		self.assertIn("not set up", self.status(self.run_chat("Go"))[1])
		log = frappe.get_last_doc("Error Log")
		self.assertIn("gpt-9", log.error)
		self.assertIn("claude-sonnet", log.error)


class TestKeys(ChatTestCase):
	def test_only_the_key_in_use_is_needed(self):
		keys = {"claude-sonnet": "anthropic_api_key", "openai": "openai_api_key"}
		self.enterContext(patch.dict("os.environ", {key.upper(): "" for key in keys.values()}))
		for model, needed in keys.items():
			others = {key: "test-key" for key in keys.values() if key != needed}
			with self.subTest(model):
				with patch.dict(frappe.local.conf, {"prime_ai_model": model, needed: "test-key", **dict.fromkeys(others)}):
					self.assertTrue(providers.get_model())
				with patch.dict(frappe.local.conf, {"prime_ai_model": model, needed: None, **others}):
					self.assertRaisesRegex(providers.ModelError, "not set up", providers.get_model)
				self.assertIn(needed, frappe.get_last_doc("Error Log").error)
