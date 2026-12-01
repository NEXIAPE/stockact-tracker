#!/usr/bin/env python3
"""
Sella la interfaz compilada con una huella de su código fuente.

POR QUÉ EXISTE
``frontend/dist`` se versiona a propósito —lo normal sería no hacerlo— porque
hay una máquina donde Node no se puede instalar y es la única forma de que
tenga interfaz. El backend sirve esa carpeta tal cual.

El riesgo de versionar algo compilado es que se desincronice: alguien cambia el
código, no recompila, y quien use esa máquina ve una interfaz vieja SIN NINGÚN
AVISO, creyendo que mira la versión actual. En una herramienta que presume de
no mentir sobre sus datos, eso es inaceptable.

Así que el build guarda la huella de las fuentes con las que se hizo, y un test
la recalcula y falla si no coincide. Recompilar vuelve a sellar.

    python scripts/sellar_build.py            # sella tras compilar
    python scripts/sellar_build.py --verificar  # ¿coincide?  (lo usa el test)
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FRONT = RAIZ / "frontend"
DIST = FRONT / "dist"
SELLO = DIST / ".fuente.sha256"

# Todo lo que puede cambiar lo que produce `npm run build`. Si se añade otra
# entrada al build (otra carpeta de fuentes, otro archivo de configuración),
# tiene que entrar aquí o el sello deja de proteger.
FUENTES = [
    ("src", "**/*"),
    ("public", "**/*"),
    (".", "index.html"),
    (".", "package.json"),
    (".", "package-lock.json"),
    (".", "vite.config.js"),
]


def huella() -> str:
    """Huella estable de las fuentes: ruta + contenido, en orden alfabético."""
    h = hashlib.sha256()
    for carpeta, patron in FUENTES:
        base = FRONT / carpeta
        if not base.exists():
            continue
        for p in sorted(base.glob(patron)):
            if not p.is_file():
                continue
            # La ruta entra en la huella: renombrar un archivo es un cambio.
            h.update(str(p.relative_to(FRONT)).replace("\\", "/").encode())
            h.update(b"\0")
            h.update(p.read_bytes())
            h.update(b"\0")
    return h.hexdigest()


def sellado() -> str:
    try:
        return SELLO.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def main() -> int:
    if not DIST.is_dir():
        print("No hay frontend/dist. Compila antes:  cd frontend && npm run build",
              file=sys.stderr)
        return 2

    actual = huella()
    if "--verificar" in sys.argv:
        guardado = sellado()
        if not guardado:
            print("La interfaz compilada no lleva sello.", file=sys.stderr)
            return 1
        if guardado != actual:
            print(
                "La interfaz compilada NO corresponde al código fuente actual.\n"
                "  Alguien cambio el frontend y no volvio a compilar, así que quien use\n"
                "  la version compilada estaria viendo algo distinto de lo que dice el\n"
                "  codigo. Arreglalo con:\n"
                "      cd frontend && npm run build\n"
                "      python scripts/sellar_build.py",
                file=sys.stderr,
            )
            return 1
        print("La interfaz compilada corresponde al codigo fuente.")
        return 0

    SELLO.write_text(actual + "\n", encoding="utf-8")
    print(f"Sellado: {actual[:16]}…  ({SELLO.relative_to(RAIZ)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
