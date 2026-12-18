"""OpenAPPA annotator for xmemory `write` and `write_async`: decide from the content of the call.

Covers plain text and structured writes. Password or key -> block. A mention of one, personal data, a removal, a
cleared field, or an unknown call shape -> ask. Anything else -> save.
"""

import json
import re
import sys
from functools import partial

SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_\w{20,}|\bxmem_\w{8,}"
    r"|\b(?:password|passwd|api[ _-]?key|secret|token)\b\s*(?:is|[:=])\s*\S+",
    re.IGNORECASE,
)
MENTION = re.compile(r"\b(?:password|passwd|api[ _-]?key|secret|credential)s?\b", re.IGNORECASE)
# What a phone number is grouped by, as the write API reads one: spaces (no-break ones too), brackets, dots, slashes and
# dashes. The check also takes other Unicode spaces, such as narrow no-break ones.
GROUPING = r" ()./  -   　-"
PHONE = re.compile(r"\+?\d[\d" + GROUPING + r"]{8,}\d")
# A locale gives the write API a country to read a national number in, and beside a time zone alone a field's format,
# the schema's locale or a + can give one; some countries' numbers have as few as four digits, so on a call that names
# a locale or a time zone, a run of four digits or more, grouped or not, is read as a phone number (912345678 with
# pt-PT). Such a call asked whatever its content before the check knew these two arguments, so a number in it still
# asks; a bare year or a postcode in it asks too.
SHORT_PHONE = re.compile(r"\+?\d(?:[" + GROUPING + r"]*\d){3,}")
# Ids are set aside before a phone number is looked for, wherever they stand, and leave a break behind so the digits on
# their two sides stay apart (2 <id> 34567890 holds no phone number).
IDS = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.IGNORECASE)
# ISO dates, a real date with a time of day or not (2026-12-01, 2026-12-01T14:30, 2026-12-01 9:00:05+01:00), are set
# aside too, but only where they stand apart: a digit group joined to one by any run of grouping, before or after it,
# or a + right before it, makes it part of a phone number (0211-12-34 56, +2026-12-01).
ISO_DATES = re.compile(
    r"(?P<joined>\+|\d[" + GROUPING + r"]*)?"
    r"\b(?:19|20)\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
    r"(?:[T ]\d\d?:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?"
    r"(?![" + GROUPING + r"]*\d)",
    re.IGNORECASE,
)
# What is not a phone number when it alone fills the run of digits and grouping: a date written with dots or slashes,
# with a time or not (18.09.2026, 03/10/2026 9:00, 2026.12.01; dashes were a phone's grouping before, so 12-11-2034
# still asks), an IPv4 address or block (192.168.100.200, 10.0.0.0/16) or a decimal (12500000.50). A leading zero, as in
# 030.12345678 or 02.123.45.67, is a phone's, as is a + right before any of them. None holds ten digits in a row,
# which ask on their own.
# Two digits are tried before one, so a day that ends a year-first date is read whole (2026.12.15).
DAY = r"(?:3[01]|[12]\d|0?[1-9])"
OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
NOT_PHONE = re.compile(
    r"(?:" + DAY + r"([./])" + DAY + r"\1(?:19|20)\d\d|(?:19|20)\d\d([./])(?:0?[1-9]|1[0-2])\2" + DAY + r")"
    r"(?: \d\d?:\d\d(?::\d\d)?)?"
    r"|" + OCTET + r"(?:\." + OCTET + r"){3}(?:/(?:3[0-2]|[12]?\d))?"
    r"|(?:0|[1-9]\d{0,8})\.\d{1,9}"
)
PERSONAL = re.compile(  # the lookbehind keeps a long word from being scanned from every position
    r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w+"
    r"|\b(?:salary|salaries|home address|date of birth|diagnos\w+|sick leave|passport)\b",
    re.IGNORECASE,
)
REMOVAL = re.compile(r"\b(?:delet|remov|eras|forget|wip)\w*", re.IGNORECASE)
# A word is looked for in the text as it stands and again with ids and dashed dates, with a time or not, set aside, so a
# word joined to a date is read too (2026-12-01secret mentions a secret).
WORDS_ASIDE = re.compile(IDS.pattern + r"|\b\d{4}-\d\d-\d\d(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?", re.IGNORECASE)
NOT_CONTENT = {"session_id", "scope_mode"}
# The locale and time zone the text is read in are known arguments when shaped as one: a language and region tag
# (en-GB) and an IANA zone (Europe/London) or UTC. Any other value asks as an unknown call shape. Either way the value
# is read as content like every other, so a zone's shape carries no word past the checks (Europe/password asks).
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


def personal(text, phone_shape=PHONE):
    """An email address or a sensitive word in the text, or, once ids and ISO dates standing apart are set aside, a
    phone number: a run of digits and grouping of the given shape that no one date, IPv4 address or decimal fills
    alone (+44 20 7946.0958 is a phone number)."""
    if has_word(PERSONAL, text):
        return True
    text = ISO_DATES.sub(lambda found: found.group() if found.group("joined") else "", IDS.sub("\n", text))
    ends = {shape.start(): shape.end() for shape in NOT_PHONE.finditer(text)}
    return any(ends.get(phone.start(), -1) < phone.end() for phone in phone_shape.finditer(text))


def has_word(pattern, text):
    """True when the pattern finds a word in the text, or in it with ids and dashed dates set aside."""
    return pattern.search(text) is not None or pattern.search(WORDS_ASIDE.sub("", text)) is not None


def read_in(key, value):
    """True for a locale or time zone argument shaped as one."""
    shape = READ_IN.get(key)
    return shape is not None and isinstance(value, str) and shape.fullmatch(value) is not None


def decide(arguments):
    given = {key: item for key, item in arguments.items() if key not in NOT_CONTENT}
    # Every value is read as content, a locale or time zone shaped as one too: a key or a word can take a zone's shape.
    texts = list(strings(given))
    if any(SECRET.search(text) for text in texts):
        return ["blocked"], "secret"
    if set(arguments) - KNOWN_ARGUMENTS or any(not read_in(key, given[key]) for key in READ_IN.keys() & given.keys()):
        return ["xmemory-write-approval"], "unknown call shape"
    phone_shape = SHORT_PHONE if READ_IN.keys() & given.keys() else PHONE
    checks = (
        (partial(has_word, MENTION), "mentions a secret"),
        (partial(personal, phone_shape=phone_shape), "personal data"),
        (partial(has_word, REMOVAL), "removal"),
    )
    for check, reason in checks:
        if any(check(text) for text in texts):
            return ["xmemory-write-approval"], reason
    if clears_field(given.get("structured_mutations")):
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
