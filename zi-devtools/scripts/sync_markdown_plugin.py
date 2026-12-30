"""Produce the standalone Markdown candidate declaration; never edit frozen deliveries."""

import argparse
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
folder = root / "plugins/markdown"


def obj(properties):
    return dict(type="object", properties=properties, required=list(properties), additionalProperties=False)


def integer(maximum):
    return dict(type="integer", minimum=0, maximum=maximum)


success = obj(
    {
        "ok": {"type": "boolean", "const": True},
        "inputBytes": integer(2097152),
        "utf8Bytes": integer(2097152),
        "htmlBytes": {"type": "integer", "minimum": 1, "maximum": 16777216},
        "eventCount": integer(200000),
        "mimeType": {"type": "string", "const": "text/html"},
        "sourceUnchanged": {"type": "boolean", "const": True},
        "sourceToolVersion": {"type": "string", "maxLength": 32},
    }
)
failure = obj(
    {
        "ok": {"type": "boolean", "const": False},
        "error": obj(
            {
                "code": {"type": "string", "const": "MARKDOWN_FAILED"},
                "message": {"type": "string", "maxLength": 512},
            }
        ),
    }
)
schema = {"oneOf": [success, failure]}
cap = dict(
    id="devtools.markdown.render",
    title="Markdown preview and HTML export",
    description="Preview UTF-8 Markdown and export a complete separate HTML file. Original content is preserved. Input up to 2 MiB, 200000 structural events; HTML up to 16 MiB.",
    inputSchema=dict(
        type="object",
        properties={"sourceMode": dict(type="string", enum=["file", "draft"], default="file")},
        required=[],
        additionalProperties=False,
    ),
    outputSchema=schema,
    maxResultBytes=2048,
    executionProfile="resource.wasi.markdown.v1",
    directory=dict(
        categoryId="text",
        aliases=["markdown", "md", "Markdown预览", "HTML导出", "文档预览"],
        description="确认提供UTF-8文本后预览Markdown、另存完整HTML；不改写原文件。",
    ),
)
manifest = dict(
    schemaVersion=2,
    id="com.zicode.devtools.markdown",
    name="ZiDevTools Markdown",
    displayName="ZiDevTools Markdown",
    description="Preview Markdown and explicitly save complete inert HTML without changing the original file.",
    version="0.1.1",
    publisher="zicode",
    license="MIT",
    engines={"zicode": ">=0.1.0 <1.0.0", "pluginApi": "^1.0.0"},
    requiredProfiles={
        "resource.wasi.markdown.v1": "=1.0.0-preview.2",
        "output.schema.v1": "=1.0.0-rc.1",
        "resource.output.types.v1": "=1.0.0-preview.1",
        "tool.directory.v1": "=1.0.0-preview.1",
    },
    activationEvents=["onCapability:devtools.markdown.render"],
    runtime={
        "wasi": "runtime/tools.wasm",
        "resourceInputProfile": "resource.wasi.input.draft2",
        "resourceOutputProfile": "resource.wasi.output.draft1",
    },
    contributes=dict(activities=[], views=[], commands=[], piTools=[], capabilities=[cap]),
    permissions=dict(
        required=[
            dict(
                name="resource.read",
                reason="Read only the UTF-8 text explicitly provided and confirmed for this operation.",
            )
        ],
        optional=[],
    ),
)
if not args.check:
    folder.mkdir(parents=True, exist_ok=True)
for name, value in [("plugin.json", manifest), ("output.schema.json", schema)]:
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        assert (folder / name).read_text(encoding="utf-8") == text, (
            name + " differs from the canonical declaration"
        )
    else:
        (folder / name).write_text(text, encoding="utf-8")
print("Markdown declaration verified" if args.check else "Markdown declaration generated")
