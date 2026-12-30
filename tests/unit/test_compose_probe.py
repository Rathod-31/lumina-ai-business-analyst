"""Check the disposable Compose boundary without a Docker daemon."""
from pathlib import Path

import pytest

from scripts.compose_probe import isolated


def config():
    def service(name):
        return dict(container_name=name, networks={"lumina_net": None},
                    ports=[{"published": "80"}], healthcheck={"interval": "30s"},
                    env_file=[".env"], environment={}, volumes=[dict(type="volume", source="db")])
    gateway = service("gateway")
    gateway["volumes"].append(dict(type="bind", source=str(Path("nginx.conf").resolve()),
                                   target="/etc/nginx/nginx.conf", read_only=True))
    return dict(services=dict(backend=service("backend"), nginx=gateway),
                volumes={"db": {"name": "existing", "external": True}})


def test_project_scoped_resources_only():
    result = isolated(config(), "temporary:probe")
    assert result["volumes"] == {"db": {}}
    assert result["networks"] == {"lumina_net": {"internal": True}}
    assert result["services"]["backend"]["image"] == "temporary:probe"
    for service in result["services"].values():
        assert not {"ports", "container_name", "env_file", "build"}.intersection(service)


@pytest.mark.parametrize("change", ["writable", "different_file", "unexpected_network"])
def test_refuse_unexpected_resources(change):
    source = config()
    service = source["services"]["nginx"]
    if change == "writable":
        service["volumes"][-1]["read_only"] = False
    elif change == "different_file":
        service["volumes"][-1]["source"] = "another.conf"
    else:
        service["networks"]["external"] = None
    with pytest.raises(ValueError):
        isolated(source, "temporary:probe")
