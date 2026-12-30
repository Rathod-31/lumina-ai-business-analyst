"""Render a disposable Compose project from normalized Compose JSON."""
import json
import sys
from pathlib import Path


def isolated(config, image):
    services = config["services"]
    if set(services) != {"backend", "nginx"}:
        raise ValueError("Review service isolation before adding another service")
    # Fixed resource names bypass Compose's project prefix. Discard them and
    # use plain, project-owned volumes even if production uses external storage.
    for service in services.values():
        for key in ("container_name", "env_file", "ports", "build"):
            service.pop(key, None)
        service["restart"] = "no"
        service["healthcheck"]["interval"] = "5s"
        if set(service["networks"]) != {"lumina_net"}:
            raise ValueError("Unexpected network")
        for mount in service["volumes"]:
            if mount["type"] == "volume" and mount["source"] in config["volumes"]:
                continue
            if (service is services["nginx"] and mount["type"] == "bind"
                    and Path(mount["source"]).resolve() == Path("nginx.conf").resolve()
                    and mount.get("read_only") and mount["target"] == "/etc/nginx/nginx.conf"):
                continue
            raise ValueError("Unexpected mount")
    backend = services["backend"]
    backend["image"] = image
    backend["environment"].update(JWT_SECRET="${JWT_SECRET:?Missing temporary key}",
                                  HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                                  ANONYMIZED_TELEMETRY="False")
    return dict(services=services, networks={"lumina_net": {"internal": True}},
                volumes={name: {} for name in config["volumes"]})


if __name__ == "__main__":
    json.dump(isolated(json.load(sys.stdin), sys.argv[1]), sys.stdout)
