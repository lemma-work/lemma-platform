#!/usr/bin/env python3
"""Build the native PostgreSQL and Valkey that Lemma Desktop runs on macOS.

Desktop's core services run on the Mac itself, beside the backend, rather than
in a Linux VM (`docs/architecture/desktop.md`). This builds them from pinned,
checksummed sources into one relocatable tree:

    <output>/postgres/{bin,lib,share}   PostgreSQL + contrib btree_gin + pgvector
    <output>/valkey/bin/valkey-server   Valkey, the BSD Redis fork

Why from source:

* pgvector has to match the server exactly, and no prebuilt distribution ships
  it for a third party to redistribute;
* every path has to be relative to the tree, because the host pack unpacks
  wherever the installation's root is.

Only what the backend needs: PostgreSQL without ICU, readline or OpenSSL (it
listens on a Unix socket, never TCP), with `btree_gin` from contrib and
pgvector; Valkey without TLS.

Signing is ad hoc, like the rest of the host pack: the app downloads the pack
itself, so nothing in it carries a quarantine attribute for Gatekeeper, and
Apple Silicon only requires that every Mach-O be signed. Rewriting a binary's
library paths invalidates the linker's signature, so each is re-signed after.

Usage::

    python scripts/build_native_infra.py --output build/native-infra
    python scripts/build_native_infra.py --output … --cache ~/.cache/lemma-infra
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Source:
    name: str
    version: str
    url: str
    sha256: str

    @property
    def archive(self) -> str:
        return self.url.rsplit("/", 1)[-1]


# The PostgreSQL major must match `pgvector/pgvector:<…>-pg18` used by the
# server images, and pgvector the same release, so a pod's vectors behave the
# same on a Mac as anywhere else.
POSTGRES = Source(
    "postgresql",
    "18.3",
    "https://ftp.postgresql.org/pub/source/v18.3/postgresql-18.3.tar.bz2",
    "d95663fbbf3a80f81a9d98d895266bdcb74ba274bcc04ef6d76630a72dee016f",
)
PGVECTOR = Source(
    "pgvector",
    "0.8.3",
    "https://github.com/pgvector/pgvector/archive/refs/tags/v0.8.3.tar.gz",
    "dc080c511a6354a1628eb19f9bc8e77ce880dde16c889744a6814c8c0006e36c",
)
VALKEY = Source(
    "valkey",
    "8.1.12",
    "https://github.com/valkey-io/valkey/archive/refs/tags/8.1.12.tar.gz",
    "675bd143a4c42022f7ce10fb012a7a61e0a70b139ff166e3e63fca2bdf05027b",
)

#: The oldest macOS the binaries run on: Desktop's own `minimumSystemVersion`
#: (`desktop/tauri.conf.json`). Without it the toolchain stamps the build
#: machine's version, and the binaries refuse every older Mac.
MACOS_DEPLOYMENT_TARGET = "14.0"

#: The contrib modules the schema creates (`CREATE EXTENSION`).
POSTGRES_CONTRIB = ("btree_gin",)

#: Server-side programs only. psql and pg_dump stay for support, the rest of
#: the client suite does not ship.
POSTGRES_BINARIES = (
    "postgres",
    "initdb",
    "pg_ctl",
    "pg_isready",
    "pg_controldata",
    "pg_resetwal",
    "pg_dump",
    "pg_restore",
    "psql",
)


def run(
    *args: str | Path, cwd: Path | None = None, env: dict[str, str] | None = None
) -> None:
    print("+", " ".join(str(arg) for arg in args), flush=True)
    subprocess.run([str(arg) for arg in args], cwd=cwd, env=env, check=True)


def output_of(*args: str | Path) -> str:
    return subprocess.run(
        [str(arg) for arg in args], check=True, capture_output=True, text=True
    ).stdout


def fetch(source: Source, cache: Path) -> Path:
    """The source archive, downloaded once and checked every time."""
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / source.archive
    if not path.exists():
        partial = path.with_suffix(path.suffix + ".part")
        with urllib.request.urlopen(source.url) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out)
        partial.rename(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != source.sha256:
        path.unlink()
        raise SystemExit(f"{source.archive}: sha256 {digest}, expected {source.sha256}")
    return path


def unpack(archive: Path, into: Path) -> Path:
    with tarfile.open(archive) as tar:
        tar.extractall(into, filter="data")
        top = {member.name.split("/", 1)[0] for member in tar.getmembers()}
    if len(top) != 1:
        raise SystemExit(
            f"{archive.name}: expected one top-level directory, found {top}"
        )
    return into / top.pop()


def jobs() -> str:
    return str(os.cpu_count() or 4)


def build_postgres(work: Path, cache: Path, stage: Path) -> Path:
    """Build into `stage`; return the source tree (for its COPYRIGHT)."""
    tree = unpack(fetch(POSTGRES, cache), work)
    run(
        "./configure",
        f"--prefix={stage}",
        "--without-icu",
        "--without-readline",
        "--without-openssl",
        "--disable-rpath",
        cwd=tree,
    )
    run("make", f"-j{jobs()}", cwd=tree)
    run("make", "install", cwd=tree)
    for module in POSTGRES_CONTRIB:
        run("make", "-C", tree / "contrib" / module, "install")

    vector = unpack(fetch(PGVECTOR, cache), work)
    pg_config = stage / "bin" / "pg_config"
    # `OPTFLAGS=""` drops pgvector's `-march=native`, which would bake this
    # build machine's CPU features into the binary.
    run("make", f"PG_CONFIG={pg_config}", "OPTFLAGS=", cwd=vector)
    run("make", f"PG_CONFIG={pg_config}", "install", cwd=vector)
    return tree


def build_valkey(work: Path, cache: Path, output: Path) -> None:
    tree = unpack(fetch(VALKEY, cache), work)
    run("make", f"-j{jobs()}", "BUILD_TLS=no", "USE_SYSTEMD=no", cwd=tree)
    bin_dir = output / "valkey" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tree / "src" / "valkey-server", bin_dir / "valkey-server")
    license_dir = output / "valkey" / "share"
    license_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tree / "COPYING", license_dir / "COPYING")


def keep_postgres(stage: Path, source: Path, output: Path) -> None:
    """Copy what runs the server, and nothing else, into the output tree."""
    target = output / "postgres"
    (target / "bin").mkdir(parents=True, exist_ok=True)
    for name in POSTGRES_BINARIES:
        shutil.copy2(stage / "bin" / name, target / "bin" / name)
    # lib holds libpq and the server's loadable modules (plpgsql, the
    # extensions); share holds the catalog templates initdb needs and the
    # extension scripts. No headers, no static libraries, no docs.
    shutil.copytree(
        stage / "lib",
        target / "lib",
        ignore=shutil.ignore_patterns("*.a", "pkgconfig", "pgxs"),
        symlinks=True,
    )
    shutil.copytree(
        stage / "share",
        target / "share",
        ignore=shutil.ignore_patterns("man", "doc"),
        symlinks=True,
    )
    shutil.copy2(source / "COPYRIGHT", target / "share" / "COPYRIGHT")


def is_mach_o(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as handle:
        magic = handle.read(4)
    return magic in (b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xca\xfe\xba\xbe")


def relocate(tree: Path, stage: Path) -> None:
    """Point every library reference into the build stage at its relative path."""
    for path in sorted(tree.rglob("*")):
        if not is_mach_o(path):
            continue
        references = output_of("otool", "-L", path).splitlines()[1:]
        for line in references:
            dependency = line.strip().split(" (", 1)[0]
            if not dependency.startswith(str(stage)):
                continue
            # The same file inside the output tree, relative to this binary.
            moved = tree / "postgres" / Path(dependency).relative_to(stage)
            relative = os.path.relpath(moved, path.parent)
            run(
                "install_name_tool",
                "-change",
                dependency,
                f"@loader_path/{relative}",
                path,
            )
        if path.suffix == ".dylib" and path.parent.name == "lib":
            run("install_name_tool", "-id", f"@rpath/{path.name}", path)
        run("codesign", "--force", "--sign", "-", path)


def check_relocated(tree: Path, stage: Path) -> None:
    """No path into the build stage, and no newer macOS than Desktop's floor."""
    for path in tree.rglob("*"):
        if not is_mach_o(path):
            continue
        if str(stage) in output_of("otool", "-L", path):
            raise SystemExit(f"{path} still names the build stage")
        load_commands = output_of("otool", "-l", path).split()
        minos = load_commands[load_commands.index("minos") + 1]
        if minos != MACOS_DEPLOYMENT_TARGET:
            raise SystemExit(
                f"{path} needs macOS {minos}, not {MACOS_DEPLOYMENT_TARGET}"
            )


