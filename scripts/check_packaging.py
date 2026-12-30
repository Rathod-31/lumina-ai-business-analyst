"""Offline checks for builds using the repository root as context."""
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def check():
    for name in ("Dockerfile", "Dockerfile.frontend", "docker/Dockerfile.api",
                 "docker/Dockerfile.worker", "docker/Dockerfile.frontend"):
        recipe = (ROOT / name).read_text().replace("\\\n", " ")
        copied = set()
        for line in recipe.splitlines():
            if line.startswith("COPY "):
                sources = shlex.split(line)[1:-1]
                for source in sources:
                    if source.startswith(".env") or not (ROOT / source).exists():
                        raise ValueError(f"{name}: invalid COPY source {source}")
                    copied.add(source.rstrip("/"))
            if line.startswith("RUN "):
                subprocess.run(["sh", "-n", "-c", line[4:]], check=True)
                if "requirements" in line and "requirements" not in copied:
                    raise ValueError(f"{name}: missing requirements directory before pip")
        if name.endswith("frontend"):
            if "COPY nginx.conf /etc/nginx/nginx.conf" not in recipe:
                raise ValueError(f"{name}: gateway config missing")
        elif "worker" not in name:
            if '"api.main:app"' not in recipe or '"8000"' not in recipe:
                raise ValueError(f"{name}: API entrypoint and gateway disagree")
    if not {".env", ".env.*", "storage/"}.issubset((ROOT / ".dockerignore").read_text().splitlines()):
        raise ValueError("Runtime data must be excluded from the build context")
    if "server backend:8000;" not in (ROOT / "nginx.conf").read_text():
        raise ValueError("Gateway upstream mismatch")
    compose = (ROOT / "docker-compose.yml").read_text().splitlines()
    if "      - lumina_system:/app/storage" not in compose or "  lumina_system:" not in compose:
        raise ValueError("Compose must persist the system database across replacements")
    print("Five Dockerfiles passed static checks. No container build performed.")


if __name__ == "__main__":
    check()
