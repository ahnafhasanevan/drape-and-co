"""Verify HTTPS against this Compose project's public certificate authority."""
import os
import shutil
import ssl
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def docker_command():
    docker = shutil.which("docker")
    if not docker and os.name == "nt":
        candidate = Path(os.environ["LOCALAPPDATA"]) / "Programs/DockerDesktop/resources/bin/docker.exe"
        if candidate.is_file():
            docker = str(candidate)
    if not docker:
        raise SystemExit("Docker CLI unavailable. Start Docker Desktop and open its configured terminal.")
    return docker


def project_tls_context():
    cert = subprocess.check_output(
        [docker_command(), "compose", "exec", "-T", "proxy", "cat",
         "/data/caddy/pki/authorities/local/root.crt"], cwd=ROOT, text=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=cert)
    return context


def main():
    context = project_tls_context()
    for path in ("/health/", "/", "/home/", "/shop/", "/finder/", "/accounts/login/"):
        with urllib.request.urlopen("https://localhost" + path, context=context, timeout=10) as response:
            print(f"{response.status}  {response.geturl()}")


if __name__ == "__main__":
    main()
