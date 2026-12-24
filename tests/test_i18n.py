import json
import re
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "ytpipeline"
STATIC = PACKAGE / "static"
LANGS = {p.stem: json.loads(p.read_text("utf-8")) for p in (STATIC / "i18n").glob("*.json")}
ENGLISH = LANGS["en"]


def test_languages_match_the_ui():
    offered = re.findall(r'<option value="([\w-]+)">', (STATIC / "index.html").read_text("utf-8"))
    assert set(offered) == set(LANGS) == {"en", "ja", "zh-Hant"}


def test_translations_have_the_same_keys_and_placeholders():
    def shape(messages):
        return {k: sorted(re.findall(r"\{\w+\}", v)) for k, v in messages.items()}
    for messages in LANGS.values():
        assert shape(messages) == shape(ENGLISH)


def test_every_key_used_by_the_page_exists():
    html = (STATIC / "index.html").read_text("utf-8")
    js = (STATIC / "client.js").read_text("utf-8")
    used = set(re.findall(r'data-i18n(?:-placeholder|-title)?="(\w+)"', html))
    used |= set(re.findall(r"\bt\('(\w+)'", js))
    for args in re.findall(r"setText\((.*)\);", js):
        used |= set(re.findall(r"'([a-z]+(?:_[a-z]+)*)'(?=,|$| :)", args))
    assert used <= set(ENGLISH)


def test_every_server_error_code_is_translated():
    source = "".join(p.read_text("utf-8") for p in PACKAGE.glob("*.py"))
    codes = set(re.findall(r'(?:PipelineError|BadRequest|NotFound|Busy)\(\s*f?"[^"]*",\s*"(\w+)"', source))
    codes |= set(re.findall(r'error_code="(\w+)"', source))
    assert len(codes) >= 18
    assert {f"error.{c}" for c in codes} <= set(ENGLISH)
