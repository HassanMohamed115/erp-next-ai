"""The real LangChain and OpenAI packages, talking to a local stand-in for OpenAI's server."""

import json
from unittest.mock import patch

import frappe

from prime_ai import api
from prime_ai.agent import loop, providers
from prime_ai.tests.service import ServiceTestCase

USAGE = {
	"input_tokens": 1200,
	"input_tokens_details": {"cached_tokens": 1000},
	"output_tokens": 50,
	"output_tokens_details": {"reasoning_tokens": 20},
	"total_tokens": 1250,
}


def events(*items, status="completed", **extra):
	"""A Responses API stream holding these output items."""
	base = {"id": "resp_1", "object": "response", "created_at": 1, "model": "gpt-6.2-sol", "output": [],
		"parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "status": "in_progress"}
	yield {"type": "response.created", "response": base}
	for i, item in enumerate(items):
		at = {"output_index": i, "item_id": item["id"]}
		empty = {**item, **({"content": []} if item["type"] == "message" else {}),
			**({"arguments": ""} if item["type"] == "function_call" else {})}
		yield {"type": "response.output_item.added", "output_index": i, "item": empty}
		if item["type"] == "message" and item["content"][0]["type"] == "refusal":
			part = item["content"][0]
			yield {"type": "response.content_part.added", **at, "content_index": 0, "part": {**part, "refusal": ""}}
			yield {"type": "response.refusal.delta", **at, "content_index": 0, "delta": part["refusal"]}
			yield {"type": "response.refusal.done", **at, "content_index": 0, "refusal": part["refusal"]}
			yield {"type": "response.content_part.done", **at, "content_index": 0, "part": part}
		elif item["type"] == "message":
			part = item["content"][0]
			yield {"type": "response.content_part.added", **at, "content_index": 0, "part": {**part, "text": ""}}
			for word in part["text"].split(" "):
				yield {"type": "response.output_text.delta", **at, "content_index": 0, "delta": word + " ", "logprobs": []}
			yield {"type": "response.output_text.done", **at, "content_index": 0, "text": part["text"], "logprobs": []}
			yield {"type": "response.content_part.done", **at, "content_index": 0, "part": part}
		if item["type"] == "function_call":
			yield {"type": "response.function_call_arguments.delta", **at, "delta": item["arguments"]}
			yield {"type": "response.function_call_arguments.done", **at, "arguments": item["arguments"], "name": item["name"]}
		yield {"type": "response.output_item.done", "output_index": i, "item": item}
	yield {"type": f"response.{status}", "response": {**base, "status": status, "output": list(items), "usage": USAGE, **extra}}


REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "ENCRYPTED"}


def message(text):
	return {"type": "message", "id": "msg_1", "role": "assistant", "status": "completed", "phase": "final_answer",
		"content": [{"type": "output_text", "text": text, "annotations": [], "logprobs": []}]}


def function_call(name, args, id="call_1"):
	return {"type": "function_call", "id": "fc_1", "call_id": id, "name": name, "arguments": json.dumps(args), "status": "completed"}


class TestOpenAI(ServiceTestCase):
	model = "openai"

	def test_full_conversation(self):
		name = self.run_chat("Which types?", events(REASONING, function_call("find_doctype", {})), events(message("You can use Lead")))
		self.assertEqual(self.status(name), ("Idle", None))
		path, first = self.requests[0]
		self.assertEqual(path, "/v1/responses")
		self.assertIs(first["store"], False)
		self.assertIs(first["stream"], True)
		self.assertEqual(first["model"], "gpt-6.2-sol")
		self.assertEqual(first["reasoning"]["effort"], "medium")
		self.assertTrue(first["tools"] and all(t["strict"] is True for t in first["tools"]))
		self.assertNotIn("previous_response_id", first)
		# the reasoning, the call and its result go back unchanged
		sent = self.requests[1][1]["input"]
		self.assertEqual([i.get("type") for i in sent[-3:]], ["reasoning", "function_call", "function_call_output"])
		self.assertEqual(sent[-3]["encrypted_content"], "ENCRYPTED")
		self.assertEqual(sent[-1]["call_id"], "call_1")
		self.assertIn("You can use Lead", api.get_conversation(name)["messages"][-1]["html"])
		usage = frappe.get_all("AI Usage Log", {"conversation": name}, ["input_tokens", "cached_tokens", "output_tokens"])
		self.assertEqual((usage[0].input_tokens, usage[0].cached_tokens, usage[0].output_tokens), (1200, 1000, 50))
		self.run_chat("Thanks", events(message("Welcome")), conversation=name)
		self.assertIn("ENCRYPTED", json.dumps(self.requests[2][1]["input"]))

	def test_every_tool_schema_is_strict(self):
		def walk(schema, path):
			if "object" in (schema.get("type") if isinstance(schema.get("type"), list) else [schema.get("type")]):
				self.assertIs(schema.get("additionalProperties"), False, path)
				self.assertEqual(set(schema["required"]), set(schema["properties"]), path)
				for key, sub in schema["properties"].items():
					walk(sub, f"{path}.{key}")
			if "items" in schema:
				walk(schema["items"], f"{path}[]")

		for definition in providers.tool_definitions():
			walk(definition["function"]["parameters"], definition["function"]["name"])

	def test_cut_off(self):
		reply = events(message("Half an"), status="incomplete", incomplete_details={"reason": "max_output_tokens"})
		self.assertIn("cut off", self.status(self.run_chat("Go", reply))[1])

	def test_refusal(self):
		item = {**message(""), "content": [{"type": "refusal", "refusal": "I can't help"}]}

		self.assertIn("declined", self.status(self.run_chat("Go", events(item)))[1])

	def test_errors(self):
		for codes, expected in (((401,), "not set up"), ((429,) * 3, "busy"), ((500,) * 3, "problem"), ((404,), "not set up"), ((400,), "refused")):
			with self.subTest(codes[0]):
				self.assertIn(expected, self.status(self.run_chat("Go", *codes))[1])

	def test_out_of_credit(self):
		error = {"type": "error", "error": {"type": "x", "code": "credit_balance_exhausted", "message": "x"}}
		self.assertIn("run out of credit", self.status(self.run_chat("Go", [error]))[1])
		quota = type("RateLimitError", (Exception,), {"code": "insufficient_quota"})()
		self.assertIn("run out of credit", providers.translate_error(quota))

	def test_logs_hold_no_key_and_no_chat_text(self):
		self.run_chat("Very private question", 400)
		log = frappe.get_last_doc("Error Log")
		self.assertEqual(log.method, "AI request failed")
		for secret in ("test-key", "Very private question", "You are the assistant"):
			self.assertNotIn(secret, log.error)

	def test_missing_key(self):
		with patch.object(providers, "get_key", side_effect=providers.ModelError("The AI key is not set up")):
			self.assertIn("not set up", self.status(self.run_chat("Go"))[1])

	def test_tracing_stays_off(self):
		from langsmith.utils import tracing_is_enabled

		seen = []
		real = loop.ask
		with patch.dict("os.environ", {"LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true"}), patch.object(
			loop, "ask", side_effect=lambda *a: seen.append(tracing_is_enabled()) or real(*a)
		):
			self.run_chat("Go", events(message("Hi")))
		self.assertEqual(seen, [False])
