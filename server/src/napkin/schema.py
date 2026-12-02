"""JSON Schema validation with messages written for agents.

`components/<kind>/schema.json` is the single source of truth for a spec. A
schema node may carry `errorMessage` (the ajv-errors keyword) to replace the
generic message for that node, e.g. for `oneOf` alternatives.
"""

from __future__ import annotations

import json
from functools import cache
from typing import Any

import jsonschema
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource
from referencing.jsonschema import DRAFT202012

from .blocks import SpecError
from .paths import components_dir


@cache
def load_schema(kind: str) -> dict[str, Any]:
    return json.loads((components_dir() / kind / "schema.json").read_text())


def _retrieve(uri: str) -> Resource:
    """`napkin:<kind>` is that component's schema, so a schema can reuse another's
    definitions: `{"$ref": "napkin:plot#/$defs/params"}`."""
    scheme, _, kind = uri.partition(":")
    if scheme != "napkin" or not (components_dir() / kind / "schema.json").is_file():
        raise NoSuchResource(ref=uri)
    return DRAFT202012.create_resource(load_schema(kind))


@cache
def _validator(kind: str) -> Draft202012Validator:
    schema = load_schema(kind)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=Registry(retrieve=_retrieve))


def validate(kind: str, spec: dict[str, Any]) -> None:
    """Raise SpecError naming the field and what to change."""
    errors = list(_validator(kind).iter_errors({"kind": kind, **spec}))
    if errors:
        raise to_spec_error(jsonschema.exceptions.best_match(errors))


def format_path(path: Any) -> str:
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out


def to_spec_error(error: ValidationError) -> SpecError:
    # The innermost node with an errorMessage wins; walk up from the failure.
    node: ValidationError | None = error
    while node is not None:
        if isinstance(node.schema, dict) and "errorMessage" in node.schema:
            return SpecError(node.schema["errorMessage"], format_path(node.absolute_path) or None)
        node = node.parent
    path = format_path(error.absolute_path) or None
    validator, schema, instance = error.validator, error.schema, error.instance
    if validator == "additionalProperties":
        allowed = list(schema.get("properties", {}))
        extra = sorted(set(instance) - set(allowed))
        hint = f" (allowed: {', '.join(k for k in allowed if k != 'kind')})" if allowed else ""
        return SpecError(f"unknown field `{extra[0] if extra else '?'}`{hint}", path)
    if validator == "required":
        missing = [k for k in error.validator_value if k not in instance]
        return SpecError(f"missing field `{missing[0]}`", path)
    if validator in ("anyOf", "oneOf") and error.context and all(
            e.validator == "required" for e in error.context):
        # Alternatives like `f` or `panels`: name them all.
        missing = [k for e in error.context for k in e.validator_value if k not in instance]
        return SpecError("missing field " + " or ".join(f"`{k}`" for k in missing), path)
    if validator == "type":
        want = error.validator_value
        want = " or ".join(want) if isinstance(want, list) else want
        return SpecError(f"expected {want}, got {_type_name(instance)}", path)
    if validator == "enum":
        return SpecError(f"must be one of {', '.join(map(str, error.validator_value))}", path)
    if validator == "pattern" and path and path.endswith("id"):
        return SpecError("must start with a letter, then letters, digits, `_` or `-`", path)
    if validator in ("minItems", "maxItems") and isinstance(instance, list):
        return SpecError(f"wrong number of items ({len(instance)})", path)
    if validator == "minProperties":
        return SpecError("must not be empty", path)
    return SpecError(error.message, path)


def _type_name(value: Any) -> str:
    return {dict: "mapping", list: "list", str: "string", bool: "boolean", type(None): "null",
            int: "number", float: "number"}.get(type(value), type(value).__name__)
