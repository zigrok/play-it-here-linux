"""Small, dependency-free KeyValues (VDF) reader and targeted text editor.

Steam stores most of its configuration in Valve's KeyValues format.  This
module intentionally does two different jobs:

* :func:`parse` turns a VDF document into nested dictionaries.  It is used for
  read-only discovery (libraries, manifests, current settings).
* Targeted helpers such as :func:`set_compat_tool` edit one block in place
  without reformatting the rest of a user's config file.  Rewriting the whole
  file would work, but it would also produce a huge, hard-to-review diff every
  time we change one setting.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Sequence, Tuple, Union

VDFValue = Union[str, "VDFDict"]
VDFDict = Dict[str, VDFValue]

# Where Steam stores per-app compatibility-tool mappings.
GLOBAL_COMPAT_PARENT = ("InstallConfigStore", "Software", "Valve", "Steam")
USER_COMPAT_PARENT = ("UserLocalConfigStore",)
# Current Steam clients store per-app LaunchOptions under this path.
LOCAL_LAUNCH_PARENT = ("UserLocalConfigStore", "Software", "Valve", "Steam")


class VDFError(ValueError):
    """Raised when a KeyValues document cannot be parsed or edited."""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _tokenize(text: str) -> Iterator[str]:
    """Yield VDF tokens, accepting quoted and unquoted strings.

    Quoted strings support the common backslash escapes.  Line and block
    comments are skipped.  Braces are yielded as single-character tokens.
    """

    i = 0
    n = len(text)
    while i < n:
        char = text[i]
        if char in " \t\r\n\ufeff":
            i += 1
            continue
        if text.startswith("//", i):
            newline = text.find("\n", i)
            i = n if newline == -1 else newline + 1
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end == -1:
                raise VDFError("unterminated block comment")
            i = end + 2
            continue
        if char in "{}":
            yield char
            i += 1
            continue
        if char == '"':
            i += 1
            out: List[str] = []
            while i < n:
                current = text[i]
                if current == '"':
                    i += 1
                    break
                if current == "\\" and i + 1 < n:
                    escaped = text[i + 1]
                    out.append(
                        {
                            "n": "\n",
                            "t": "\t",
                            "r": "\r",
                            "\\": "\\",
                            '"': '"',
                        }.get(escaped, escaped)
                    )
                    i += 2
                    continue
                out.append(current)
                i += 1
            else:
                raise VDFError("unterminated quoted string")
            yield "".join(out)
            continue

        # Unquoted token.
        start = i
        while i < n and text[i] not in " \t\r\n{}":
            if text.startswith("//", i):
                break
            i += 1
        yield text[start:i]


def parse(text: str) -> VDFDict:
    """Parse a KeyValues document into a nested dictionary."""

    tokens = list(_tokenize(text))
    position = 0

    def parse_object(is_root: bool = False) -> VDFDict:
        nonlocal position
        result: VDFDict = {}
        while position < len(tokens):
            token = tokens[position]
            if token == "}":
                position += 1
                if is_root:
                    raise VDFError("unexpected '}' at document root")
                return result
            if token == "{":
                raise VDFError(f"unexpected '{{' at token {position}")
            key = token
            position += 1
            if position >= len(tokens):
                raise VDFError(f"missing value for key {key!r}")
            value = tokens[position]
            position += 1
            if value == "{":
                value = parse_object()
            elif value == "}":
                raise VDFError(f"missing value for key {key!r}")
            result[key] = value
        if not is_root:
            raise VDFError("unexpected end of document")
        return result

    return parse_object(is_root=True)


def loads(text: str) -> VDFDict:
    """Alias for :func:`parse`."""

    return parse(text)


def load(path: str) -> VDFDict:
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return parse(handle.read())


# ---------------------------------------------------------------------------
# Text editing primitives
# ---------------------------------------------------------------------------


def _line_start(text: str, index: int) -> int:
    return text.rfind("\n", 0, index) + 1


def _indent_of_line(text: str, index: int) -> str:
    start = _line_start(text, index)
    match = re.match(r"[ \t]*", text[start:])
    return match.group(0) if match else ""


def matching_brace(text: str, open_index: int) -> int:
    """Return the index of the ``}`` matching ``text[open_index] == '{'``."""

    if open_index >= len(text) or text[open_index] != "{":
        raise VDFError("matching_brace must start at an opening brace")
    depth = 0
    i = open_index
    n = len(text)
    while i < n:
        char = text[i]
        if char == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    break
                i += 1
        elif text.startswith("//", i):
            newline = text.find("\n", i)
            i = n if newline == -1 else newline
            continue
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise VDFError("unbalanced braces")


def find_key_block(text: str, key: str, start: int = 0, end: Optional[int] = None) -> Optional[Tuple[int, int, int]]:
    """Find ``"key" { ... }`` and return ``(key_index, open_index, close_index)``.

    The search is intentionally shallow-aware: the first matching key at any
    depth in the requested range wins.  Callers that need a precise block pass
    the range of the parent block.
    """

    if end is None:
        end = len(text)
    pattern = re.compile(r'"' + re.escape(key) + r'"\s*\{')
    match = pattern.search(text, start, end)
    if not match:
        return None
    open_index = text.find("{", match.start(), match.end())
    close_index = matching_brace(text, open_index)
    return match.start(), open_index, close_index


def _find_child_app_block(text: str, appid: str, start: int, end: int) -> Optional[Tuple[int, int, int]]:
    for child_key, key_start, child_open, child_close in _direct_children(text, start, end):
        if child_key == str(appid):
            return key_start, child_open, child_close
    return None


def _format_block(indent: str, appid: str, values: Dict[str, str], indent_unit: str = "\t") -> str:
    lines = [f'{indent}"{appid}"', f"{indent}{{"]
    for key, value in values.items():
        lines.append(f'{indent}{indent_unit}"{key}"\t\t"{_escape(value)}"')
    lines.append(f"{indent}}}")
    return "\n".join(lines)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _replace_range(text: str, start: int, end: int, replacement: str) -> str:
    return text[:start] + replacement + text[end:]


def _skip_ws_comments(text: str, index: int, end: int) -> int:
    while index < end:
        if text[index] in " \t\r\n":
            index += 1
            continue
        if text.startswith("//", index):
            newline = text.find("\n", index, end)
            index = end if newline == -1 else newline + 1
            continue
        if text.startswith("/*", index):
            close = text.find("*/", index + 2, end)
            if close == -1:
                return end
            index = close + 2
            continue
        break
    return index


def _skip_value(text: str, index: int, end: int) -> int:
    """Skip a scalar value (quoted or bare), returning the next index."""

    if index >= end:
        return index
    if text[index] == '"':
        index += 1
        while index < end:
            if text[index] == "\\":
                index += 2
                continue
            if text[index] == '"':
                return index + 1
            index += 1
        return end
    while index < end and text[index] not in " \t\r\n{}":
        index += 1
    return index


def _direct_children(text: str, open_index: int, close_index: int):
    """Yield ``(key, key_start, open, close)`` for direct children only."""

    index = open_index + 1
    while index < close_index:
        index = _skip_ws_comments(text, index, close_index)
        if index >= close_index or text[index] == "}":
            break
        key_start = index
        if text[index] == '"':
            value_end = _skip_value(text, index, close_index)
            key = text[index + 1 : value_end - 1]
            index = value_end
        else:
            tokens = re.match(r"[^ \t\r\n{}]+", text[index:close_index])
            if not tokens:
                break
            key = tokens.group(0)
            index += len(key)
        index = _skip_ws_comments(text, index, close_index)
        if index < close_index and text[index] == "{":
            child_open = index
            child_close = matching_brace(text, child_open)
            yield key, key_start, child_open, child_close
            index = child_close + 1
        else:
            index = _skip_value(text, index, close_index)


def _find_direct_child(text: str, parent: Tuple[int, int, int], key: str) -> Optional[Tuple[int, int, int]]:
    for child_key, key_start, child_open, child_close in _direct_children(text, parent[1], parent[2]):
        if child_key == key:
            return key_start, child_open, child_close
    return None


def _find_direct_child_ci(text: str, parent: Tuple[int, int, int], key: str) -> Optional[Tuple[int, int, int]]:
    lowered = key.casefold()
    for child_key, key_start, child_open, child_close in _direct_children(text, parent[1], parent[2]):
        if child_key.casefold() == lowered:
            return key_start, child_open, child_close
    return None


def _root_block(text: str) -> Optional[Tuple[int, int, int]]:
    """Return the optional ``"UserLocalConfigStore"`` wrapper block."""

    return find_key_block(text, "UserLocalConfigStore")


def _find_path_block(text: str, keys: Sequence[str]) -> Optional[Tuple[int, int, int]]:
    """Navigate nested KeyValues blocks by direct-child key names."""

    current: Optional[Tuple[int, int, int]] = None
    for index, key in enumerate(keys):
        if index == 0:
            current = find_key_block(text, key)
            if current is None:
                # Tolerate a lowercase wrapper key.
                pattern = re.compile(r'"' + re.escape(key) + r'"\s*\{', re.IGNORECASE)
                match = pattern.search(text)
                if match:
                    open_index = text.find("{", match.start(), match.end())
                    current = match.start(), open_index, matching_brace(text, open_index)
        elif current is not None:
            current = _find_direct_child(text, current, key)
            if current is None:
                # Retry case-insensitively using the parent, not the missing child.
                parent = _find_path_block(text, keys[:index])
                if parent is not None:
                    current = _find_direct_child_ci(text, parent, key)
        if current is None:
            return None
    return current


def _mapping_block(
    text: str, parent_keys: Optional[Sequence[str]] = None
) -> Optional[Tuple[int, int, int]]:
    if parent_keys:
        parent = _find_path_block(text, parent_keys)
        if parent is not None:
            found = _find_direct_child(text, parent, "CompatToolMapping")
            if found is not None:
                return found
        return None
    root = _root_block(text)
    if root is not None:
        found = _find_direct_child(text, root, "CompatToolMapping")
        if found is not None:
            return found
    return find_key_block(text, "CompatToolMapping")


def _apps_block(
    text: str, parent_keys: Optional[Sequence[str]] = None
) -> Optional[Tuple[int, int, int]]:
    if parent_keys:
        parent = _find_path_block(text, parent_keys)
        if parent is None:
            return None
        return _find_direct_child(text, parent, "apps")
    root = _root_block(text)
    if root is not None:
        # If UserLocalConfigStore exists, only its direct "apps" child is the
        # legacy/top-level location.  Falling back to find_key_block() would
        # incorrectly select the nested Software/Valve/Steam/apps block.
        return _find_direct_child(text, root, "apps")
    return find_key_block(text, "apps")


def _ensure_trailing_newline(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def set_compat_tool(
    path: str,
    appid: Union[int, str],
    tool_name: str,
    priority: int = 250,
    parent_keys: Optional[Sequence[str]] = None,
) -> bool:
    """Set the Steam Play compatibility tool for ``appid``.

    ``parent_keys`` selects the document-specific location of the mapping.  For
    Steam's global ``config.vdf`` that is
    ``InstallConfigStore/Software/Valve/Steam``.  When omitted, the mapping is
    placed at the top level or under ``UserLocalConfigStore`` (the layout used
    by older Steam builds and by ``localconfig.vdf``).

    Returns ``True`` when the file changed.  The rest of the file is preserved
    byte-for-byte outside the edited block.
    """

    appid = str(appid)
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()

    changed = False
    mapping = _mapping_block(text, parent_keys)
    if mapping is None:
        parent = _find_path_block(text, parent_keys) if parent_keys else None
        if parent_keys and parent is None:
            raise VDFError(f"{path} has no '{'/'.join(parent_keys)}' block")
        if parent is not None:
            indent = _indent_of_line(text, parent[1]) + "\t"
            insert_at = _line_start(text, parent[2])
        else:
            # Insert a top-level CompatToolMapping before the document's final }.
            close = text.rstrip().rfind("}")
            if close == -1:
                raise VDFError(f"{path} does not look like a VDF document")
            indent = _indent_of_line(text, close) + "\t"
            insert_at = _line_start(text, close)
        block = (
            f'{indent}"CompatToolMapping"\n'
            f"{indent}{{\n"
            + _format_block(indent + "\t", appid, {"name": tool_name, "config": "", "Priority": str(priority)})
            + f"\n{indent}}}\n"
        )
        text = _replace_range(text, insert_at, insert_at, block)
        changed = True
    else:
        _, mapping_open, mapping_close = mapping
        existing = _find_child_app_block(text, appid, mapping_open, mapping_close)
        inner_indent = _indent_of_line(text, mapping_open) + "\t"
        block = _format_block(
            inner_indent,
            appid,
            {"name": tool_name, "config": "", "Priority": str(priority)},
        )
        if existing is None:
            insert_at = _line_start(text, mapping_close)
            # Keep a newline before the closing brace of the mapping block.
            if insert_at > 0 and not text[:insert_at].endswith("\n"):
                block = "\n" + block
            text = _replace_range(text, insert_at, insert_at, block + "\n")
            changed = True
        else:
            start, _, end = existing
            end_of_line = text.find("\n", end)
            end_of_line = len(text) if end_of_line == -1 else end_of_line
            text = _replace_range(text, start, end_of_line, block)
            changed = True

    if changed:
        _atomic_write(path, text)
    return changed


def remove_compat_tool(
    path: str, appid: Union[int, str], parent_keys: Optional[Sequence[str]] = None
) -> bool:
    """Remove a per-app compatibility-tool override, if present."""

    appid = str(appid)
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    mapping = _mapping_block(text, parent_keys)
    if mapping is None:
        return False
    _, mapping_open, mapping_close = mapping
    existing = _find_child_app_block(text, appid, mapping_open, mapping_close)
    if existing is None:
        return False
    start, _, end = existing
    # Consume the indentation on its own line and the trailing newline.
    line_start = _line_start(text, start)
    end_of_line = text.find("\n", end)
    end_of_line = len(text) if end_of_line == -1 else end_of_line + 1
    text = _replace_range(text, line_start, end_of_line, "")

    # If that was the only override, remove the now-empty CompatToolMapping.
    mapping = _mapping_block(text, parent_keys)
    if mapping is not None:
        mapping_start, mapping_open, mapping_close = mapping
        if not text[mapping_open + 1 : mapping_close].strip():
            line_start = _line_start(text, mapping_start)
            end_of_line = text.find("\n", mapping_close)
            end_of_line = len(text) if end_of_line == -1 else end_of_line + 1
            text = _replace_range(text, line_start, end_of_line, "")

    _atomic_write(path, text)
    return True


def get_compat_tool(text: str, appid: Union[int, str]) -> Optional[Dict[str, str]]:
    """Return the configured compat-tool mapping for ``appid``, if any."""

    try:
        document = parse(text)
    except VDFError:
        return None
    for mapping in _find_dicts_by_key(document, "CompatToolMapping"):
        entry = mapping.get(str(appid))
        if isinstance(entry, dict):
            return {str(key): str(value) for key, value in entry.items() if not isinstance(value, dict)}
    return None


def _find_dicts_by_key(value: VDFValue, key: str):
    """Yield every nested dictionary stored under ``key``."""

    if not isinstance(value, dict):
        return
    for child_key, child in value.items():
        if child_key == key and isinstance(child, dict):
            yield child
        yield from _find_dicts_by_key(child, key)


def set_launch_options(path: str, appid: Union[int, str], options: str) -> bool:
    """Set per-app LaunchOptions, preserving the rest of the config.

    Current Steam clients put LaunchOptions in the nested
    ``UserLocalConfigStore -> Software -> Valve -> Steam -> apps`` block.  Older
    layouts used the top-level ``apps`` block, so write the nested location when
    available and remove the stale top-level entry.
    """

    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    parent = _find_path_block(text, LOCAL_LAUNCH_PARENT)
    nested_apps = _find_direct_child(text, parent, "apps") if parent is not None else None
    if nested_apps is not None:
        changed = set_app_value(path, appid, "LaunchOptions", options, parent_keys=LOCAL_LAUNCH_PARENT)
        # Migrate a legacy top-level entry away.
        remove_app_value(path, appid, "LaunchOptions")
        return changed
    return set_app_value(path, appid, "LaunchOptions", options)


def remove_launch_options(path: str, appid: Union[int, str]) -> bool:
    """Remove per-app LaunchOptions from both current and legacy locations."""

    changed = remove_app_value(path, appid, "LaunchOptions", parent_keys=LOCAL_LAUNCH_PARENT)
    changed = remove_app_value(path, appid, "LaunchOptions") or changed
    return changed


def get_launch_options(text: str, appid: Union[int, str]) -> Optional[str]:
    value = get_app_value(text, appid, "LaunchOptions", parent_keys=LOCAL_LAUNCH_PARENT)
    if value is not None:
        return value
    return get_app_value(text, appid, "LaunchOptions")


def get_app_value(
    text: str,
    appid: Union[int, str],
    key: str,
    parent_keys: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """Read a per-app value from Steam's localconfig.vdf."""

    try:
        document = parse(text)
    except VDFError:
        return None
    if parent_keys:
        node: VDFValue = document
        for part in parent_keys:
            if not isinstance(node, dict):
                return None
            node = node.get(part)  # type: ignore[assignment]
        if not isinstance(node, dict):
            return None
        apps = node.get("apps")
        if not isinstance(apps, dict):
            return None
        app = apps.get(str(appid))
        if not isinstance(app, dict):
            return None
        value = app.get(key)
        return str(value) if value is not None else None
    for apps in _find_dicts_by_key(document, "apps"):
        app = apps.get(str(appid))
        if not isinstance(app, dict):
            continue
        value = app.get(key)
        if value is not None:
            return str(value)
    return None


