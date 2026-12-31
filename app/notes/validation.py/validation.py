"""Validation and normalization rules for notes and tags."""
import re

TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,29}$")
MAX_TAGS = 10


def valid_note(data, partial=False):
    if not partial or "title" in data:
        if not str(data.get("title", "")).strip():
            return "title is required"
    if "visibility" in data:
        if data["visibility"] not in ("team", "private"):
            return "visibility must be 'team' or 'private'"
    return None


def valid_tags(data):
    """Return (tags, error). Tags are normalized to lowercase so
    search is case-insensitive and duplicates collapse. Absent tags
    return (None, None) so updates can tell 'not provided' apart
    from 'provided as empty'."""
    if "tags" not in data:
        return None, None
    raw = data["tags"]
    if not isinstance(raw, list):
        return None, "tags must be a list of strings"
    tags = []
    for item in raw:
        tag = str(item).strip().lower()
        if not TAG_RE.match(tag):
            return None, f"invalid tag: {item!r}"
        if tag not in tags:
            tags.append(tag)
    if len(tags) > MAX_TAGS:
        return None, f"at most {MAX_TAGS} tags per note"
    return tags, None
