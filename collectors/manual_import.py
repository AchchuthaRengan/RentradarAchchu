"""Generic manual import collector for copied rental leads."""

from __future__ import annotations

import re
from pathlib import Path

from collectors.base import Collector, CollectorConfig, successful_result
from core.dedupe import attach_external_key
from core.models import CollectorResult, ListingCandidate
from core.normalizer import normalize_whitespace


POST_START = "---POST---"
POST_END = "---END---"


class ManualImportCollector(Collector):
    source_name = "manual_import"
    default_path = Path("imports/manual_posts.txt")

    def collect(self) -> CollectorResult:
        path = Path(self.config.path or self.default_path)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        candidates, errors = parse_manual_posts(
            text,
            source_name=self.source_name,
            source_label="Generic Manual Import",
        )
        result = successful_result(self.source_name, candidates)
        result.errors.extend(errors)
        return result


def parse_manual_posts(
    content: str,
    *,
    source_name: str = "manual_import",
    source_label: str = "Generic Manual Import",
) -> tuple[list[ListingCandidate], list[str]]:
    candidates: list[ListingCandidate] = []
    errors: list[str] = []
    for index, block in enumerate(_post_blocks(content), 1):
        try:
            candidate = _candidate_from_block(
                block,
                index=index,
                source_name=source_name,
                source_label=source_label,
            )
        except ValueError as exc:
            errors.append(f"Skipped post {index}: {exc}")
            continue
        candidates.append(attach_external_key(candidate))
    return candidates, errors


def _post_blocks(content: str) -> list[str]:
    blocks: list[str] = []
    pattern = re.compile(
        rf"^[ \t]*{re.escape(POST_START)}[ \t]*\r?\n"
        rf"(.*?)"
        rf"^[ \t]*{re.escape(POST_END)}[ \t]*$",
        re.IGNORECASE | re.DOTALL | re.MULTILINE,
    )
    for match in pattern.finditer(content or ""):
        block = match.group(1).strip()
        if block:
            blocks.append(block)
    return blocks


def _candidate_from_block(
    block: str,
    *,
    index: int,
    source_name: str,
    source_label: str,
) -> ListingCandidate:
    source_url = _field_value(block, "source_url")
    text = _text_value(block)
    if not text:
        raise ValueError("missing text")

    raw_text = normalize_whitespace(text)
    candidate = ListingCandidate(
        source=source_name,
        source_url=source_url,
        raw_text=raw_text,
        description=raw_text,
        raw_payload={
            "source_label": source_label,
            "manual_import_index": index,
            "raw_post_text": block,
        },
    )
    return candidate


def _field_value(block: str, field_name: str) -> str | None:
    pattern = re.compile(
        rf"^[ \t]*{re.escape(field_name)}[ \t]*:[ \t]*([^\r\n]*)$",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(block)
    if not match:
        return None
    value = match.group(1).strip()
    return value or None


def _text_value(block: str) -> str | None:
    match = re.search(r"^\s*text\s*:\s*(.*)$", block, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    if match:
        text = match.group(1)
        text = re.split(r"^\s*[a-z_]+\s*:", text, maxsplit=1, flags=re.IGNORECASE | re.MULTILINE)[0]
        return normalize_whitespace(text)

    lines = [
        line
        for line in block.splitlines()
        if not re.match(r"^\s*[a-z_]+\s*:", line, re.IGNORECASE)
    ]
    return normalize_whitespace("\n".join(lines))
