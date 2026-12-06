"""LLM providers (mock, Ollama, Gemini), the prompts, and validation of what comes back.

Three judgement tasks go to the LLM:
  name  - accessible name for an icon button, empty link or unlabelled form field
  alt   - image alt text, including the decision "decorative or informative"
  title - a document <title>
The model must answer in JSON. Code then validates the answer; a rejected answer becomes feedback
for the next attempt.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from urllib.parse import unquote, urlparse


class LLMError(RuntimeError):
    """The provider failed (network, timeout, bad JSON). The agent records it and retries."""


class Rejected(ValueError):
    """The answer arrived but broke a rule. The message is sent back to the model as feedback."""


# maxLength is enforced by Ollama's grammar: without it a small model can run on inside a string
# until the context fills up (seen on real marketing pages). Slightly above the validation limits,
# so an over-long answer is rejected with feedback rather than silently cut.
_STR = lambda n: {"type": "string", "maxLength": n}
SCHEMAS = {
    "name": {"type": "object", "properties": {"label": _STR(90), "reason": _STR(160)}, "required": ["label", "reason"]},
    "alt": {"type": "object", "properties": {"decorative": {"type": "boolean"}, "alt": _STR(160), "reason": _STR(160)},
            "required": ["decorative", "alt", "reason"]},
    "title": {"type": "object", "properties": {"title": _STR(80), "reason": _STR(160)}, "required": ["title", "reason"]},
}

SYSTEM = ("You fix accessibility problems on web pages. You write the text that screen-reader users hear. "
          "Be specific to this page, short and plain. Answer with JSON only; "
          "'reason' is one short sentence.")

_RULES = {
    "name": ("Write the accessible name (aria-label) for this {kind}.\n"
             "- 1 to 5 words that say what it does or where it goes, e.g. 'Search', 'Open cart', "
             "'Email address', 'Follow us on Instagram'.\n"
             "- Do not use the words 'button', 'link', 'icon' or 'image', and never 'click here'.\n"
             "- Use the page's language."),
    "alt": ("Decide whether this image is decorative, then write its alt text.\n"
            "- Decorative means it adds no information: spacers, dividers, background flourishes, or a "
            "picture that repeats text right next to it. Then set decorative=true and alt=''.\n"
            "- Otherwise describe what the image shows that matters on this page, in at most 12 words. "
            "If text next to it already names the thing (a product, a person), the alt can be that name.\n"
            "- If the image is the only content of a link, say where the link goes.\n"
            "- The file name can hint that an image is decorative (divider, spacer, background).\n"
            "- Do not start with 'image of' or 'picture of', and never use the file name."),
    "title": ("Write the <title> for this page: what the page is, then the site name, e.g. "
              "'Summer dresses - Northwind Clothing'. Under 60 characters."),
}

_KIND = {"button": "icon-only button", "a": "link with no text", "input": "form field",
         "select": "drop-down list", "textarea": "text area"}


def build_prompt(task: str, ctx: dict, feedback: str | None) -> str:
    kind = _KIND.get(ctx.get("tag", ""), ctx.get("tag", "element"))
    if task == "title":
        sections = [("About the page", {"Page URL": ctx.get("url"), "Main heading": ctx.get("h1"),
                                        "Start of the page text": ctx.get("page_text")})]
    else:
        attrs = ctx.get("attrs", {})
        own = {k: v for k, v in attrs.items() if k in ("class", "id", "name", "type", "title", "role", "placeholder")
               or k.startswith(("data-", "aria-"))}
        file = (ctx.get("src") or "").split("?")[0].rsplit("/", 1)[-1]
        sections = [
            ("Clues on the element itself (most reliable)", {
                **{f"{k} attribute": v for k, v in own.items()},
                "Image file name (a hint only, never the answer)": file,
                "SVG title": ctx.get("svg_title"),
                "Icon inside it (from its class names)": ", ".join(ctx.get("icons") or []),
                "Keyword hints from its attributes": ", ".join(keyword_hints(ctx)),
                "Link goes to": ctx.get("href"),
                "It is the only content of a link to": ctx.get("link_only"),
                "Element just before it": (ctx.get("neighbours") or ["", ""])[0],
                "Element just after it": (ctx.get("neighbours") or ["", ""])[1],
                "Size on screen (px)": "x".join(map(str, ctx["size"])) if ctx.get("size") else None,
            }),
            ("Page context (text of OTHER elements: use it to understand the page, do not copy it)", {
                "Text around it": (ctx.get("near_text") or "")[:250],
                "Nearest heading above": ctx.get("heading"),
                "Page title": ctx.get("page_title"),
            }),
            ("Element HTML", {"": (ctx.get("html") or "")[:400]}),
        ]
    lines = [_RULES[task].format(kind=kind)]
    if ctx.get("image_b64"):
        lines.append("A screenshot of the element is attached. Describe what you see in it.")
    for title, facts in sections:
        facts = {k: v for k, v in facts.items() if v}
        if facts:
            lines += ["", f"{title}:"] + [f"- {k}: {v}" if k else str(v) for k, v in facts.items()]
    if feedback:
        lines += ["", f"Your previous answer was rejected: {feedback}", "Give a better answer."]
    return "\n".join(lines)


# ---------------------------------------------------------------- validation

_GENERIC = {"button", "link", "icon", "image", "img", "picture", "photo", "graphic", "click", "click here",
            "here", "more", "read more", "untitled", "label", "input", "field", "logo", "null", "none", "n/a"}
_FILENAME = re.compile(r"\.(png|jpe?g|gif|svg|webp|avif|bmp|ico)\b|^[\w-]+_[\w-]+$|^(img|dsc|image)[-_ ]?\d+", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^\w\s]", "", s).strip().lower()


def validate(task: str, answer: dict) -> dict:
    """Check the model's answer and return a cleaned copy, or raise Rejected with the reason."""
    if not isinstance(answer, dict):
        raise Rejected("the answer was not a JSON object")
    reason = str(answer.get("reason", "")).strip()[:300]
    if task == "alt":
        decorative = answer.get("decorative") in (True, "true")
        alt = re.sub(r"^(an? )?(image|picture|photo|graphic) of\s+", "", str(answer.get("alt", "")).strip(), flags=re.I)
        if decorative:
            return {"decorative": True, "alt": "", "reason": reason}
        alt = alt[:1].upper() + alt[1:]
        if len(alt) < 3:
            raise Rejected("alt text is empty; describe the image or mark it decorative")
        if len(alt) > 125 or len(alt.split()) > 16:
            raise Rejected(f"alt text has {len(alt.split())} words; use at most 12 and do not copy the page text")
        if _FILENAME.search(alt) or _norm(alt) in _GENERIC:
            raise Rejected(f"'{alt}' is a file name or a generic word, not a description")
        return {"decorative": False, "alt": alt, "reason": reason}
    key = "label" if task == "name" else "title"
    text = re.sub(r"\s+", " ", str(answer.get(key, ""))).strip().strip("\"'")
    limit = 80 if task == "name" else 70
    if len(text) < 2:
        raise Rejected(f"the {key} is empty")
    if len(text) > limit:
        raise Rejected(f"the {key} is {len(text)} characters; keep it under {limit}")
    words = _norm(text).split()
    if task == "name" and len(words) > 7:
        raise Rejected(f"'{text}' has {len(words)} words; use at most 5")
    if _norm(text) in _GENERIC or (task == "name" and words and words[0] in ("button", "link", "icon")):
        raise Rejected(f"'{text}' is generic; say what this control does or where it goes")
    if _FILENAME.search(text):
        raise Rejected(f"'{text}' looks like a file name")
    return {key: text, "reason": reason}


