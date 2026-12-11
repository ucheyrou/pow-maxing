"""Toponymie relue à la main : ce que les bases IGN ne disent pas, ou disent autrement que les skieurs."""
from __future__ import annotations

# Nom IGN → nom d'usage sur le domaine.
ALIAS = {
    "Croix des Verdons ou Dent de Burgin": "Croix des Verdons",
    "Sommet de la Saulire": "la Saulire",
    "Sommet de la Vizelle": "la Vizelle",
    "Mont du Vallon": "Mont Vallon",
    "Cime de Caron": "Cime Caron",
    "Roc des Trois Marches": "Roc des 3 Marches",
}
# Toponymes qui induiraient en erreur (homonymes lointains, détails sans usage).
ECARTES = {"Sommet des Lanches", "Rocher Guignot", "les Creux Noirs", "Massif de la Vanoise", "les Trois Vallées", "la Tour Penchée", "Boismint lieu-dit", "les Gendarmes"}
# (nom, genre, lon, lat)
AJOUTS: list[tuple[str, str, float, float]] = [
    ("Creux Noirs", "sommet", 6.6156, 45.3727),
    ("Col de Rosaël", "col", 6.5745, 45.2655),       # arrivée du télésiège de Rosaël
    ("Col de la Loze", "sommet", 6.6027, 45.4110),    # le haut du Dou des Lanches, connu sous le nom du col
    ("Boismint", "sommet", 6.5515, 45.2800),         # arrivée du télésiège de Boismint
]
# (lon, lat, lieu) : la face qui contient ce point est nommée d'après ce lieu. L'orientation, elle, vient toujours
# de la mesure : un nouveau MNT peut déplacer les contours sans fabriquer un nom faux.
IMPOSES: list[tuple[float, float, str]] = [
    (6.5380, 45.4001, "Roc de Fer"),
    (6.5452, 45.3980, "Roc de Fer"),
    (6.6305, 45.3643, "Crête de Chanrossa"),
    (6.6411, 45.3797, "Crête de Chanrossa"),
    (6.6104, 45.3357, "Crête des Mines"),
    (6.6092, 45.3183, "Aiguilles du Borgne"),
    (6.5806, 45.2690, "Col de la Montée du Fond"),
    (6.5781, 45.2611, "Col de Rosaël"),
    (6.6178, 45.2956, "Glacier de Péclet"),
    (6.6082, 45.2930, "Glacier de Péclet"),
]
