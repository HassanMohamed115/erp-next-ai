"""Saved messages. The payload keeps the provider's original data, which it needs back unchanged."""

import json

import frappe
from langchain_core.messages import (
	AIMessage,
	BaseMessage,
	HumanMessage,
	SystemMessage,
	ToolMessage,
	message_to_dict,
	messages_from_dict,
)


def add_card(conversation: str, action: str) -> str:
	"""An approval card. Shown to the user, never sent to the AI."""
	return insert(conversation, "card", display={"action": action})


def add(conversation: str, message: BaseMessage, text: str = "", display: dict | None = None) -> str:
	role = {"human": "user", "ai": "assistant", "tool": "tool"}[message.type]
	payload = json.dumps(message_to_dict(message), ensure_ascii=False, default=str)
	return insert(conversation, role, text, payload, display, getattr(message, "tool_call_id", None))


def insert(conversation, role, text="", payload=None, display=None, tool_call_id=None) -> str:
	last = frappe.db.get_value("AI Message", {"conversation": conversation}, "max(seq) as seq") or 0
	doc = frappe.get_doc(
		{
			"doctype": "AI Message",
			"conversation": conversation,
			"seq": last + 1,
			"role": role,
			"text": text,
			"payload": payload,
			"display": frappe.as_json(display, indent=None) if display else None,
			"tool_call_id": tool_call_id,
		}
	).insert(ignore_permissions=True)
	return doc.name


def add_user(conversation: str, full_text: str, shown_text: str):
	return add(conversation, HumanMessage(full_text), shown_text)


def add_result(conversation: str, call: dict, content: str, display: dict | None = None):
	return add(
		conversation, ToolMessage(content, tool_call_id=call["id"], name=call["name"]), display=display
	)


def add_partial(conversation: str, text: str):
	"""An interrupted reply: only its text is kept, never its unfinished tool calls."""
	return add(conversation, AIMessage(text), text)


def load(conversation: str, instructions: str = "") -> list[BaseMessage]:
	rows = frappe.get_all(
		"AI Message", filters={"conversation": conversation, "role": ("!=", "card")}, pluck="payload", order_by="seq asc"
	)
	return [SystemMessage(instructions), *messages_from_dict([json.loads(r) for r in rows])]


def open_calls(messages: list[BaseMessage]) -> list[dict]:
	"""Tool calls that have no result yet. Malformed ones are included, marked with their error."""
	answered = set()
	for message in reversed(messages):
		if isinstance(message, ToolMessage):
			answered.add(message.tool_call_id)
		elif isinstance(message, AIMessage):
			calls = [*message.tool_calls]
			calls += [{**c, "invalid": c.get("error") or "invalid JSON"} for c in message.invalid_tool_calls]
			return [c for c in calls if c["id"] not in answered]
		else:
			break
	return []
