"""Match senators between cdep.ro (idm) and senat.ro (GUID) by name.

There is no shared id between the two sites, so matching is by normalized
name (diacritics stripped, uppercased, hyphens as spaces, tokens sorted —
name order differs: cdep "Bolojan Ilie-Gavril" vs senat.ro "BOLOJAN Ilie").

Two passes:
  1. exact normalized match (133/134 as of 2026-09),
  2. unique token-subset match for name variants (senat.ro drops Bolojan's
     middle name: {BOLOJAN, ILIE} ⊆ {BOLOJAN, ILIE, GAVRIL}).
Anything still unmatched or ambiguous raises — the build must fail rather
than publish a wrong join.
"""

from __future__ import annotations

import logging
import re
import unicodedata

log = logging.getLogger("demnitari.mapping")


def _norm_tokens(name: str) -> frozenset[str]:
    n = unicodedata.normalize("NFKD", name)
    n = "".join(c for c in n if not unicodedata.combining(c))
    return frozenset(t for t in re.split(r"[\s-]+", n.upper()) if t)


def map_senators(cdep_list: list[dict], senat_list: list[dict]) -> dict[int, str]:
    """-> {idm (cdep.ro): guid (senat.ro)}; raises ValueError if not 1:1."""
    senat = {s["guid"]: _norm_tokens(s["nume"]) for s in senat_list}
    remaining = dict(senat)
    mapping: dict[int, str] = {}
    unmapped: list[dict] = []

    members = [s for c in cdep_list for s in c["deputati"]]
    for m in members:
        tokens = _norm_tokens(m["nume_complet"])
        exact = [g for g, t in remaining.items() if t == tokens]
        if len(exact) == 1:
            mapping[m["idm"]] = exact[0]
            del remaining[exact[0]]
        else:
            unmapped.append(m)

    for m in unmapped:
        tokens = _norm_tokens(m["nume_complet"])
        candidates = [g for g, t in remaining.items() if t <= tokens or tokens <= t]
        if len(candidates) != 1:
            raise ValueError(
                f"unmapped or ambiguous senator: {m['nume_complet']!r} "
                f"(candidates: {len(candidates)})"
            )
        mapping[m["idm"]] = candidates[0]
        del remaining[candidates[0]]

    if remaining:
        # senat.ro has senators that are not in the cdep list (incomplete cdep
        # list) — that is validation, not build: we log; validate/MIN_SENATORS
        # stops a list that is too small
        log.warning("%d senat.ro senators unmapped: %s", len(remaining), list(remaining)[:3])
    return mapping
