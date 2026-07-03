"""Facebook manual import collector.

This collector only parses user-copied post text. It does not log in,
scrape Facebook, automate Marketplace, or access private groups.
"""

from __future__ import annotations

from pathlib import Path

from collectors.base import Collector
from collectors.manual_import import parse_manual_posts
from core.models import CollectorResult
from collectors.base import successful_result


class FacebookManualCollector(Collector):
    source_name = "facebook_manual"
    default_path = Path("imports/facebook_posts.txt")

    def collect(self) -> CollectorResult:
        path = Path(self.config.path or self.default_path)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        candidates, errors = parse_manual_posts(
            text,
            source_name=self.source_name,
            source_label="Facebook Manual Import",
        )
        result = successful_result(self.source_name, candidates)
        result.errors.extend(errors)
        return result
