"""Suche: Index der Bücher immer, Bedeutungssuche als Anbindung, gemischt nach Rang, mit Rückfall auf den Index."""

from .bilder import Trefferbilder
from .dienst import Suche
from .bedeutung import Bedeutung, BedeutungFehlt, Fundstelle

__all__ = ["Suche", "Trefferbilder", "Bedeutung", "BedeutungFehlt", "Fundstelle"]
