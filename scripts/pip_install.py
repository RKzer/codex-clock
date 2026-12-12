"""Run pip with a tempfile.mkdtemp that inherits normal workspace permissions.

Restricted Windows sandboxes may deny access to directories created by
``tempfile.mkdtemp`` (they carry a 0700-style DACL). This wrapper creates temp
directories with the default inherited ACL instead, then delegates to pip.

Usage:
    python scripts/pip_install.py install --target .venv\\Lib\\site-packages fastapi ...
"""

from __future__ import annotations

import os
import sys
import tempfile


def _permissive_mkdtemp(suffix: str | None = None, prefix: str | None = None, dir: str | None = None) -> str:
    suffix = suffix or ""
    prefix = prefix or "tmp"
    base = dir or tempfile.gettempdir()
    for _ in range(200):
        candidate = os.path.join(base, prefix + next(tempfile._get_candidate_names()) + suffix)
        try:
            os.mkdir(candidate)  # default mode -> inherits the parent ACL
            return os.path.abspath(candidate)
        except FileExistsError:
            continue
    raise FileExistsError(f"could not create a temporary directory under {base}")


tempfile.mkdtemp = _permissive_mkdtemp

from pip._internal.cli.main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
