from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def write_server_config(path: Path, server_name: str, extra_dns: list[str]) -> None:
    lines = [
        "[ req ]",
        "default_bits = 4096",
        "prompt = no",
        "default_md = sha256",
        "distinguished_name = dn",
        "req_extensions = req_ext",
        "",
        "[ dn ]",
        f"CN = {server_name}",
        "",
        "[ req_ext ]",
        "subjectAltName = @alt_names",
        "extendedKeyUsage = serverAuth",
        "",
        "[ alt_names ]",
        f"DNS.1 = {server_name}",
        "DNS.2 = localhost",
        "DNS.3 = emqx",
    ]
    for index, dns_name in enumerate(extra_dns, start=4):
        lines.append(f"DNS.{index} = {dns_name}")
    lines.append("IP.1 = 127.0.0.1")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate development TLS material for data_hub and EMQX")
    parser.add_argument("server_name", nargs="?", default="localhost", help="Primary DNS name for the server certificate")
    parser.add_argument("extra_dns", nargs="*", help="Additional DNS SANs for the server certificate")
    args = parser.parse_args()

    root_dir = Path(__file__).resolve().parents[1]
    out_dir = root_dir / "certs" / "generated"
    ca_dir = out_dir / "ca"
    server_dir = out_dir / "server"

    if out_dir.exists():
        shutil.rmtree(out_dir)
    ca_dir.mkdir(parents=True, exist_ok=True)
    server_dir.mkdir(parents=True, exist_ok=True)

    ca_key = ca_dir / "ca.key"
    ca_cert = ca_dir / "ca.crt"
    server_key = server_dir / "server.key"
    server_csr = server_dir / "server.csr"
    server_cert = server_dir / "server.crt"

    run(["openssl", "genrsa", "-out", str(ca_key), "4096"])
    run(
        [
            "openssl",
            "req",
            "-x509",
            "-new",
            "-nodes",
            "-key",
            str(ca_key),
            "-sha256",
            "-days",
            "3650",
            "-subj",
            "/CN=ha-telemetry-dev-ca",
            "-out",
            str(ca_cert),
        ]
    )

    with tempfile.TemporaryDirectory() as temp_dir:
        server_config = Path(temp_dir) / "server.cnf"
        write_server_config(server_config, args.server_name, args.extra_dns)

        run(["openssl", "genrsa", "-out", str(server_key), "4096"])
        run(
            [
                "openssl",
                "req",
                "-new",
                "-key",
                str(server_key),
                "-out",
                str(server_csr),
                "-config",
                str(server_config),
            ]
        )
        run(
            [
                "openssl",
                "x509",
                "-req",
                "-in",
                str(server_csr),
                "-CA",
                str(ca_cert),
                "-CAkey",
                str(ca_key),
                "-CAcreateserial",
                "-out",
                str(server_cert),
                "-days",
                "825",
                "-sha256",
                "-extensions",
                "req_ext",
                "-extfile",
                str(server_config),
            ]
        )

    ca_serial = ca_dir / "ca.srl"
    if server_csr.exists():
        server_csr.unlink()
    if ca_serial.exists():
        ca_serial.unlink()

    print(f"Generated certificates in {out_dir}")
    print(f"Server certificate primary DNS name: {args.server_name}")
    print("Always included SANs: localhost, emqx, 127.0.0.1")
    if args.extra_dns:
        print("Additional SANs:")
        for dns_name in args.extra_dns:
            print(f"  - {dns_name}")


if __name__ == "__main__":
    main()
