"""Archive Helper: Manages Tableau packaged archives (.twbx, .tdsx, .tac).

Handles physical unbundling (ZIP extraction) and bundling (ZIP compression)
to cleanly decouple archive extraction from semantic XML deconstruction.
"""

import os
import shutil
import zipfile
from typing import Dict, Any, List, Optional


class ArchiveHelper:
    """Manages packaging and unbundling of Tableau archive containers."""

    @staticmethod
    def is_packaged(file_path: str) -> bool:
        """Check if file is a packaged Tableau archive (.twbx, .tdsx, .zip, .tac)."""
        lower = file_path.lower()
        if lower.endswith((".twbx", ".tdsx", ".zip", ".tac")):
            return zipfile.is_zipfile(file_path)
        return False

    @classmethod
    def unbundle(
        cls,
        archive_path: str,
        output_dir: str,
        save_as_original: bool = True,
        assets_subdir: Optional[str] = "assets",
    ) -> Dict[str, Any]:
        """Extract a packaged Tableau workbook or datasource into XML and assets.

        Args:
            archive_path: Path to .twbx or .tdsx archive.
            output_dir: Directory where extracted files will be written.
            save_as_original: If True, saves XML as original.twb or original.tds.
                             Otherwise preserves original XML filename.
            assets_subdir: Subdirectory within output_dir for assets (e.g. 'assets').
                           If None, extracts directly into output_dir.

        Returns:
            Dict containing 'xml_path', 'xml_type' ('twb' | 'tds'), and 'assets' list.
        """
        os.makedirs(output_dir, exist_ok=True)

        if not cls.is_packaged(archive_path):
            # Plain XML file - copy directly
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

        extracted_xml_path = None
        xml_type = None
        extracted_assets = []
        assets_dir = os.path.join(output_dir, assets_subdir) if assets_subdir else output_dir

        with zipfile.ZipFile(archive_path, "r") as z:
            # First pass: find the primary XML document
            xml_names = [n for n in z.namelist() if n.lower().endswith((".twb", ".tds"))]
            if not xml_names:
                raise ValueError(f"No .twb or .tds XML document found inside archive '{archive_path}'")

            primary_xml = xml_names[0]
            xml_type = "twb" if primary_xml.lower().endswith(".twb") else "tds"
            dest_name = f"original.{xml_type}" if save_as_original else os.path.basename(primary_xml)
            extracted_xml_path = os.path.join(output_dir, dest_name)

            with open(extracted_xml_path, "wb") as f:
                f.write(z.read(primary_xml))

            # Second pass: extract assets (hyper extracts, shapes, images)
            assets_dir_abs = os.path.abspath(assets_dir)
            for item in z.infolist():
                if item.filename == primary_xml or item.is_dir():
                    continue
                # Save into assets/ preserving directory structure with path traversal validation
                target_path = os.path.abspath(os.path.join(assets_dir, item.filename))
                if os.path.commonpath([assets_dir_abs, target_path]) != assets_dir_abs:
                    raise ValueError(f"Security: archive entry '{item.filename}' attempts path traversal outside destination.")
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with open(target_path, "wb") as f:
                    f.write(z.read(item.filename))
                extracted_assets.append(item.filename)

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
        """Bundle a Tableau XML file and optional assets into a .twbx or .tdsx archive.

        Args:
            xml_path: Path to the .twb or .tds XML file.
            output_archive_path: Target path for the packaged archive.
            assets_dir: Optional directory containing assets to bundle.

        Returns:
            Absolute path to the created archive.
        """
        os.makedirs(os.path.dirname(os.path.abspath(output_archive_path)), exist_ok=True)

        with zipfile.ZipFile(output_archive_path, "w", zipfile.ZIP_DEFLATED) as z:
            # Write primary XML at root of archive
            xml_arcname = os.path.basename(xml_path)
            # If named original.twb or reconstructed.twb, preserve original stem from output name
            if xml_arcname in ("original.twb", "reconstructed.twb", "packed.twb"):
                base_stem = os.path.splitext(os.path.basename(output_archive_path))[0]
                xml_arcname = f"{base_stem}.twb"
            elif xml_arcname in ("original.tds", "reconstructed.tds", "packed.tds"):
                base_stem = os.path.splitext(os.path.basename(output_archive_path))[0]
                xml_arcname = f"{base_stem}.tds"

            z.write(xml_path, arcname=xml_arcname)

            # Write assets if provided
            if assets_dir and os.path.exists(assets_dir):
                for root, _, files in os.walk(assets_dir):
                    for fname in files:
                        full_path = os.path.join(root, fname)
                        rel_path = os.path.relpath(full_path, assets_dir)
                        z.write(full_path, arcname=rel_path)

        return os.path.abspath(output_archive_path)

    @classmethod
    def bundle_datasources(
        cls,
        decompiled_dir: str,
        output_dir: str,
        assets_dir: Optional[str] = None,
    ) -> List[str]:
        """Compile each datasource found in decompiled_dir and bundle into separate .tdsx archives.

        Iterates through decompiled_dir/datasources/ (or standalone datasource.yaml),
        compiles each datasource (skipping parameters.yaml), locates matching extract assets,
        and packages each into <output_dir>/<ds_slug>_reconstructed.tdsx.

        Args:
            decompiled_dir: Directory containing decompiled specs.
            output_dir: Target directory where packaged .tdsx archives will be saved.
            assets_dir: Optional path to directory containing extracted assets.

        Returns:
            List of generated .tdsx archive paths.
        """
        import tempfile
        from .compiler import TableauCompiler
        from .logger import logger

        os.makedirs(output_dir, exist_ok=True)
        effective_assets = assets_dir
        if not effective_assets:
            candidates = [
                os.path.join(decompiled_dir, "assets"),
                os.path.join(os.path.dirname(decompiled_dir), "assets"),
                os.path.join(os.path.dirname(decompiled_dir), "unbundled"),
                os.path.join(os.path.dirname(os.path.dirname(decompiled_dir)), "unbundled"),
            ]
            for cand in candidates:
                if os.path.isdir(cand) and os.path.exists(os.path.join(cand, "Data")):
                    effective_assets = cand
                    break
                elif os.path.isdir(cand) and any(fname.endswith(".hyper") for _, _, fnames in os.walk(cand) for fname in fnames):
                    effective_assets = cand
                    break

        from .yaml_codec import load_yaml

        ds_subdir = os.path.join(decompiled_dir, "datasources")

        # Check for parameters.yaml
        params_file = os.path.join(ds_subdir, "parameters.yaml") if os.path.isdir(ds_subdir) else os.path.join(decompiled_dir, "parameters.yaml")
        available_params = []
        if os.path.isfile(params_file):
            try:
                with open(params_file, "r", encoding="utf-8") as pf:
                    p_doc = load_yaml(pf.read())
                    if isinstance(p_doc, dict):
                        available_params = p_doc.get("parameters", [])
                    elif isinstance(p_doc, list):
                        available_params = p_doc
            except Exception as e:
                logger.debug("Could not parse parameters.yaml: %s", e)

        ds_files = []
        if os.path.isdir(ds_subdir):
            for fname in sorted(os.listdir(ds_subdir)):
                if fname.endswith(".yaml") and fname != "parameters.yaml":
                    ds_files.append(os.path.join(ds_subdir, fname))
        elif os.path.isfile(os.path.join(decompiled_dir, "datasource.yaml")):
            ds_files.append(os.path.join(decompiled_dir, "datasource.yaml"))

        bundled_paths = []
        for ds_path in ds_files:
            ds_stem = os.path.splitext(os.path.basename(ds_path))[0]
            logger.debug("Compiling datasource spec: %s", ds_path)
            with open(ds_path, "r", encoding="utf-8") as f:
                ds_content = f.read()
                ds_data = load_yaml(ds_content)

            # Associate relevant parameters with this datasource
            if available_params and "parameters" not in ds_data:
                calcs = ds_data.get("calculations", {})
                formulas = []
                if isinstance(calcs, dict):
                    for c in calcs.values():
                        if isinstance(c, dict) and "formula" in c:
                            formulas.append(c["formula"])
                elif isinstance(calcs, list):
                    for c in calcs:
                        if isinstance(c, dict) and "formula" in c:
                            formulas.append(c["formula"])

                if isinstance(available_params, dict):
                    matched_dict = {}
                    for p_slug, p_info in available_params.items():
                        p_id = p_info.get("id", f"[{p_slug}]") if isinstance(p_info, dict) else f"[{p_slug}]"
                        p_lbl = p_info.get("label", p_slug) if isinstance(p_info, dict) else p_slug
                        p_inner = p_id.strip("[]")
                        is_ref = any(
                            (f"[{p_slug}]" in f or f"[{p_inner}]" in f or f"[{p_lbl}]" in f or f"[Parameters].[{p_inner}]" in f)
                            for f in formulas
                        )
                        if is_ref:
                            matched_dict[p_slug] = p_info
                    ds_data["parameters"] = matched_dict if matched_dict else available_params
                elif isinstance(available_params, list):
                    matched_params = []
                    for p in available_params:
                        if isinstance(p, dict):
                            p_name = p.get("name", "")
                            p_caption = p.get("caption", "")
                        elif isinstance(p, str):
                            p_name = p
                            p_caption = p
                        else:
                            continue
                        p_inner = p_name.strip("[]")

                        if (
                            (p_name and p_name in ds_content)
                            or (p_inner and p_inner in ds_content)
                            or (p_caption and p_caption in ds_content)
                        ):
                            matched_params.append(p)
                    ds_data["parameters"] = matched_params if matched_params else available_params

            compiler = TableauCompiler(decompiled_dir)
            xml_str = compiler.pack_datasource_data(ds_data)

            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_tds = os.path.join(tmp_dir, f"{ds_stem}.tds")
                with open(tmp_tds, "w", encoding="utf-8") as f:
                    f.write(xml_str)

                out_archive = os.path.join(output_dir, f"{ds_stem}_reconstructed.tdsx")
                archive_path = cls.bundle(tmp_tds, out_archive, assets_dir=effective_assets)
                logger.info("Successfully bundled datasource %s -> %s", ds_stem, archive_path)
                bundled_paths.append(archive_path)

        return bundled_paths