def set_app_value(
    path: str,
    appid: Union[int, str],
    key: str,
    value: str,
    parent_keys: Optional[Sequence[str]] = None,
) -> bool:
    """Set one per-app value in localconfig.vdf, preserving the rest."""

    appid = str(appid)
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()

    apps = _apps_block(text, parent_keys)
    if apps is None:
        where = "/".join(parent_keys) if parent_keys else "top-level"
        raise VDFError(f"{path} has no 'apps' block under {where}")
    _, apps_open, apps_close = apps
    app_block = _find_child_app_block(text, appid, apps_open, apps_close)
    if app_block is None:
        indent = _indent_of_line(text, apps_open) + "\t"
        block = _format_block(indent, appid, {key: value})
        insert_at = _line_start(text, apps_close)
        text = _replace_range(text, insert_at, insert_at, block + "\n")
        _atomic_write(path, text)
        return True

    start, open_index, close_index = app_block
    value_pattern = re.compile(r'([ \t]*)"' + re.escape(key) + r'"[ \t]*"(?:[^"\\\n]|\\.)*"')
    value_match = value_pattern.search(text, open_index, close_index)
    if value_match:
        replacement = f'{value_match.group(1)}"{key}"\t\t"{_escape(value)}"'
        text = _replace_range(text, value_match.start(), value_match.end(), replacement)
    else:
        indent = _indent_of_line(text, open_index) + "\t"
        line = f'{indent}"{key}"\t\t"{_escape(value)}"\n'
        insert_at = _line_start(text, close_index)
        text = _replace_range(text, insert_at, insert_at, line)
    _atomic_write(path, text)
    return True


