"""Export live FastAPI OpenAPI schema deterministically to backend/docs/openapi.json."""

from __future__ import annotations

import json
import pathlib
import tempfile

from .api import create_app


def export_openapi(output_path: pathlib.Path | None = None) -> pathlib.Path:
    """Generate canonical OpenAPI JSON and write atomically."""
    repo_root = pathlib.Path(__file__).resolve().parents[3]
    target = output_path or (repo_root / "backend" / "docs" / "openapi.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        app = create_app(
            repo_root=repo_root, db_path=pathlib.Path(tmp_dir) / "openapi_probe.sqlite3"
        )
        schema = app.openapi()
    canonical = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temp = pathlib.Path(stream.name)
        stream.write(canonical.encode("utf-8"))
    try:
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    written = export_openapi()
    print(f"Exported OpenAPI schema to {written.name}")
