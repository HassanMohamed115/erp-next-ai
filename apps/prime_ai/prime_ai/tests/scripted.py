"""A simulated AI. Replies come from a list, so tests are free, fast and repeatable."""

from langchain_core.messages import AIMessageChunk


def say(text, **kw):
	return {"text": text, **kw}


def call(name, args, id="call_1", text=""):
	return {"text": text, "calls": [(name, args, id)]}


class ScriptedModel:
	def __init__(self, *replies):
		self.replies = list(replies)
		self.seen = []  # what the model was sent, per request

	def stream(self, messages):
		import json

		self.seen.append(messages)
		reply = self.replies.pop(0)
		if isinstance(reply, Exception):
			raise reply
		if callable(reply):
			reply = reply(messages)
		words = reply["text"].split(" ") if reply["text"] else []
		for i, word in enumerate(words):
			yield AIMessageChunk((" " if i else "") + word)
		for i, (name, args, id) in enumerate(reply.get("calls", [])):
			args = args if isinstance(args, str) else json.dumps(args)
			yield AIMessageChunk(
				"", tool_call_chunks=[{"name": name, "args": args, "id": id, "index": i, "type": "tool_call_chunk"}]
			)
		yield AIMessageChunk(
			"",
			response_metadata=reply.get("meta", {}),
			additional_kwargs=reply.get("extra", {}),
			usage_metadata={"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100,
				"input_token_details": {"cache_read": 400}},
		)
