#!/usr/bin/env python3
"""fenix-acquire: adquisición e inventario de almacenamiento móvil (Android).

Fase 0 de fenix-recover. Extrae (opcionalmente vía ``adb``) y clasifica los
directorios de datos de un dispositivo o de un árbol local, exportando un
inventario legible por consola o JSON para alimentar el pipeline de carving.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_ROOT = "/storage/emulated/0"

CATEGORIES = (
    "Images",
    "Videos",
    "Documents",
    "Downloads",
    "Music",
    "Contacts",
    "AppData",
)

# Se comparan componentes de ruta (no substrings) para evitar falsos positivos.
CATEGORY_NAMES: dict[str, set[str]] = {
    "Images": {"dcim", "pictures", "screenshots"},
    "Videos": {"movies", "videos"},
    "Documents": {"documents"},
    "Downloads": {"download", "downloads"},
    "Music": {"music"},
    "Contacts": {"contacts"},
}

APPDATA_MARKERS = (("android", "data"), ("android", "obb"))


def classify_path(parts: tuple[str, ...] | list[str]) -> str | None:
    """Devuelve la categoría de una ruta relativa o ``None`` si no aplica."""
    lowered = [p.lower() for p in parts]
    lowset = set(lowered)

    # AppData tiene prioridad: Android/data y Android/obb.
    for marker in APPDATA_MARKERS:
        if all(part in lowset for part in marker):
            return "AppData"

    for name in lowered:
        for category, names in CATEGORY_NAMES.items():
            if name in names:
                return category
    return None


def _dir_size(path: Path) -> int:
    total = 0
    for base, _dirs, files in os.walk(path):
        for fname in files:
            with contextlib.suppress(OSError):
                total += os.path.getsize(os.path.join(base, fname))
    return total


def scan(root: str | Path, with_sizes: bool = False) -> dict[str, list[dict]]:
    """Recorre ``root`` y agrupa los directorios de datos por categoría."""
    root_path = Path(root)
    result: dict[str, list[dict]] = {c: [] for c in CATEGORIES}

    for dirpath, _dirnames, _files in os.walk(root_path):
        current = Path(dirpath)
        rel = current.relative_to(root_path)
        if rel == Path("."):
            continue
        category = classify_path(rel.parts)
        if category is None:
            continue
        item: dict = {"path": str(current)}
        if with_sizes:
            item["size_bytes"] = _dir_size(current)
        result[category].append(item)

    return result


def summarize(result: dict[str, list[dict]]) -> dict[str, dict[str, int]]:
    return {
        category: {
            "count": len(items),
            "size_bytes": sum(item.get("size_bytes", 0) for item in items),
        }
        for category, items in result.items()
    }


def acquire_via_adb(serial: str, root: str, dest: str | Path) -> Path:
    """Copia ``root`` del dispositivo a ``dest`` usando adb y devuelve la ruta local."""
    if shutil.which("adb") is None:
        raise RuntimeError(
            "adb no encontrado; instala android-tools-adb o usa --source path"
        )
    dest_path = Path(dest)
    dest_path.mkdir(parents=True, exist_ok=True)
    cmd = ["adb"]
    if serial and serial != "auto":
        cmd += ["-s", serial]
    cmd += ["pull", str(root), str(dest_path)]
    subprocess.run(cmd, check=True)
    return dest_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fenix-acquire",
        description="Inventario/adquisición de almacenamiento móvil para fenix-recover.",
    )
    parser.add_argument(
        "--root",
        default=DEFAULT_ROOT,
        help=f"ruta de origen (default: {DEFAULT_ROOT})",
    )
    parser.add_argument(
        "--source",
        choices=("path", "adb"),
        default="path",
        help="origen del escaneo (default: path)",
    )
    parser.add_argument(
        "--serial",
        default="auto",
        help="serial del dispositivo adb (default: auto)",
    )
    parser.add_argument(
        "--dest",
        default=None,
        help="destino local obligatorio cuando --source adb",
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        default=None,
        help="escribir el inventario completo en JSON",
    )
    parser.add_argument(
        "--sizes",
        action="store_true",
        help="calcular el tamaño de cada directorio (más lento)",
    )
    parser.add_argument("--quiet", action="store_true", help="no imprimir inventario")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        if args.source == "adb":
            if not args.dest:
                raise RuntimeError("--dest es obligatorio con --source adb")
            scan_root = acquire_via_adb(args.serial, args.root, args.dest)
        else:
            scan_root = Path(args.root)
            if not scan_root.exists():
                raise RuntimeError(f"ruta no encontrada: {scan_root}")

        result = scan(scan_root, with_sizes=args.sizes)
    except RuntimeError as exc:
        print(f"[x] {exc}", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"[x] adb falló con código {exc.returncode}", file=sys.stderr)
        return 1

    report = {
        "root": str(scan_root),
        "categories": result,
        "summary": summarize(result),
    }

    if args.json_path:
        out = Path(args.json_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if not args.quiet:
        total = sum(len(items) for items in result.values())
        print(f"[+] Inventario de {scan_root} ({total} directorios)")
        for category in CATEGORIES:
            items = result[category]
            if not items:
                continue
            print(f"  {category}: {len(items)}")
            for item in items:
                extra = f" ({item['size_bytes']} bytes)" if "size_bytes" in item else ""
                print(f"    - {item['path']}{extra}")
        if args.json_path:
            print(f"[+] JSON: {args.json_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
