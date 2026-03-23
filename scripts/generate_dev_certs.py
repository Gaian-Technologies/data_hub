from __future__ import annotations

import argparse
import ipaddress
from pathlib import Path
import shutil
import subprocess
import tempfile


ALWAYS_INCLUDED_DNS = ["localhost", "emqx"]
ALWAYS_INCLUDED_IPS = ["127.0.0.1"]


def run(command: list[str]) -> None:
    subprocess.run(command, check=True)


def _split_subject_alt_names(primary_name: str, extra_names: list[str]) -> tuple[list[str], list[str]]:
    dns_names: list[str] = []
    ip_names: list[str] = []

    for name in [primary_name, *extra_names]:
        try:
            ipaddress.ip_address(name)
        except ValueError:
            if name not in dns_names:
                dns_names.append(name)
        else:
            if name not in ip_names:
                ip_names.append(name)

    for dns_name in ALWAYS_INCLUDED_DNS:
        if dns_name not in dns_names:
            dns_names.append(dns_name)
    for ip_name in ALWAYS_INCLUDED_IPS:
        if ip_name not in ip_names:
            ip_names.append(ip_name)

    return dns_names, ip_names


def write_server_config(path: Path, primary_name: str, extra_names: list[str]) -> tuple[list[str], list[str]]:
    dns_names, ip_names = _split_subject_alt_names(primary_name, extra_names)
    lines = [
        "[ req ]",
        "default_bits = 4096",
        "prompt = no",
        "default_md = sha256",
        "distinguished_name = dn",
        "req_extensions = req_ext",
        "",
        "[ dn ]",
        f"CN = {primary_name}",
        "",
        "[ req_ext ]",
        "subjectAltName = @alt_names",
        "extendedKeyUsage = serverAuth",
        "",
        "[ alt_names ]",
    ]
    for index, dns_name in enumerate(dns_names, start=1):
        lines.append(f"DNS.{index} = {dns_name}")
    for index, ip_name in enumerate(ip_names, start=1):
        lines.append(f"IP.{index} = {ip_name}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dns_names, ip_names


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate development TLS material for data_hub and EMQX")
    parser.add_argument(
        "server_name",
        nargs="?",
        default="localhost",
        help="Primary DNS name or IP address for the server certificate",
    )
    parser.add_argument(
        "extra_names",
        nargs="*",
        help="Additional DNS names or IP addresses to include as subject alternative names",
    )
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
        dns_names, ip_names = write_server_config(server_config, args.server_name, args.extra_names)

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
    print(f"Server certificate common name: {args.server_name}")
    if dns_names:
        print("DNS SANs:")
        for dns_name in dns_names:
            print(f"  - {dns_name}")
    if ip_names:
        print("IP SANs:")
        for ip_name in ip_names:
            print(f"  - {ip_name}")


if __name__ == "__main__":
    main()
