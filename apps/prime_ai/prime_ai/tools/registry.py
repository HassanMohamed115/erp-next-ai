"""Tool definitions. Provider-neutral: plain JSON schema and Python functions."""

from collections.abc import Callable
from dataclasses import dataclass

import frappe
from frappe import _
from rq.timeouts import JobTimeoutException

TYPES = {
	"string": str,
	"boolean": bool,
	"integer": int,
	"number": (int, float),
	"array": list,
	"object": dict,
	"null": type(None),
}
MAX_RESULT_CHARS = 24_000


@dataclass
class Tool:
	name: str
	description: str
	schema: dict
	function: Callable
	label: str  # shown to the user while the tool runs
	needs_approval: bool = False


class ToolError(frappe.ValidationError):
	"""An error the AI can read and correct."""


REGISTRY: dict[str, Tool] = {}


def tool(description: str, label: str, needs_approval: bool = False, **properties):
	"""Register a function. Every property is required, as OpenAI's strict mode demands: optional ones accept null."""

	def register(function):
		REGISTRY[function.__name__] = Tool(
			name=function.__name__,
			description=description,
			schema=obj(**properties),
			function=function,
			label=label,
			needs_approval=needs_approval,
		)
		return function

	return register


def obj(**properties) -> dict:
	return {
		"type": "object",
		"properties": properties,
		"required": list(properties),
		"additionalProperties": False,
	}


def text(description: str, optional: bool = False, enum: list | None = None) -> dict:
	schema = {"type": ["string", "null"] if optional else "string", "description": description}
	if enum:
		schema["enum"] = [*enum, None] if optional else enum
	return schema


def integer(description: str) -> dict:
	return {"type": ["integer", "null"], "description": description}


def array(items: dict, description: str) -> dict:
	return {"type": "array", "items": items, "description": description}


def check(value, schema: dict, path: str = "arguments"):
	"""Validate arguments ourselves too: not every provider or model enforces the schema."""
	types = schema.get("type")
	types = types if isinstance(types, list) else [types]
	is_bool = isinstance(value, bool)
	if not any(
		isinstance(value, TYPES[t]) and not (is_bool and t in ("integer", "number")) for t in types
	):
		raise ToolError(f"{path} must be {' or '.join(types)}")
	if "enum" in schema and value not in schema["enum"]:
		raise ToolError(f"{path} must be one of {schema['enum']}")
	if isinstance(value, dict):
		properties = schema["properties"]
		if unknown := set(value) - set(properties):
			raise ToolError(f"{path} has unknown keys: {', '.join(sorted(unknown))}")
		for key, sub in properties.items():
			if key not in value:
				raise ToolError(f"{path}.{key} is required")
			check(value[key], sub, f"{path}.{key}")
	elif isinstance(value, list):
		for i, item in enumerate(value):
			check(item, schema["items"], f"{path}[{i}]")


def run(name: str, arguments: dict) -> dict:
	"""Run a tool as the current user. Never raises for errors the AI should see."""
	frappe.clear_messages()
	try:
		if name not in REGISTRY:
			raise ToolError(f"Unknown tool: {name}")
		check(arguments, REGISTRY[name].schema)
		return REGISTRY[name].function(**arguments)
	except (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError) as e:
		return {"error": error_text(e)}
	except JobTimeoutException:
		raise
	except Exception:
		if frappe.db and frappe.db.is_deadlocked(_current_exception()):
			raise
		log_problem(f"AI tool failed: {name}")
		return {"error": _("This tool failed unexpectedly. The problem was logged for the administrator.")}
	finally:
		frappe.clear_messages()


def log_problem(title: str):
	"""Frappe's own logging saves every local variable: chat text, and possibly the API key. Save only the trace."""
	import traceback

	frappe.log_error(title=title, message=traceback.format_exc())


def _current_exception():
	import sys

	return sys.exc_info()[1]


def error_text(e: Exception) -> str:
	"""Frappe often puts the readable text in the message log, not in the exception."""
	if isinstance(e, ToolError):
		return str(e)
	messages = [m.get("message") for m in frappe.get_message_log() if m.get("message")]
	return frappe.utils.strip_html(" ".join(messages) or str(e) or type(e).__name__)[:1500]


def to_text(result: dict) -> str:
	"""What the AI reads, bounded in size."""
	content = frappe.as_json(result, indent=None, separators=(",", ":"))
	if len(content) > MAX_RESULT_CHARS:
		content = content[:MAX_RESULT_CHARS] + '..."} [Cut: too long. Ask for fewer fields or rows.]'
	return content
