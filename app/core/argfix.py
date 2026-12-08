"""D-104 B3 (Qwen Code Q14): wrong-type tool arguments, fixed in code before the call runs.

Small models send "5" for an integer, "true" for a boolean, '["a", "b"]' for a list or 5 for a string. The tool's
JSON schema says what each parameter should be; `coerce` makes only the clean, certain conversions and leaves
anything else as it came (the tool's own error then tells the model)."""
import json
import re

_INT = re.compile(r"[+-]?\d+")
_NUM = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_TRUE, _FALSE = {"true", "yes", "1"}, {"false", "no", "0"}
_MISS = object()


def _types(schema: dict) -> list[str]:
    """The JSON types a parameter takes, in the schema's order ("type" as a string or a list, anyOf/oneOf)."""
    if not isinstance(schema, dict):
        return []
    t = schema.get("type")
    out = [t] if isinstance(t, str) else [x for x in t if isinstance(x, str)] if isinstance(t, list) else []
    for key in ("anyOf", "oneOf"):
        for sub in schema.get(key) or []:
            out += [x for x in _types(sub) if x not in out]
    return out


def _items(schema: dict) -> dict:
    """The item schema of the parameter's array form (directly or inside anyOf/oneOf)."""
    if not isinstance(schema, dict):
        return {}
    if isinstance(schema.get("items"), dict):
        return schema["items"]
    for key in ("anyOf", "oneOf"):
        for sub in schema.get(key) or []:
            found = _items(sub)
            if found:
                return found
    return {}


def _is(value, t: str) -> bool:
    if t == "null":
        return value is None
    if t == "boolean":
        return isinstance(value, bool)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "string":
        return isinstance(value, str)
    if t == "array":
        return isinstance(value, list)
    if t == "object":
        return isinstance(value, dict)
    return False


def _convert(value, t: str, schema: dict):
    """`value` as type `t`, or _MISS when the conversion is not clean."""
    if isinstance(value, str):
        s = value.strip()
        if t == "integer":
            if _INT.fullmatch(s):
                return int(s)
            if _NUM.fullmatch(s) and float(s).is_integer():
                return int(float(s))
        elif t == "number":
            if _INT.fullmatch(s):
                return int(s)
            if _NUM.fullmatch(s):
                return float(s)
        elif t == "boolean":
            if s.lower() in _TRUE:
                return True
            if s.lower() in _FALSE:
                return False
        elif t in ("array", "object"):
            if s.startswith(("[", "{")):  # JSON of the wrong shape or broken JSON is never wrapped as a string
                try:
                    loaded = json.loads(s)
                except ValueError:
                    loaded = None
                return loaded if _is(loaded, t) else _MISS
            if t == "array" and _types(_items(schema)) == ["string"]:
                return [value]
    elif t == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return _MISS


def coerce(args: dict, schema: dict) -> tuple[dict, list[str]]:
    """The args with wrong-typed values fixed by the schema's properties, and one note per fix ("start: '5' -> 5").
    Values already of an allowed type, unknown keys and anything not cleanly convertible are left unchanged."""
    if not isinstance(args, dict) or not isinstance(schema, dict):
        return args, []
    props = schema.get("properties") or {}
    fixed, notes = dict(args), []
    for key, value in args.items():
        spec = props.get(key)
        types = _types(spec)
        if not types or any(_is(value, t) for t in types):
            continue
        for t in types:
            new = _convert(value, t, spec)
            if new is not _MISS:
                fixed[key] = new
                notes.append(f"{key}: {value!r} -> {new!r}")
                break
    return (fixed, notes) if notes else (args, [])