def smoke_test(output: Path) -> None:
    """initdb, start, create both extensions, stop; then PING a Valkey."""
    with tempfile.TemporaryDirectory(prefix="lemma-infra-smoke-") as scratch:
        root = Path(scratch)
        bin_dir = output / "postgres" / "bin"
        data, sockets = root / "data", root / "s"
        sockets.mkdir()
        run(
            bin_dir / "initdb",
            "-D",
            data,
            "-U",
            "postgres",
            "--auth=trust",
            "-E",
            "UTF8",
        )
        run(
            bin_dir / "pg_ctl",
            "-D",
            data,
            "-w",
            "-l",
            root / "pg.log",
            "-o",
            f"-c listen_addresses='' -c unix_socket_directories='{sockets}'",
            "start",
        )
        try:
            sql = "CREATE EXTENSION vector; CREATE EXTENSION btree_gin; SELECT '[1,2]'::vector;"
            run(
                bin_dir / "psql",
                "-h",
                sockets,
                "-U",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                sql,
            )
        finally:
            run(bin_dir / "pg_ctl", "-D", data, "-m", "fast", "stop")

        socket = root / "v.sock"
        server = subprocess.Popen(
            [
                str(output / "valkey" / "bin" / "valkey-server"),
                "--port",
                "0",
                "--unixsocket",
                str(socket),
                "--save",
                "",
                "--appendonly",
                "no",
            ]
        )
        try:
            for _ in range(50):
                if socket.exists():
                    break
                subprocess.run(["sleep", "0.1"], check=True)
            import socket as sock

            client = sock.socket(sock.AF_UNIX)
            client.connect(str(socket))
            client.sendall(b"PING\r\n")
            if client.recv(16) != b"+PONG\r\n":
                raise SystemExit("valkey did not answer PING")
            client.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--cache", type=Path, default=Path.home() / ".cache" / "lemma-native-infra"
    )
    parser.add_argument("--skip-smoke-test", action="store_true")
    args = parser.parse_args()

    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("native infra is built for macOS on Apple Silicon only")
    os.environ["MACOSX_DEPLOYMENT_TARGET"] = MACOS_DEPLOYMENT_TARGET
    output = args.output.resolve()
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    with tempfile.TemporaryDirectory(prefix="lemma-infra-build-") as scratch:
        work = Path(scratch)
        stage = work / "stage" / "postgres"
        source = build_postgres(work, args.cache, stage)
        keep_postgres(stage, source, output)
        build_valkey(work, args.cache, output)
        relocate(output, stage)
        check_relocated(output, stage)

    (output / "VERSIONS").write_text(
        "".join(
            f"{s.name} {s.version} {s.sha256}\n" for s in (POSTGRES, PGVECTOR, VALKEY)
        )
    )
    if not args.skip_smoke_test:
        smoke_test(output)
    print(f"native infra ready: {output}")


if __name__ == "__main__":
    main()
