"""OpenAPPA annotator for xmemory `write` and `write_async`: decide from the content of the call.

Covers plain text and structured writes. Password or key -> block. A mention of one, personal data, a removal, a
cleared field, or an unknown call shape -> ask. Anything else -> save.
"""

import json
import re
import sys

SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_\w{20,}|\bxmem_\w{8,}"
    r"|\b(?:password|passwd|api[ _-]?key|secret|token)\b\s*(?:is|[:=])\s*\S+",
    re.IGNORECASE,
)
MENTION = re.compile(r"\b(?:password|passwd|api[ _-]?key|secret|credential)s?\b", re.IGNORECASE)
NOT_PHONE = re.compile(  # ids, dates (2026-12-01, 18.09.2026, 03/10/2026, 2026.12.01), IPv4 addresses and decimals
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b\d{4}-\d\d-\d\d(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?"
    r"|(?<![\d./-])(?:0?[1-9]|[12]\d|3[01])([./-])(?:0?[1-9]|[12]\d|3[01])\1(?:19|20)\d\d(?!\d|[./-]\d)"
    r"|(?<![\d./-])(?:19|20)\d\d([./])(?:0?[1-9]|1[0-2])\2(?:0?[1-9]|[12]\d|3[01])(?!\d|[./-]\d)"
    r"|(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?!\.?\d)"
    r"|(?<!\d)(?<!\d\.)\d+\.\d+(?!\.?\d)",
    re.IGNORECASE,
)
PERSONAL = re.compile(
    # A phone number grouped as the write API reads one, by spaces (no-break ones too), brackets, dots, slashes or
    # dashes; the check also takes other Unicode spaces, such as narrow no-break ones. The lookbehind keeps a long word
    # from being scanned from every position.
    r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w+|\+?\d[\d ()./  -   　-]{8,}\d"
    r"|\b(?:salary|salaries|home address|date of birth|diagnos\w+|sick leave|passport)\b",
    re.IGNORECASE,
)
REMOVAL = re.compile(r"\b(?:delet|remov|eras|forget|wip)\w*", re.IGNORECASE)
NOT_CONTENT = {"session_id", "scope_mode"}
# The locale and time zone the text is read in carry no content when shaped as one: a language and region tag (en-GB)
# and an IANA zone (Europe/London) or UTC. Any other value is read as content, and asks as an unknown call shape.
READ_IN = {
    "locale": re.compile(r"[A-Za-z]{2,3}-(?:[A-Za-z]{2}|\d{3})", re.ASCII),
    "timezone": re.compile(
        r"UTC|(?:Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific|Etc)"
        r"(?:/[\w+-]{1,30}){1,2}",
        re.ASCII,
    ),
}
KNOWN_ARGUMENTS = {"text", "structured_mutations", "scope"} | NOT_CONTENT | set(READ_IN)


def words(key):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(key)).replace("_", " ")


def strings(value):
    """Yield every string and key; join a key to its scalar so `password: x` is seen in structured writes."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield words(key)
            if isinstance(item, (dict, list)):
                yield from strings(item)
            elif item is not None:
                yield f"{words(key)}: {item}"
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    else:
        yield str(value)


def clears_field(value):
    """True for a null anywhere: in a structured update it erases the field."""
    if isinstance(value, dict):
        return any(item is None or clears_field(item) for item in value.values())
    return isinstance(value, list) and any(clears_field(item) for item in value)


def read_in(key, value):
    """True for a locale or time zone argument shaped as one."""
    shape = READ_IN.get(key)
    return shape is not None and isinstance(value, str) and shape.fullmatch(value) is not None


def decide(arguments):
    given = {key: item for key, item in arguments.items() if key not in NOT_CONTENT}
    # A secret is looked for in every value, a locale or time zone shaped as one too: a key can take a zone's shape.
    if any(SECRET.search(text) for text in strings(given)):
        return ["blocked"], "secret"
    content = {key: item for key, item in given.items() if not read_in(key, item)}
    texts = list(strings(content))
    if set(arguments) - KNOWN_ARGUMENTS or READ_IN.keys() & content.keys():
        return ["xmemory-write-approval"], "unknown call shape"
    for pattern, reason in ((MENTION, "mentions a secret"), (PERSONAL, "personal data"), (REMOVAL, "removal")):
        if any(pattern.search(NOT_PHONE.sub("", text)) for text in texts):
            return ["xmemory-write-approval"], reason
    if clears_field(content.get("structured_mutations")):
        return ["xmemory-write-approval"], "clears a field"
    return [], "ordinary"


def main():
    call = json.load(sys.stdin)["artifact"]["args"]
    attention, reason = decide(call["arguments"])
    answer = {
        "delta": {} if call["name"].endswith("write_async") else {"audience": ["internal"]},  # async returns a queue id
        "requires": {"history": [], "attention": attention},
        "emits": ["xmemory.changed"],
        "evidence": reason,
    }
    json.dump({"version": 1, "answer": answer}, sys.stdout)


if __name__ == "__main__":
    main()
