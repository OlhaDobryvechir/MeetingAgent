"""Match a comment against the rules table.

A rule matches when:
  * none of its excluded words/phrases occur in the comment, and
  * its included words/phrases occur: at least one ('any') or every one ('all').
    A rule with no included words matches every comment that passes the exclusions (catch-all).
Terms are separated by commas, semicolons or new lines; matching is case-insensitive and on
whole words. '*' is a wildcard for the rest of a word: 'pric*' matches 'price' and 'pricing'.
Rules are checked in table order; the first match wins.
"""
import re
from functools import lru_cache

_SPLIT = re.compile(r"[,;\n]+")


def parse_terms(text: str) -> list[str]:
    return [t.strip() for t in _SPLIT.split(text or "") if t.strip()]


@lru_cache(maxsize=2048)
def _term_regex(term: str) -> re.Pattern:
    pattern = re.escape(term.casefold())
    pattern = pattern.replace(r"\*", r"\w*")
    pattern = re.sub(r"(\\ |\s)+", r"\\s+", pattern)  # any whitespace between words of a phrase
    return re.compile(rf"(?<!\w){pattern}(?!\w)", re.IGNORECASE)


def _contains(text: str, term: str) -> bool:
    return bool(_term_regex(term).search(text))


def rule_matches(rule: dict, comment: str) -> bool:
    text = (comment or "").casefold()
    if any(_contains(text, t) for t in parse_terms(rule.get("exclude_words", ""))):
        return False
    included = parse_terms(rule.get("include_words", ""))
    if not included:
        return True
    hits = (_contains(text, t) for t in included)
    return all(hits) if rule.get("include_mode") == "all" else any(hits)


def find_rule(rules: list[dict], comment: str) -> dict | None:
    for rule in rules:
        if rule.get("enabled", 1) and rule_matches(rule, comment):
            return rule
    return None
