"""Open the local HTTPS demo in a separate Windows Chrome/Edge test profile."""
import base64
import hashlib
import os
import socket
import subprocess
from pathlib import Path

from check_local import ROOT, docker_command, project_tls_context


def browser_executable():
    for directory in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(directory)
        if not base:
            continue
        for suffix in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
            binary = Path(base) / suffix
            if binary.is_file():
                return binary
    raise SystemExit("Install Chrome or Edge for Windows to use the isolated test browser.")


def local_key_pin():
    # Verify the server hostname, validity, and certificate chain before extracting its key.
    with socket.create_connection(("127.0.0.1", 443), timeout=8) as connection:
        with project_tls_context().wrap_socket(connection, server_hostname="localhost") as secure:
            leaf = secure.getpeercert(binary_form=True)
    extract_spki = (
        "import sys; from cryptography import x509; "
        "from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat; "
        "key = x509.load_der_x509_certificate(sys.stdin.buffer.read()).public_key(); "
        "sys.stdout.buffer.write(key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo))"
    )
    spki = subprocess.check_output(
        [docker_command(), "compose", "exec", "-T", "web", "python", "-c", extract_spki],
        cwd=ROOT, input=leaf,
    )
    return base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii")


def main():
    binary = browser_executable()
    pin = local_key_pin()
    profile = ROOT / ".local" / "test-browser"
    subprocess.Popen([
        str(binary), f"--user-data-dir={profile}", "--no-first-run", "--disable-sync",
        f"--ignore-certificate-errors-spki-list={pin}", "https://localhost/",
    ])
    print("Opened the Drape & Co. test browser. Use this profile for the local demo only.")


if __name__ == "__main__":
    main()
