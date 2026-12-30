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


def staging(project, folder):
    """Add private TLS to the disposable project, retaining application routes."""
    backend = project["services"]["backend"]
    gateway = project["services"]["nginx"]
    backend["environment"]["APP_ENV"] = "staging"
    source = Path("nginx.conf").read_text()
    if source.count("listen 80;") != 1:
        raise ValueError("Review staging listener before changing the gateway")
    source = source.replace("listen 80;", """listen 80;
        server_name nginx;
        location = /health {
            allow 127.0.0.1;
            deny all;
            proxy_pass http://backend/health;
        }
        location / { return 308 https://nginx$request_uri; }
    }
    server {
        listen 443 ssl;
        ssl_certificate /etc/nginx/probe.crt;
        ssl_certificate_key /etc/nginx/probe.key;
        ssl_protocols TLSv1.2 TLSv1.3;""")
    conf = folder / "staging.conf"
    conf.write_text(source)
    mount, = [v for v in gateway["volumes"] if v["type"] == "bind"]
    mount["source"] = str(conf)
    for service, name, target in (
        (gateway, "probe.key", "/etc/nginx/probe.key"),
        (gateway, "probe.crt", "/etc/nginx/probe.crt"),
        (backend, "probe.crt", "/tmp/probe.crt"),
    ):
        service["volumes"].append(dict(type="bind", source=str(folder / name),
                                       target=target, read_only=True))
    return project


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("--staging", type=Path)
    args = parser.parse_args()
    project = isolated(json.load(sys.stdin), args.image)
    if args.staging:
        staging(project, args.staging.resolve())
    json.dump(project, sys.stdout)
