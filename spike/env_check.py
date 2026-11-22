"""Phase 1, step 1: print the Python version and the installed library versions.

Throwaway measurement script (see "Phase 1: the spike" in the design). Run it
with the project's virtual environment: .venv/bin/python spike/env_check.py
"""

import importlib
import shutil
import sys
from importlib import metadata

LIBRARIES = [
    "pypdf",
    "chromadb",
    "onnxruntime",
    "fastapi",
    "uvicorn",
    "streamlit",
    "httpx",
    "pytest",
    "ruff",
]


def main() -> int:
    print(f"python: {sys.version.split()[0]} ({sys.executable})")
    for name in ("python3.12", "python3.13", "python3.14"):
        print(f"{name} on PATH: {shutil.which(name)}")
    failed = False
    for name in LIBRARIES:
        try:
            print(f"{name}: {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            print(f"{name}: NOT INSTALLED")
            failed = True
    # Installed is not the same as importable: chromadb needs onnxruntime to load.
    for module in ("chromadb", "onnxruntime", "pypdf"):
        try:
            importlib.import_module(module)
            print(f"import {module}: ok")
        except (ImportError, OSError, RuntimeError) as error:
            print(f"import {module}: FAILED ({type(error).__name__}: {error})")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
