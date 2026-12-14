"""Safe rendering helpers for tenant and system email templates.

Template variables are restricted to the template's declared allowlist.
Inserted values are HTML-escaped, and template markup is passed through a
small allowlist sanitizer before it is returned for sending or preview.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any, Mapping
from urllib.parse import urlsplit


_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z][a-zA-Z0-9_]*)\s*\}\}")

_ALLOWED_TAGS = {
    "a", "b", "blockquote", "br", "caption", "code", "div", "em",
    "h1", "h2", "h3", "h4", "hr", "i", "li", "ol", "p", "pre",
    "span", "strong", "table", "tbody", "td", "th", "thead", "tr",
    "u", "ul",
}
_VOID_TAGS = {"br", "hr"}
_ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
_ALLOWED_URL_SCHEMES = {"http", "https", "mailto", "tel"}


class EmailTemplateRenderError(ValueError):
    """Raised when a template contains invalid or undeclared variables."""


def _declared_variables(template: Any) -> set[str]:
    raw = getattr(template, "available_variables", None) or []
    if not isinstance(raw, (list, tuple, set)):
        raise EmailTemplateRenderError("Template variable configuration is invalid.")

    declared: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        name = item.strip()
        if re.fullmatch(r"[a-z][a-z0-9_]*", name):
            declared.add(name)
    return declared


def _normalize_variables(values: Mapping[str, Any] | None) -> dict[str, str]:
    if values is None:
        return {}
    if not isinstance(values, Mapping):
        raise EmailTemplateRenderError("Template values must be an object.")

    normalized: dict[str, str] = {}
    for key, value in values.items():
        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", key):
            raise EmailTemplateRenderError("A template variable name is invalid.")
        if value is None:
            normalized[key] = ""
        elif isinstance(value, (str, int, float, bool)):
            normalized[key] = str(value)
        else:
            # Avoid surprising serialization of arbitrary objects or secrets.
            raise EmailTemplateRenderError(f"Template variable '{key}' must be a simple value.")
    return normalized


def _replace_placeholders(source: str, values: Mapping[str, str], allowed: set[str], *, escape_values: bool) -> str:
    found = set(_PLACEHOLDER_RE.findall(source or ""))
    undeclared = found - allowed
    if undeclared:
        names = ", ".join(sorted(undeclared))
        raise EmailTemplateRenderError(f"Template uses undeclared variable(s): {names}.")

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        value = values.get(name, "")
        return html.escape(value, quote=True) if escape_values else value

    return _PLACEHOLDER_RE.sub(replace, source or "")


def _safe_url(value: str) -> bool:
    candidate = value.strip()
    if not candidate or any(ord(char) < 32 for char in candidate):
        return False
    parsed = urlsplit(candidate)
    return parsed.scheme.lower() in _ALLOWED_URL_SCHEMES


class _EmailHTMLSanitizer(HTMLParser):
    """Strip unsafe markup while retaining a conservative email-friendly subset."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open_tags: list[str] = []
        self.suppressed_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.suppressed_tags:
            if tag in {"script", "style", "iframe", "object", "embed", "svg", "math"}:
                self.suppressed_tags.append(tag)
            return
        if tag in {"script", "style", "iframe", "object", "embed", "svg", "math"}:
            self.suppressed_tags.append(tag)
            return
        if tag not in _ALLOWED_TAGS:
            return

        allowed_attrs = _ALLOWED_ATTRIBUTES.get(tag, set())
        safe_attrs: list[str] = []
        for name, value in attrs:
            name = name.lower()
            if value is None or name not in allowed_attrs:
                continue
            if name == "href" and not _safe_url(value):
                continue
            safe_attrs.append(f'{name}="{html.escape(value, quote=True)}"')

        attr_text = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        if tag in _VOID_TAGS:
            self.parts.append(f"<{tag}{attr_text}>")
            return

        self.parts.append(f"<{tag}{attr_text}>")
        self.open_tags.append(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.suppressed_tags:
            if tag == self.suppressed_tags[-1]:
                self.suppressed_tags.pop()
            return
        if tag not in _ALLOWED_TAGS or tag in _VOID_TAGS or tag not in self.open_tags:
            return
        # Close any nested allowed tags above this one to keep output balanced.
        while self.open_tags:
            current = self.open_tags.pop()
            self.parts.append(f"</{current}>")
            if current == tag:
                break

    def handle_data(self, data: str) -> None:
        if not self.suppressed_tags:
            self.parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        self.parts.append(f"&amp;{html.escape(name)};")

    def handle_charref(self, name: str) -> None:
        self.parts.append(f"&amp;#{html.escape(name)};")

    def get_html(self) -> str:
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts)


def sanitize_email_html(source: str | None) -> str:
    """Return sanitized HTML containing only the supported safe markup subset."""
    if source is None:
        return ""
    if not isinstance(source, str):
        raise EmailTemplateRenderError("Template HTML must be text.")
    parser = _EmailHTMLSanitizer()
    try:
        parser.feed(source)
        parser.close()
    except Exception as exc:
        raise EmailTemplateRenderError("Template HTML could not be sanitized.") from exc
    return parser.get_html()


def render_email_template(template: Any, values: Mapping[str, Any] | None = None) -> dict[str, str]:
    """Render a template model into safe subject, HTML, and optional text bodies.

    Only variables listed in ``template.available_variables`` may appear in
    placeholders or be supplied by the caller. Missing declared variables
    render as empty strings.
    """
    allowed = _declared_variables(template)
    supplied = _normalize_variables(values)
    unexpected = set(supplied) - allowed
    if unexpected:
        names = ", ".join(sorted(unexpected))
        raise EmailTemplateRenderError(f"Unsupported template variable(s): {names}.")

    subject_source = getattr(template, "subject", "") or ""
    html_source = getattr(template, "html_body", "") or ""
    text_source = getattr(template, "text_body", None) or ""

    subject = _replace_placeholders(subject_source, supplied, allowed, escape_values=False)
    html_rendered = _replace_placeholders(html_source, supplied, allowed, escape_values=True)
    text_rendered = _replace_placeholders(text_source, supplied, allowed, escape_values=False)

    return {
        "subject": subject,
        "html_body": sanitize_email_html(html_rendered),
        "text_body": text_rendered,
    }
