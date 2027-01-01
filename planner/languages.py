"""The app in many languages.

Text is written in English inside tr(...) calls (Python and JavaScript) and
{% tr "..." %} tags (templates). The first time someone picks a language, the AI
translates that text and the result is saved in planner/translations/, so it is
only done once. Anything without a translation is shown in English.
"""

import ast
import json
import re
import string
from contextvars import ContextVar
from pathlib import Path

from django.conf import settings
from django.utils.functional import lazy

from .subjects import SUBJECTS

# code -> (name in that language, English name)
LANGUAGES = {
    "en": ("English", "English"),
    "uz": ("Oʻzbekcha", "Uzbek"),
    "mn": ("Монгол", "Mongolian"),
    "ko": ("한국어", "Korean"),
    "ja": ("日本語", "Japanese"),
    "zh": ("中文", "Simplified Chinese"),
    "hi": ("हिन्दी", "Hindi"),
    "bn": ("বাংলা", "Bengali"),
    "es": ("Español", "Spanish"),
    "fr": ("Français", "French"),
    "de": ("Deutsch", "German"),
    "pt": ("Português", "Portuguese"),
    "it": ("Italiano", "Italian"),
    "nl": ("Nederlands", "Dutch"),
    "sv": ("Svenska", "Swedish"),
    "pl": ("Polski", "Polish"),
    "uk": ("Українська", "Ukrainian"),
    "ru": ("Русский", "Russian"),
    "kk": ("Қазақша", "Kazakh"),
    "ky": ("Кыргызча", "Kyrgyz"),
    "tg": ("Тоҷикӣ", "Tajik"),
    "az": ("Azərbaycanca", "Azerbaijani"),
    "tr": ("Türkçe", "Turkish"),
    "ar": ("العربية", "Arabic"),
    "fa": ("فارسی", "Persian"),
    "ur": ("اردو", "Urdu"),
    "he": ("עברית", "Hebrew"),
    "el": ("Ελληνικά", "Greek"),
    "ne": ("नेपाली", "Nepali"),
    "th": ("ไทย", "Thai"),
    "vi": ("Tiếng Việt", "Vietnamese"),
    "id": ("Bahasa Indonesia", "Indonesian"),
    "ms": ("Bahasa Melayu", "Malay"),
    "tl": ("Filipino", "Filipino"),
    "sw": ("Kiswahili", "Swahili"),
}
RIGHT_TO_LEFT = {"ar", "fa", "ur", "he"}

# The language of the request being handled.
current = ContextVar("language", default="en")

APP = Path(__file__).resolve().parent


def translations_file(code):
    return Path(settings.TRANSLATIONS_DIR) / f"{code}.json"


def load(code):
    try:
        return json.loads(translations_file(code).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def tr(text, /, **values):
    """`text` in the current language, with {placeholders} filled in."""
    code = current.get()
    if code != "en":
        text = load(code).get(text, text)
    return text.format(**values) if values else text


# For form fields, which are defined before any request has a language.
lazy_tr = lazy(tr, str)


def javascript_strings():
    source = (APP / "static" / "planner" / "app.js").read_text(encoding="utf-8")
    return re.findall(r'\btr\("((?:[^"\\]|\\.)*)"', source)


def all_strings():
    """Every piece of English text the app can show."""
    found = [name for name, _ in SUBJECTS.values()] + javascript_strings()
    for path in (APP / "templates").rglob("*.html"):
        found += re.findall(r'{% tr "([^"]*)"', path.read_text(encoding="utf-8"))
    for path in APP.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("tr", "lazy_tr")
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                found.append(node.args[0].value)
    return list(dict.fromkeys(found))


def placeholders(text):
    return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)


def ensure(code):
    """Translate whatever `code` is still missing. Raises ai.AIError."""
    from . import ai

    if code == "en":
        return
    saved = load(code)
    missing = [text for text in all_strings() if text not in saved]
    if not missing:
        return
    for text, translated in zip(missing, ai.translate(missing, LANGUAGES[code][1])):
        # A translation that lost a {placeholder} would break the page.
        try:
            if placeholders(translated) == placeholders(text):
                saved[text] = translated
        except ValueError:
            pass
    translations_file(code).parent.mkdir(parents=True, exist_ok=True)
    translations_file(code).write_text(
        json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8"
    )


class LanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        code = request.session.get("language", "en")
        token = current.set(code if code in LANGUAGES else "en")
        try:
            return self.get_response(request)
        finally:
            current.reset(token)


def context(request):
    code = current.get()
    return {
        "language": code,
        "direction": "rtl" if code in RIGHT_TO_LEFT else "ltr",
        "languages": [(key, names[0]) for key, names in LANGUAGES.items()],
        "js_strings": {text: tr(text) for text in javascript_strings()},
    }
