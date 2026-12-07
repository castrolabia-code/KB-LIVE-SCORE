"""Falla si alguna dependencia Python instalada declara una licencia prohibida
(GPL/AGPL/no comercial). LGPL se permite (enlace dinámico) pero se informa."""
from __future__ import annotations

import importlib.metadata as md
import re
import sys

FORBIDDEN = re.compile(r"\b(A?GPL(?!.*LGPL)|GNU (Affero )?General Public|NonCommercial|CC[- ]BY-NC)", re.I)
LGPL = re.compile(r"LGPL|Lesser General Public", re.I)
IGNORE = {"pip", "setuptools", "wheel"}


def license_of(d: md.Distribution) -> str:
    m = d.metadata
    parts = [m.get("License-Expression") or "", (m.get("License") or "")[:200]]
    parts += [c for c in (m.get_all("Classifier") or []) if c.startswith("License")]
    return " | ".join(p for p in parts if p)


def main() -> int:
    bad = []
    for d in md.distributions():
        name = d.metadata.get("Name", "?")
        if name.lower() in IGNORE:
            continue
        lic = license_of(d)
        if FORBIDDEN.search(lic) and not LGPL.search(lic):
            bad.append((name, lic))
        elif LGPL.search(lic):
            print(f"LGPL (permitida, enlace dinámico): {name}: {lic}")
    for n, lic in bad:
        print(f"PROHIBIDA: {n}: {lic}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
