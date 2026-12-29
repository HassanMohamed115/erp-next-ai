import re

import bleach
import frappe
from frappe.utils import md_to_html

TAGS = {
	"a", "b", "blockquote", "br", "code", "em", "h1", "h2", "h3", "h4", "hr", "i", "li", "ol", "p", "pre",
	"strong", "table", "tbody", "td", "th", "thead", "tr", "ul",
}  # fmt: skip


def _attribute(tag, name, value):
	"""Links may only open this system. An outside link or image could carry data out."""
	return tag == "a" and name == "href" and bool(re.match(r"^/app/[^/\\]", value))


def to_html(markdown: str | None) -> str:
	if not markdown:
		return ""
	return bleach.clean(str(md_to_html(markdown) or ""), tags=TAGS, attributes=_attribute, strip=True)
