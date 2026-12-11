"""Petit arbre HTML construit avec html.parser (bibliothèque standard), assez pour lire les pages les3vallees.com."""
from __future__ import annotations

from html.parser import HTMLParser

VIDES = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Noeud:
    __slots__ = ("balise", "attrs", "enfants", "parent")

    def __init__(self, balise: str, attrs: dict, parent: "Noeud | None" = None):
        self.balise, self.attrs, self.enfants, self.parent = balise, attrs, [], parent

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def texte(self) -> str:
        morceaux: list[str] = []

        def rec(n):
            for e in n.enfants:
                if isinstance(e, str):
                    morceaux.append(e)
                elif e.balise not in ("script", "style"):
                    rec(e)
        rec(self)
        return " ".join("".join(morceaux).replace("\xa0", " ").replace("﻿", "").split())

    def trouver(self, balise: str | None = None, classe: str | None = None):
        """Tous les descendants correspondants, dans l'ordre du document."""
        trouves: list[Noeud] = []

        def rec(n):
            for e in n.enfants:
                if isinstance(e, str):
                    continue
                if (balise is None or e.balise == balise) and (classe is None or classe in e.classes):
                    trouves.append(e)
                rec(e)
        rec(self)
        return trouves

    def premier(self, balise: str | None = None, classe: str | None = None):
        t = self.trouver(balise, classe)
        return t[0] if t else None


class _Constructeur(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.racine = Noeud("#racine", {})
        self.courant = self.racine

    def handle_starttag(self, tag, attrs):
        n = Noeud(tag, {k: v or "" for k, v in attrs}, self.courant)
        self.courant.enfants.append(n)
        if tag not in VIDES:
            self.courant = n

    def handle_startendtag(self, tag, attrs):
        self.courant.enfants.append(Noeud(tag, {k: v or "" for k, v in attrs}, self.courant))

    def handle_endtag(self, tag):
        n = self.courant
        while n is not self.racine and n.balise != tag:
            n = n.parent
        if n is not self.racine:
            self.courant = n.parent

    def handle_data(self, data):
        self.courant.enfants.append(data)


def analyser(html: str) -> Noeud:
    c = _Constructeur()
    c.feed(html)
    c.close()
    return c.racine
