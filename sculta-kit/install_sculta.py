#!/usr/bin/env python3
"""Install the pinned official Sculta CLI and MCP binaries, without vendoring them."""
import argparse
import hashlib
import platform
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

VERSION = 'v0.4.7'
RELEASES = {
    ('Darwin', 'arm64'): ('sculta-macos-aarch64.tar.gz', '5dad2c36edd2341759995ee164d1462e0f54d67aeedbf73d1cc2a4467e7ae554'),
    ('Darwin', 'x86_64'): ('sculta-macos-x86_64.tar.gz', 'df10df3d161469af1540b35d14dcd3450871097845d17a4dda5904c4a93af9cc'),
    ('Linux', 'aarch64'): ('sculta-linux-aarch64-musl.tar.gz', '214a9b47ebfdcca1d7e2f16b012c8f73300663c81f85b783384d12f1ae4e532d'),
    ('Linux', 'x86_64'): ('sculta-linux-x86_64-musl.tar.gz', '6372c368ff2fd2c5525d400ef1746ea8765617c0c0f701809933027d6d107f29'),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, default=Path.home() / '.local/bin', help='Binary directory')
    args = parser.parse_args()
    release = RELEASES.get((platform.system(), platform.machine()))
    if release is None:
        parser.error('Unsupported platform. Install Sculta manually and set SCULTA_BIN.')
    filename, expected = release
    url = f'https://github.com/wrong-nebula/sculta/releases/download/{VERSION}/{filename}'
    args.prefix.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / filename
        subprocess.run(['curl', '--fail', '--location', '--silent', '--show-error', url, '-o', str(archive)], check=True)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
            parser.error('SHA-256 mismatch; installation cancelled')
        with tarfile.open(archive, 'r:gz') as package:
            binaries = {}
            for name in ('sculta', 'sculta-mcp'):
                member = package.getmember(name)
                if not member.isfile():
                    parser.error(f'Invalid archive member: {name}')
                file = Path(tmp) / name
                with package.extractfile(member) as src, file.open('wb') as dst:
                    shutil.copyfileobj(src, dst)
                file.chmod(0o755)
                binaries[name] = file
            # Refuse to overwrite other installations. An identical install is a no-op.
            for name, file in binaries.items():
                target = args.prefix / name
                if target.is_symlink() or (target.exists() and (not target.is_file() or target.read_bytes() != file.read_bytes())):
                    parser.error(f'{target} already exists with different contents; choose another --prefix')
            for name, file in binaries.items():
                target = args.prefix / name
                if not target.exists():
                    shutil.copy2(file, target)
    print(f'Installed Sculta {VERSION} in {args.prefix}')


if __name__ == '__main__':
    main()