def remove_app_value(
    path: str,
    appid: Union[int, str],
    key: str,
    parent_keys: Optional[Sequence[str]] = None,
) -> bool:
    """Remove one per-app value from localconfig.vdf, if present."""

    appid = str(appid)
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    apps = _apps_block(text, parent_keys)
    if apps is None:
        return False
    _, apps_open, apps_close = apps
    app_block = _find_child_app_block(text, appid, apps_open, apps_close)
    if app_block is None:
        return False
    start, open_index, close_index = app_block
    value_pattern = re.compile(r'[ \t]*"' + re.escape(key) + r'"[ \t]*"(?:[^"\\\n]|\\.)*"\r?\n?')
    match = value_pattern.search(text, open_index, close_index)
    if not match:
        return False
    text = _replace_range(text, match.start(), match.end(), "")
    # If this app entry existed only for the removed value, prune it.
    new_close = matching_brace(text, open_index)
    if not text[open_index + 1 : new_close].strip():
        line_start = _line_start(text, start)
        end_of_line = text.find("\n", new_close)
        end_of_line = len(text) if end_of_line == -1 else end_of_line + 1
        text = _replace_range(text, line_start, end_of_line, "")
    _atomic_write(path, text)
    return True


def set_scalar_values(path: str, values: Dict[str, str]) -> bool:
    """Set simple ``"key" "value"`` pairs, preserving the rest of the file."""

    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        text = handle.read()
    changed = False
    for key, value in values.items():
        pattern = re.compile(r'([ \t]*)"' + re.escape(key) + r'"[ \t]*"[^"\n]*"')
        replacement = rf'\g<1>"{key}"\t\t"{_escape(value)}"'
        updated, count = pattern.subn(replacement, text)
        if count:
            text = updated
            changed = True
    if changed:
        _atomic_write(path, text)
    return changed


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def _atomic_write(path: str, text: str) -> None:
    import os
    import tempfile

    directory = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix=".steampatch-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temporary, os.stat(path).st_mode & 0o7777)
        except OSError:
            pass
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def dump(value: VDFValue, indent: int = 0) -> str:
    """Serialize a parsed value (mostly useful for debugging/tests)."""

    if not isinstance(value, dict):
        return json.dumps(value)
    lines = ["{"]
    for key, child in value.items():
        if isinstance(child, dict):
            lines.append("\t" * (indent + 1) + json.dumps(key))
            lines.append("\t" * (indent + 1) + dump(child, indent + 1))
        else:
            lines.append("\t" * (indent + 1) + f"{json.dumps(key)}\t\t{json.dumps(child)}")
    lines.append("\t" * indent + "}")
    return "\n".join(lines)


@dataclass(frozen=True)
class CompatTool:
    name: str
    config: str = ""
    priority: int = 250
