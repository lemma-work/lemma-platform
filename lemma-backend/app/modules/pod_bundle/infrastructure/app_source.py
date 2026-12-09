"""A bundled app's source, as the archive an import stores for it.

The import stores each app's source as a zip (``AppStepRunner``), and the app
names that archive by the sha256 of its bytes (``source/<digest>/…``). These
archives are written the same way every time -- members in path order, one
fixed timestamp and mode -- so the same files make the same bytes, and so the
same digest, whichever import zipped them and wherever the bundle was unpacked.

That is what lets an upgrade tell whether a bundle's app is what the pod
already serves (``install_planning``) without reading the stored archive back:
the digest of the bundle's source, set beside the one the app's source path
names. A different digest is a different app, and the upgrade redeploys it.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from lemma_pod_bundle import APP_DIST_ARCHIVE, APP_SOURCE_EXCLUDE_DIRS

from app.core.api.uploads import upload_source_sha256

#: The earliest time a zip can record. Not the files' own: an unpacked bundle's
#: files carry the time they were unpacked, which no two imports share.
_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)
_FILE_MODE = 0o100644 << 16


def _member(archive: zipfile.ZipFile, arcname: str, data: bytes) -> None:
    info = zipfile.ZipInfo(arcname, date_time=_ZIP_EPOCH)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = _FILE_MODE
    archive.writestr(info, data)


def zip_dir(source_dir: Path, *, exclude_build_dirs: bool = True) -> bytes:
    """Zip a directory tree to bytes, skipping build/vcs junk. ``index.html`` (or
    any file) keeps its path relative to ``source_dir`` so a static site's entry
    point lands at the archive root. The same files give the same bytes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(source_dir)
            if exclude_build_dirs and any(
                part in APP_SOURCE_EXCLUDE_DIRS for part in rel.parts
            ):
                continue
            _member(archive, rel.as_posix(), path.read_bytes())
    return buffer.getvalue()


def zip_html_file(html_file: Path) -> bytes:
    """Zip a single-file app's ``html.html`` as ``index.html``.

    The CLI's bundle format lets a no-build app be one editable file. Without
    this the server-side importer saw neither a ``source/`` directory nor a
    ``dist.zip`` and failed a bundle the CLI imports happily.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        _member(archive, "index.html", html_file.read_bytes())
    return buffer.getvalue()


def source_archive(resource_dir: Path) -> bytes | None:
    """The archive an import stores as the app's source: its ``source/`` tree,
    its single ``html.html``, or -- with neither -- its prebuilt ``dist.zip``,
    which is then its source too. ``None`` when the bundle has none of them."""
    source_dir = resource_dir / "source"
    if source_dir.is_dir():
        return zip_dir(source_dir)
    html_file = resource_dir / "html.html"
    if html_file.is_file():
        return zip_html_file(html_file)
    dist_zip = resource_dir / APP_DIST_ARCHIVE
    if dist_zip.is_file():
        return dist_zip.read_bytes()
    return None


def source_digest(resource_dir: Path) -> str | None:
    """The digest an app deployed from this bundle directory records for its
    source (``apps.contracts.provisioning.deployed_source_digest``)."""
    archive = source_archive(resource_dir)
    return upload_source_sha256(archive) if archive is not None else None


def bundle_source_digests(bundle_root: Path) -> dict[str, str | None]:
    """``source_digest`` of every app directory in the bundle, by its name.

    Blocking (it zips each app's source); run it off the event loop, and
    before a database session opens -- planning reads the result."""
    apps = bundle_root / "apps"
    if not apps.is_dir():
        return {}
    return {d.name: source_digest(d) for d in sorted(apps.iterdir()) if d.is_dir()}


__all__ = [
    "bundle_source_digests",
    "source_archive",
    "source_digest",
    "zip_dir",
    "zip_html_file",
]
