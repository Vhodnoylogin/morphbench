from __future__ import annotations

from dataclasses import dataclass

from ..common.i18n import t


@dataclass(frozen=True)
class MorphPreset:
    source: object
    sliders: object

    def matches(self, active):
        """Compare two dicts, never hashes against whole sources or slider rows."""
        if not active or not isinstance(self.source, dict) or self.source.keys() != active.keys():
            return 0, 0
        return (int(self.source["nifSha256"] == active["nifSha256"]),
                int(self.source["triSha256"] == active["triSha256"]))

    def values(self):
        """Validate rows exactly as the original restore path and return a dict."""
        if not isinstance(self.sliders, list):
            raise ValueError(t("workspace.invalid", field="sliders"))
        values = {}
        for row in self.sliders:
            if (not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], str)
                    or row[0] in values or type(row[1]) not in (int, float)):
                raise ValueError(t("workspace.invalid", field="sliders"))
            values[row[0]] = row[1]
        return values
