"""Produce the independent image-metadata source manifest and schemas; never edit frozen deliveries."""

import argparse
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
folder = root / "plugins/image-metadata"
parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
if not args.check:
    folder.mkdir(parents=True, exist_ok=True)


def obj(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


def integer(maximum, minimum=0):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def text(maximum=128):
    return {"type": "string", "maxLength": maximum}


metadata = obj(
    {
        "format": {"type": "string", "enum": ["PNG", "JPEG", "WebP"]},
        "exif": integer(4294967295),
        "hasExifGpsDirectory": {"type": "boolean"},
        "icc": integer(4294967295),
        "xmp": integer(4294967295),
        "text": integer(4294967295),
        "iptc": integer(4294967295),
        "other": integer(4294967295),
        "animation": {"type": "boolean", "const": False},
        "hasRecognizedMetadata": {"type": "boolean"},
    }
)
version = {"type": "string", "maxLength": 32}
report = obj(
    {
        "schemaVersion": {"type": "integer", "const": 2},
        "material": {"type": "string", "const": "image-metadata-report"},
        "generatedBy": obj(
            {
                "toolId": {"type": "string", "const": "image-metadata"},
                "toolVersion": version,
                "runtimeFingerprint": obj(
                    {
                        "schema": {"type": "integer", "const": 1},
                        "appVersion": version,
                        "os": text(32),
                        "architecture": text(32),
                        "buildProfile": {"type": "string", "enum": ["debug", "release"]},
                        "sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                    }
                ),
            }
        ),
        "origin": obj(
            {"toolId": {"type": "string", "const": "image-metadata"}, "version": version, "utc": text(32)}
        ),
        "source": obj(
            {
                "bytes": integer(32 * 1024 * 1024, 1),
                "displayWidth": integer(12000, 1),
                "displayHeight": integer(12000, 1),
                "metadata": metadata,
            }
        ),
        "cleanedPreview": {
            "oneOf": [
                {"type": "null"},
                obj(
                    {
                        "bytes": integer(128 * 1024 * 1024, 1),
                        "metadata": metadata,
                        "jpegQuality": {"oneOf": [{"type": "null"}, integer(95, 35)]},
                        "kind": {"type": "string", "const": "encoded-preview"},
                        "saved": {"type": "null"},
                    }
                ),
            ]
        },
        "notes": text(1024),
    }
)
success = obj(
    {
        "ok": {"type": "boolean", "const": True},
        "operation": {"type": "string", "enum": ["inspect", "clean"]},
        "report": report,
        "previewIndex": integer(1),
    }
)
failure = obj(
    {
        "ok": {"type": "boolean", "const": False},
        "error": obj({"code": {"type": "string", "const": "IMAGE_METADATA_FAILED"}, "message": text(512)}),
    }
)
output = {"oneOf": [success, failure]}
quality = integer(95, 35) | {"title": "JPEG quality (35–95)", "default": 85}
caps = []
for operation, title, description in [
    (
        "inspect",
        "Inspect image metadata",
        "Count metadata blocks and preview image orientation without exposing metadata values.",
    ),
    (
        "clean",
        "Clean image metadata",
        "Remove recognized metadata, apply image orientation and create a separate image copy. Check colors and quality before saving.",
    ),
]:
    caps.append(
        {
            "id": f"devtools.image.metadata.{operation}",
            "title": title,
            "description": description,
            "inputSchema": obj({"quality": quality}, []) if operation == "clean" else obj({}),
            "outputSchema": output,
            "maxResultBytes": 49152,
            "executionProfile": "resource.wasi.image.metadata.v1",
            "resourceInputMimeTypes": ["image/png", "image/jpeg", "image/webp"],
            "directory": {
                "categoryId": "media",
                "aliases": [
                    "image metadata",
                    "EXIF",
                    "GPS",
                    "ICC",
                    "XMP",
                    "图片元数据",
                    "图片隐私",
                    title,
                    "检查图片元数据" if operation == "inspect" else "清理图片元数据",
                ],
                "description": description,
            },
        }
    )
manifest = {
    "schemaVersion": 2,
    "id": "com.zicode.devtools.image.metadata",
    "name": "ZiDevTools Image Metadata",
    "displayName": "ZiDevTools Image Metadata",
    "description": "Inspect metadata and clean static PNG, JPEG or WebP images. Original files are preserved.",
    "version": "0.1.0",
    "publisher": "zicode",
    "license": "MIT",
    "engines": {"zicode": ">=0.1.0 <1.0.0", "pluginApi": "^1.0.0"},
    "requiredProfiles": {
        "resource.wasi.image.metadata.v1": "=1.0.0-preview.1",
        "resource.wasi.output.draft2": "=1.0.0-preview.1",
        "resource.save.image-metadata.v1": "=1.0.0-preview.1",
        "output.schema.v1": "=1.0.0-rc.1",
        "resource.output.types.v1": "=1.0.0-preview.1",
        "resource.input.types.v1": "=1.0.0-preview.1",
        "tool.directory.v1": "=1.0.0-preview.1",
    },
    "activationEvents": [f"onCapability:{cap['id']}" for cap in caps],
    "runtime": {
        "wasi": "runtime/tools.wasm",
        "resourceInputProfile": "resource.wasi.input.draft2",
        "resourceOutputProfile": "resource.wasi.output.draft2",
    },
    "contributes": {"activities": [], "views": [], "commands": [], "piTools": [], "capabilities": caps},
    "permissions": {
        "required": [
            {
                "name": "resource.read",
                "reason": "Read only the image explicitly selected and confirmed for this operation.",
            }
        ],
        "optional": [],
    },
}
for name, value in [("plugin.json", manifest), ("output.schema.json", output)]:
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        assert (folder / name).read_text(encoding="utf-8") == text, name
    else:
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
