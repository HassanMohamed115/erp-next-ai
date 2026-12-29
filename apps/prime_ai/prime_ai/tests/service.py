"""A local stand-in for an AI company's server, for tests that use the real LangChain packages."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import frappe

from prime_ai import api
from prime_ai.agent import loop, providers
from prime_ai.tests.test_loop import ChatTestCase


class ServiceTestCase(ChatTestCase):
	"""`replies` are answered in turn: an event stream, an HTTP status, or a status with its error."""

	model = None  # a name from model_config.py

	def setUp(self):
		super().setUp()
		test = self
		self.requests, self.replies = [], []

		class Handler(BaseHTTPRequestHandler):
			def do_POST(self):
				body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
				test.requests.append((self.path, body))
				reply = test.replies.pop(0)
				if isinstance(reply, int):
					reply = (reply, {"message": "x", "type": "x", "code": "x"})
				failed = isinstance(reply, tuple)
				self.send_response(reply[0] if failed else 200)
				self.send_header("Content-Type", "application/json" if failed else "text/event-stream")
				self.end_headers()
				if failed:
					self.wfile.write(json.dumps({"type": "error", "error": reply[1]}).encode())
					return
				for n, event in enumerate(reply):
					event = {**event, "sequence_number": n}
					self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

			def log_message(self, *args):
				pass

		server = HTTPServer(("127.0.0.1", 0), Handler)
		threading.Thread(target=server.serve_forever, daemon=True).start()
		self.addCleanup(server.server_close)
		self.addCleanup(server.shutdown)
		url = f"http://127.0.0.1:{server.server_port}"
		self.enterContext(patch.dict("os.environ", {"OPENAI_BASE_URL": f"{url}/v1", "ANTHROPIC_BASE_URL": url}))
		self.enterContext(patch.object(providers, "get_key", return_value="test-key"))
		self.use(self.model)

	def use(self, model):
		self.enterContext(patch.dict(frappe.local.conf, {"prime_ai_model": model}))

	def run_chat(self, text, *replies, conversation=None):
		self.replies[:] = replies
		name = api.send_message(text, conversation)["conversation"]
		loop.run(name, frappe.db.get_value("AI Conversation", name, "run_id"))
		return name
