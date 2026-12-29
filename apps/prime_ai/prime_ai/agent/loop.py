"""Runs one request in a background job.

The next step is always worked out from the saved messages, and every step is committed. A job that is
retried or resumed after an approval therefore continues where it stopped and repeats nothing.
"""

import time

import frappe
from frappe import _
from frappe.utils import cint, now_datetime
from langchain_core.messages import message_chunk_to_message
from langsmith import tracing_context
from rq.timeouts import JobTimeoutException

from prime_ai import actions, policy
from prime_ai.agent import history, providers
from prime_ai.tools import registry

EVENT = "prime_ai"
MARGIN = 60  # seconds the job may outlive the request's own time limit


class Stopped(Exception):
	pass


def start(conversation: str):
	"""Queue a run. The caller has already locked and checked the conversation."""
	from frappe.utils.background_jobs import get_queues_timeout

	run_id = frappe.generate_hash(length=12)
	set_status(conversation, "Queued", run_id=run_id, error=None)
	frappe.enqueue(
		"prime_ai.agent.loop.run",
		queue="ai" if "ai" in get_queues_timeout() else "long",
		timeout=time_limit() + MARGIN,
		enqueue_after_commit=True,
		conversation=conversation,
		run_id=run_id,
	)


def run(conversation: str, run_id: str):
	chat = frappe.get_doc("AI Conversation", conversation)
	# Frappe drops the user when it retries a job after a deadlock and would continue as Administrator.
	frappe.set_user(chat.owner)
	frappe.flags.prime_ai_conversation = conversation
	frappe.local.lang = frappe.db.get_value("User", chat.owner, "language") or frappe.local.lang
	if chat.run_id != run_id or chat.status not in ("Queued", "Running"):
		return
	set_status(conversation, "Running")
	frappe.db.commit()
	try:
		# Tracing would send chat content to another company. Off here, whatever the environment says.
		with tracing_context(enabled=False):
			status = advance(chat)
		finish(chat, status)
	except Stopped:
		finish(chat, "Idle")
	except (providers.ModelError, frappe.PermissionError) as e:
		finish(chat, "Failed", registry.error_text(e))
	except JobTimeoutException:
		finish(chat, "Failed", _("This request took too long and was stopped."))
	except Exception as e:
		if frappe.db.is_deadlocked(e) or frappe.db.is_timedout(e):
			raise  # Frappe rolls back and retries
		message = providers.translate_error(e)
		frappe.db.rollback()
		registry.log_problem("AI request failed")
		finish(chat, "Failed", message or _("Something went wrong. The problem was logged for the administrator."))


def advance(chat) -> str:
	settings = policy.settings()
	model = None
	deadline = time.monotonic() + time_limit()

	for _step in range(cint(settings.max_steps) or 15):
		policy.check_access()
		if run_open_calls(chat):
			if wait_for_user(chat):
				return "Waiting for Approval"
			continue
		policy.check_budget(chat.owner)
		model = model or providers.get_model()
		message = ask(chat, model, deadline)
		log_usage(chat, providers.usage(message))  # refused replies cost money too
		frappe.db.commit()
		providers.check_complete(message)
		text = message.text
		calls = history.open_calls([message])
		display = {"steps": [label(c["name"]) for c in calls]} if calls else None
		name = history.add(chat.name, message, text, display)
		frappe.db.commit()
		publish(chat, "message", name=name)
		if not calls:
			return "Idle"

	raise providers.ModelError(_("This request needed too many steps. Please split it into smaller parts."))


def ask(chat, model, deadline):
	"""Stream one reply, passing the text on to the user as it arrives."""
	messages = history.load(chat.name, chat.instructions)
	full, shown, last_sent = None, 0, 0.0
	for chunk in model.stream(messages):
		full = chunk if full is None else full + chunk
		now = time.monotonic()
		if now - last_sent < 0.15:
			continue
		last_sent = now
		if stop_requested(chat) or now > deadline:
			# The service reports usage only at the end, so an interrupted reply is estimated.
			log_usage(chat, providers.estimate(messages, full))
			name = history.add_partial(chat.name, full.text) if full.text else None
			frappe.db.commit()
			if name:
				publish(chat, "message", name=name)
			if stop_requested(chat):
				raise Stopped
			raise providers.ModelError(_("This request took too long and was stopped."))
		if len(full.text) > shown:
			shown = len(full.text)
			publish(chat, "delta", text=full.text)
	if full is None:
		raise providers.ModelError(_("The AI service returned an empty answer. Please try again."))
	return message_chunk_to_message(full)


def run_open_calls(chat) -> bool:
	"""Answer the tool calls that are still open. True when at least one waits for the user."""
	waiting = False
	frappe.db.commit()  # see decisions made in other requests
	for call in history.open_calls(history.load(chat.name)):
		if stop_requested(chat):
			raise Stopped
		if action := actions.for_call(chat.name, call["id"]):
			if action.status == "Pending":
				waiting = True
			else:
				history.add_result(chat.name, call, registry.to_text(actions.result(action)))
				frappe.db.commit()
			continue
		publish(chat, "step", label=label(call["name"]))
		if call.get("invalid"):
			result = {"error": f"The arguments were not valid: {call['invalid']}. Try again."}
		else:
			result = registry.run(call["name"], call["args"] or {})
		if proposal := result.pop("_proposal", None):
			try:
				card = history.add_card(chat.name, actions.propose(chat.name, call, proposal))
			except registry.ToolError as e:
				result = {"error": str(e)}
			else:
				frappe.db.commit()
				publish(chat, "message", name=card)
				waiting = True
				continue
		display = result.pop("_display", None)  # for the user only
		name = history.add_result(chat.name, call, registry.to_text(result), display)
		frappe.db.commit()
		if display:
			publish(chat, "message", name=name)
	return waiting


def wait_for_user(chat) -> bool:
	"""Pause the chat, unless the user decided on every proposal while we were still working."""
	frappe.db.commit()
	frappe.db.get_value("AI Conversation", chat.name, "name", for_update=True)
	waiting = bool(actions.pending(chat.name))
	if waiting:
		set_status(chat.name, "Waiting for Approval")
	frappe.db.commit()
	return waiting


def label(tool: str) -> str:
	return _(registry.REGISTRY[tool].label) if tool in registry.REGISTRY else tool


def log_usage(chat, usage: dict):
	frappe.get_doc(
		{
			"doctype": "AI Usage Log",
			"user": chat.owner,
			"conversation": chat.name,
			**usage,
		}
	).insert(ignore_permissions=True)


def time_limit() -> int:
	return cint(policy.settings().max_runtime_seconds) or 240


def set_status(conversation: str, status: str, **values):
	frappe.db.set_value(
		"AI Conversation",
		conversation,
		{"status": status, "last_activity": now_datetime(), **values},
		update_modified=False,
	)


def finish(chat, status: str, error: str | None = None):
	set_status(chat.name, status, error=error)
	frappe.db.commit()
	publish(chat, "status", status=status, error=error)


def publish(chat, kind: str, **data):
	frappe.publish_realtime(EVENT, {"conversation": chat.name, "kind": kind, **data}, user=chat.owner)


def _stop_key(conversation, run_id):
	return f"prime_ai_stop:{conversation}:{run_id}"


def request_stop(conversation: str, run_id: str):
	frappe.cache.set_value(_stop_key(conversation, run_id), 1, expires_in_sec=3600)


def stop_requested(chat) -> bool:
	return bool(frappe.cache.get_value(_stop_key(chat.name, chat.run_id), expires=True))
