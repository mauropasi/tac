"""Archive Helper: Manages Tableau packaged archives (.tdsx, .twbx).

Handles physical unbundling (ZIP extraction) and bundling (ZIP compression)
so binary assets (such as .hyper extracts) stay separate from YAML specs.
"""

import os
import shutil
import zipfile
from typing import Any, Dict, List, Optional, Tuple


class ArchiveHelper:
    """Manages packaging and unbundling of Tableau archive containers."""

    @staticmethod
    def is_packaged(file_path: str) -> bool:
        """Check if file is a packaged Tableau archive (.tdsx, .twbx, .zip)."""
        lower = file_path.lower()
        if lower.endswith((".tdsx", ".twbx", ".zip")):
            return zipfile.is_zipfile(file_path)
        return False

    @staticmethod
    def read_source(filepath: str) -> Tuple[str, Dict[str, bytes], str]:
        """Read a plain Tableau XML file or packaged archive into `(xml_content, assets, xml_filename)`."""
        if zipfile.is_zipfile(filepath):
            assets: Dict[str, bytes] = {}
            primary_name: Optional[str] = None
            with zipfile.ZipFile(filepath, "r") as zf:
                entries = [
                    info for info in zf.infolist()
                    if not info.is_dir() and not info.filename.startswith("__MACOSX/")
                ]
                top_xml = [
                    info.filename for info in entries
                    if info.filename.lower().endswith((".tds", ".twb")) and "/" not in info.filename
                ]
                any_xml = [
                    info.filename for info in entries
                    if info.filename.lower().endswith((".tds", ".twb"))
                ]
                if top_xml:
                    primary_name = top_xml[0]
                elif any_xml:
                    primary_name = any_xml[0]
                else:
                    raise ValueError(f"No .tds or .twb XML document found inside archive '{filepath}'")

                primary_xml = zf.read(primary_name).decode("utf-8")
                for info in entries:
                    if info.filename != primary_name:
                        assets[info.filename] = zf.read(info.filename)

            return primary_xml, assets, primary_name

        with open(filepath, "r", encoding="utf-8") as f:
            return f.read(), {}, os.path.basename(filepath)

    @staticmethod
    def write_assets(assets: Dict[str, bytes], assets_dir: str) -> List[str]:
        """Safely write extracted archive assets into `assets_dir` with Zip-Slip path traversal protection."""
        written: List[str] = []
        if not assets:
            return written

        assets_dir_abs = os.path.abspath(assets_dir)
        for rel_path, data in assets.items():
            target_path = os.path.abspath(os.path.join(assets_dir, rel_path))
            if os.path.commonpath([assets_dir_abs, target_path]) != assets_dir_abs:
                raise ValueError(
                    f"Security: archive entry '{rel_path}' attempts path traversal outside destination."
                )
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            with open(target_path, "wb") as f:
                f.write(data)
            written.append(rel_path)
        return written

    @classmethod
    def unbundle(
        cls,
        archive_path: str,
        output_dir: str,
        save_as_original: bool = True,
        assets_subdir: Optional[str] = "assets",
    ) -> Dict[str, Any]:
        """Extract a packaged Tableau archive into XML and assets.

        Args:
            archive_path: Path to .tdsx or .twbx archive.
            output_dir: Directory where extracted files will be written.
            save_as_original: If True, saves XML as original.tds or original.twb.
                              Otherwise preserves original XML filename.
            assets_subdir: Subdirectory within output_dir for assets (e.g. 'assets').
                           If None, extracts directly into output_dir.

        Returns:
            Dict containing 'xml_path', 'xml_type' ('tds' | 'twb'), and 'assets' list.
        """
        os.makedirs(output_dir, exist_ok=True)

        if not cls.is_packaged(archive_path):
            lower = archive_path.lower()
            xml_type = "twb" if lower.endswith(".twb") else "tds"
            dest_name = f"original.{xml_type}" if save_as_original else os.path.basename(archive_path)
            dest_path = os.path.join(output_dir, dest_name)
            shutil.copy2(archive_path, dest_path)
            return {
                "xml_path": dest_path,
                "xml_type": xml_type,
                "assets": [],
            }

        assets_dir = os.path.join(output_dir, assets_subdir) if assets_subdir else output_dir

        with zipfile.ZipFile(archive_path, "r") as z:
            xml_names = [
                n for n in z.namelist()
                if n.lower().endswith((".tds", ".twb")) and not n.startswith("__MACOSX/")
            ]
            if not xml_names:
                raise ValueError(f"No .tds or .twb XML document found inside archive '{archive_path}'")

            primary_xml = xml_names[0]
            xml_type = "twb" if primary_xml.lower().endswith(".twb") else "tds"
            dest_name = f"original.{xml_type}" if save_as_original else os.path.basename(primary_xml)
            extracted_xml_path = os.path.join(output_dir, dest_name)

            with open(extracted_xml_path, "wb") as f:
                f.write(z.read(primary_xml))

            asset_bytes = {
                item.filename: z.read(item.filename)
                for item in z.infolist()
                if item.filename != primary_xml and not item.is_dir()
            }
            extracted_assets = cls.write_assets(asset_bytes, assets_dir)

        return {
            "xml_path": extracted_xml_path,
            "xml_type": xml_type,
            "assets": extracted_assets,
            "assets_dir": assets_dir if extracted_assets else None,
        }

    @classmethod
    def bundle(
        cls,
        xml_path: str,
        output_archive_path: str,
        assets_dir: Optional[str] = None,
    ) -> str:
        """Bundle a Tableau XML file and optional assets into a .tdsx or .twbx archive.

        Args:
            xml_path: Path to the .tds or .twb XML file.
            output_archive_path: Target path for the packaged archive.
            assets_dir: Optional directory containing assets to bundle.

        Returns:
            Absolute path to the created archive.
        """
        os.makedirs(os.path.dirname(os.path.abspath(output_archive_path)), exist_ok=True)

        with zipfile.ZipFile(output_archive_path, "w", zipfile.ZIP_DEFLATED) as z:
            xml_arcname = os.path.basename(xml_path)
            if xml_arcname in ("original.twb", "reconstructed.twb", "packed.twb"):
                base_stem = os.path.splitext(os.path.basename(output_archive_path))[0]
                xml_arcname = f"{base_stem}.twb"
            elif xml_arcname in ("original.tds", "reconstructed.tds", "packed.tds"):
                base_stem = os.path.splitext(os.path.basename(output_archive_path))[0]
                xml_arcname = f"{base_stem}.tds"

            z.write(xml_path, arcname=xml_arcname)

            if assets_dir and os.path.exists(assets_dir):
                for root, _, files in os.walk(assets_dir):
                    for fname in files:
                        full_path = os.path.join(root, fname)
                        rel_path = os.path.relpath(full_path, assets_dir)
                        z.write(full_path, arcname=rel_path)

        return os.path.abspath(output_archive_path)
