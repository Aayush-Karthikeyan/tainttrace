"""The view of Java source that a model may see: without comments and benchmark names."""

import re

CASE_NAME = "SourceCase"  # Shown to the model in place of a benchmark case ID.
CASE_ID = re.compile(r"\bBenchmarkTest[0-9]{5}\b")
_JAVA_TEXT = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:(?:\\.)|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


def blank_java_text(source: str, *, only_comments: bool = False) -> str:
    def replace(match: re.Match[str]) -> str:
        token = match[0]
        if only_comments and not token.startswith("/"):
            return token
        return "".join("\n" if char == "\n" else " " for char in token)

    return _JAVA_TEXT.sub(replace, source)


def anonymize_source(source: str) -> str:
    """Remove comments and benchmark identifiers while retaining original line numbers."""
    return CASE_ID.sub(CASE_NAME, blank_java_text(source, only_comments=True))