# ---------------------------------------------------------------- providers

def _post_json(url: str, body: dict, headers: dict, timeout: int) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise LLMError(f"HTTP {e.code} from {urlparse(url).netloc}: {e.read()[:300].decode(errors='replace')}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LLMError(f"cannot reach {urlparse(url).netloc}: {getattr(e, 'reason', e)}") from None


def _parse(text: str) -> dict:
    try:
        return json.loads(re.sub(r"^```(json)?|```$", "", text.strip()).strip())
    except json.JSONDecodeError:
        raise Rejected(f"the answer was not valid JSON: {text[:120]!r}") from None


DEFAULT_OLLAMA_MODEL = "gemma3:4b"


class Ollama:
    def __init__(self, model: str | None = None):
        self.model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
        self.host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
        self.name = f"ollama:{self.model}"
        try:
            info = _post_json(f"{self.host}/api/show", {"model": self.model}, {}, timeout=20)
        except LLMError as e:
            if "HTTP 404" in str(e):
                raise LLMError(f"model {self.model} is not installed; run: ollama pull {self.model}") from None
            raise LLMError(f"{e}. Is Ollama running? Start it, or use --llm mock") from None
        self.vision = "vision" in info.get("capabilities", [])

    def ask(self, task: str, ctx: dict, feedback: str | None = None) -> dict:
        if not self.vision:
            ctx = {k: v for k, v in ctx.items() if k != "image_b64"}
        user = {"role": "user", "content": build_prompt(task, ctx, feedback)}
        if ctx.get("image_b64"):
            user["images"] = [ctx["image_b64"]]
        body = {"model": self.model, "stream": False, "format": SCHEMAS[task],
                "options": {"temperature": 0.6 if feedback else 0.2, "num_predict": 300},
                "messages": [{"role": "system", "content": SYSTEM}, user]}
        r = _post_json(f"{self.host}/api/chat", body, {}, timeout=120)
        return _parse(r.get("message", {}).get("content", ""))


class Gemini:
    def __init__(self, model: str | None = None):
        self.key = os.environ.get("GEMINI_API_KEY", "")
        if not self.key:
            raise LLMError("set GEMINI_API_KEY (free key from https://aistudio.google.com/apikey)")
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.name = f"gemini:{self.model}"

    def ask(self, task: str, ctx: dict, feedback: str | None = None) -> dict:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {"systemInstruction": {"parts": [{"text": SYSTEM}]},
                "contents": [{"role": "user", "parts": [{"text": build_prompt(task, ctx, feedback)}] + (
                    [{"inlineData": {"mimeType": "image/png", "data": ctx["image_b64"]}}] if ctx.get("image_b64") else [])}],
                "generationConfig": {"responseMimeType": "application/json",
                                     "responseJsonSchema": SCHEMAS[task], "temperature": 0.6 if feedback else 0.2}}
        for wait in (0, 20):  # one slow retry for the free tier's per-minute limit
            time.sleep(wait)
            try:
                r = _post_json(url, body, {"x-goog-api-key": self.key}, timeout=60)
                break
            except LLMError as e:
                if "HTTP 429" not in str(e) or wait:
                    raise
        try:
            return _parse(r["candidates"][0]["content"]["parts"][0]["text"])
        except (KeyError, IndexError):
            raise LLMError(f"unexpected Gemini response: {str(r)[:200]}") from None


class Mock:
    """No model at all: rules of thumb a developer might script. The baseline the LLM must beat."""
    name = "mock"
    def ask(self, task: str, ctx: dict, feedback: str | None = None) -> dict:
        if feedback:
            raise Rejected("the rule-based baseline has no second idea")
        attrs = ctx.get("attrs", {})
        if task == "title":
            return {"title": ctx.get("h1") or urlparse(ctx.get("url", "")).netloc, "reason": "main heading"}
        if task == "alt":
            stem = _humanize(urlparse(ctx.get("src", "")).path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
            deco = any(w in stem.lower() for w in ("spacer", "divider", "decor", "background", "bg", "pixel"))
            return {"decorative": deco, "alt": "" if deco else stem, "reason": "from the file name"}
        for source in (ctx.get("svg_title"), attrs.get("title"), ctx.get("label_text"), attrs.get("placeholder")):
            if source:
                return {"label": source, "reason": "from an existing attribute"}
        hints = keyword_hints(ctx)
        if hints:
            return {"label": hints[0], "reason": "keyword in the element's attributes"}
        if attrs.get("name") or attrs.get("id"):
            return {"label": _humanize(attrs.get("name") or attrs.get("id")), "reason": "from the field name"}
        if ctx.get("href"):
            return {"label": _humanize(urlparse(ctx["href"]).path.strip("/").rsplit("/", 1)[-1]) or "Home",
                    "reason": "from the link URL"}
        return {"label": "", "reason": "nothing to go on"}


# Common abbreviations and icon names in class, id, name and data-* attributes. Used by the mock
# provider directly, and passed to the LLM as hints (small models do not know "fav" or "qty").
KEYWORDS = {
    "search": "Search", "cart": "Cart", "basket": "Basket", "bag": "Shopping bag", "menu": "Menu",
    "hamburger": "Menu", "burger": "Menu","close": "Close", "dismiss": "Close",
    "user": "Account", "account": "Account", "profile": "Account", "login": "Sign in", "signin": "Sign in",
    "fav": "Save to favourites", "favorite": "Save to favourites", "favourite": "Save to favourites",
    "heart": "Save to favourites",
    "wishlist": "Wishlist", "wish": "Wishlist", "like": "Like", "facebook": "Facebook", "instagram": "Instagram",
    "twitter": "Twitter", "x-twitter": "X (Twitter)", "linkedin": "LinkedIn", "youtube": "YouTube",
    "tiktok": "TikTok", "pinterest": "Pinterest", "github": "GitHub", "whatsapp": "WhatsApp", "home": "Home",
    "next": "Next", "prev": "Previous", "previous": "Previous", "play": "Play", "pause": "Pause",
    "share": "Share", "mail": "Email", "email": "Email address", "newsletter": "Email address",
    "qty": "Quantity", "quantity": "Quantity", "tel": "Phone number", "phone": "Phone number",
    "zip": "Postcode", "postcode": "Postcode", "postal": "Postcode", "pwd": "Password", "password": "Password",
    "dob": "Date of birth", "sort": "Sort by", "filter": "Filter", "size": "Size", "colour": "Colour",
    "color": "Colour", "lang": "Language", "language": "Language", "country": "Country", "currency": "Currency",
}


# Icon names (lucide, Font Awesome, Bootstrap Icons...) that mean something different from their words.
ICON_NAMES = {
    "chevron-left": "Previous", "chevron-right": "Next", "arrow-left": "Previous", "arrow-right": "Next",
    "angle-left": "Previous", "angle-right": "Next", "caret-left": "Previous", "caret-right": "Next",
    "x": "Close", "xmark": "Close", "times": "Close", "trash": "Delete", "trash-2": "Delete",
    "pencil": "Edit", "edit": "Edit", "plus": "Add", "minus": "Remove", "bell": "Notifications",
    "settings": "Settings", "cog": "Settings", "gear": "Settings", "map-pin": "Location",
    "calendar": "Choose date", "download": "Download", "upload": "Upload", "copy": "Copy",
    "ellipsis": "More options", "more-horizontal": "More options", "more-vertical": "More options",
}


def _utility(token: str) -> bool:
    """Tailwind-style utility classes (size-11, md:flex, bg-[#fff], w-1/2) carry no meaning."""
    return bool(re.search(r"[\d:/\[\]]", token))


def keyword_hints(ctx: dict) -> list[str]:
    attrs = ctx.get("attrs", {})
    values = [v for k, v in attrs.items() if k in ("class", "id", "name", "type") or k.startswith("data-")]
    tokens = [t for v in values for t in v.split() if not _utility(t)]
    hay = " ".join(tokens + [urlparse(ctx.get("href", "")).netloc, urlparse(ctx.get("href", "")).path])
    words = re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", hay).lower())
    hints = [ICON_NAMES[i] for i in ctx.get("icons", []) if i in ICON_NAMES]
    hints += [KEYWORDS[w] for i in ctx.get("icons", []) for w in i.split("-") if w in KEYWORDS]
    return list(dict.fromkeys(hints + [KEYWORDS[w] for w in words if w in KEYWORDS]))


def _humanize(s: str) -> str:
    s = re.sub(r"[-_.]+", " ", unquote(s or "")).strip()
    return s[:1].upper() + s[1:]


def make(provider: str, model: str | None = None):
    if provider == "mock":
        return Mock()
    if provider == "ollama":
        return Ollama(model)
    if provider == "gemini":
        return Gemini(model)
    raise ValueError(f"unknown provider {provider!r}; use mock, ollama or gemini")
