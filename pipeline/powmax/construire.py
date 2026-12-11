"""Reconstruit tout ce qui ne change pas d'un jour à l'autre : terrain, faces, itinéraires. Quelques minutes.

    uv run python -m powmax.construire
"""
from __future__ import annotations


def main() -> None:
    from .terrain import construire as terrain
    terrain()
    from .itineraires import construire as itineraires
    itineraires()


if __name__ == "__main__":
    main()
