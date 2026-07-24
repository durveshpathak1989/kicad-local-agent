"""Workspace safety and reproducible artifact packaging."""

from pathlib import Path
import zipfile


def safe_path(project: Path, relative: str) -> Path:
    if not relative or relative.startswith(("/", "~")):
        raise ValueError("A non-empty relative path is required")
    root = project.resolve()
    resolved = (root / relative).resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError("Path escapes the project workspace")
    return resolved


def package_project(job_id: str, project: Path, runs: Path) -> str:
    archive = runs / job_id / f"kicad-project-{job_id[:8]}.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(project.rglob("*")):
            if path.is_file():
                bundle.write(path, Path("project") / path.relative_to(project))
    return f"/api/jobs/{job_id}/download"
