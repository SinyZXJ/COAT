"""Create a short-lived test CA; trust is installed inside participant containers only."""

from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
folder = root / ".coat/simulation/tls"
folder.mkdir(parents=True, exist_ok=True)
commands = [
    [
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        "ca.key",
        "-out",
        "ca.crt",
        "-days",
        "7",
        "-subj",
        "/CN=COAT simulation CA",
    ],
    [
        "req",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-keyout",
        "server.key",
        "-out",
        "server.csr",
        "-subj",
        "/CN=proxy",
    ],
    [
        "x509",
        "-req",
        "-in",
        "server.csr",
        "-CA",
        "ca.crt",
        "-CAkey",
        "ca.key",
        "-CAcreateserial",
        "-out",
        "server.crt",
        "-days",
        "7",
        "-extfile",
        "extensions",
    ],
]
(folder / "extensions").write_text(
    "subjectAltName=DNS:proxy,DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n"
)
for command in commands:
    subprocess.run(
        ["openssl", *command], cwd=folder, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
