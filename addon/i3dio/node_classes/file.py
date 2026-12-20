import shutil
from inspect import isabstract
from pathlib import Path
from typing import ClassVar

import bpy

from .. import (
    addon_logging,
    utility,
)
from ..i3d import I3D
from .node import Node


class File(Node):
    ELEMENT_TAG: ClassVar[str] = 'File'
    NAME_FIELD_NAME: ClassVar[str] = 'filename'
    ID_FIELD_NAME: ClassVar[str] = 'fileId'

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if isabstract(cls):
            return
        if "MODHUB_FOLDER" not in cls.__dict__:
            raise TypeError(f"{cls.__name__} must define MODHUB_FOLDER")

    def __init__(self, id_: int, i3d: I3D, filepath: str):
        self.blender_path = filepath
        self.resolved_path: Path | None = None
        self.file_name = bpy.path.basename(self.blender_path)
        self._xml_element = None
        super().__init__(id_, i3d, None)

    @property
    def name(self):
        return self.resolved_path.as_posix()

    @property
    def element(self):
        return self._xml_element

    @element.setter
    def element(self, value):
        self._xml_element = value

    # The log gets to scrambled if files are referred by their full path, so just use the filename instead
    def _set_logging_output_name_field(self):
        return addon_logging.get_export_logger_for(self, object_name=self.file_name)

    def _create_xml_element(self):
        # In files, the node name attribute (filename) is also the path to the file. So this needs to be resolved
        # before creating the xml element
        self._resolve_filepath()
        super()._create_xml_element()

    def _resolve_filepath(self):
        """Resolve the exported reference and check the resource it will load."""
        i3d_folder = self.i3d.paths['i3d_folder']
        copy_files = self.i3d.settings.get('copy_files', False)
        # Without copying, references preserve the saved blend's layout at the export destination.
        reference_folder = i3d_folder if copy_files else (self.i3d.paths['blend_folder'] or i3d_folder)
        self.resolved_path, path = utility.i3d_reference(
            self.blender_path, reference_folder, game_dir=self.i3d.game_data_dir
        )
        if not (built_in := utility.is_fs_builtin_path(self.resolved_path)):
            if copy_files:
                self._copy_file(path)
                return
            path = i3d_folder / self.resolved_path

        if path is None:
            self.logger.warning(
                f"Could not verify {self.resolved_path.as_posix()!r} because the FS data folder is unavailable."
            )
        elif (
            utility.runtime_file(
                path, texture=isinstance(self, Image), game_dir=self.i3d.game_data_dir if built_in else None
            )
            is None
        ):
            self.logger.warning(f"No file found for {path!r}. The exported I3D may reference a missing file.")

        self.logger.info(f"Resolved filepath: {self.resolved_path}")

        if self.resolved_path.is_absolute():
            self.logger.warning(
                f"File {self.blender_path!r} is on another drive or share; using an absolute path in I3D."
            )

    def _copy_file(self, source_path: Path):
        i3d_folder = self.i3d.paths['i3d_folder']
        write_path_full: Path | None = None
        self.logger.info("is not an FS builtin and will be copied")

        if not source_path.is_file():
            self.logger.warning(f"File {source_path!r} does not exist, cannot copy")
            return

        match self.i3d.settings.get('file_structure', 'MODHUB'):
            case 'FLAT':
                self.logger.debug("will be copied using the 'FLAT' hierarchy structure")
                self.resolved_path = Path(source_path.name)
                write_path_full = i3d_folder / self.resolved_path
            case 'MODHUB':
                self.logger.debug("will be copied using the 'MODHUB' hierarchy structure")
                self.resolved_path = Path(type(self).MODHUB_FOLDER) / source_path.name
                write_path_full = i3d_folder / self.resolved_path
            case 'BLENDER':
                self.logger.debug("will be copied using the 'BLENDER' hierarchy structure")

                blend_dir = self.i3d.paths['blend_folder']
                if blend_dir is None:
                    self.logger.warning("Copying with the BLENDER file structure requires a saved blend file")
                    return
                relative_file_path = utility.relative_or_absolute_path(
                    source_path.parent.resolve() / source_path.name, blend_dir
                )
                if relative_file_path.is_absolute():
                    self.logger.debug(
                        "File is on another drive or share than the .blend file. "
                        "Defaulting to absolute path and no copying."
                    )
                    self.resolved_path = source_path
                    return

                parent_steps = sum(1 for part in relative_file_path.parts if part == "..")
                blender_relative_distance_limit = 3  # Limits the distance a file can be from the blend file

                if parent_steps > blender_relative_distance_limit:
                    self.logger.debug(
                        f"File exists more than {blender_relative_distance_limit} folders away from .blend file. "
                        "Defaulting to absolute path and no copying."
                    )
                    self.resolved_path = source_path
                    return

                self.resolved_path = relative_file_path
                write_path_full = i3d_folder / relative_file_path

        if write_path_full is None:
            self.logger.warning("Could not resolve write path for file %r", self.blender_path)
            return

        write_path_full = write_path_full.resolve(strict=False)
        write_directory = write_path_full.parent

        if write_path_full == source_path.resolve(strict=False):
            self.logger.debug("Source and destination paths are the same, no need to copy")
            return

        if self.i3d.settings.get('overwrite_files', False) or not write_path_full.exists():
            write_directory.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy(source_path, write_path_full)
            except shutil.SameFileError:
                pass
            else:
                self.logger.info(f"copied to {write_path_full!r}")
        else:
            self.logger.debug("File already in correct path relative to i3d file and overwrite is turned off")


class Image(File):
    MODHUB_FOLDER = 'textures'


class Shader(File):
    MODHUB_FOLDER = 'shaders'


class Reference(File):
    MODHUB_FOLDER = 'assets'
