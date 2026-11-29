from pathlib import Path

import bpy
from bpy.app.handlers import load_post, persistent

from ..addon_logging import addon_logger
from ..utility import get_fs_data_path
from .parser import ShaderDict, load_shaders_from_directory

logger = addon_logger.getChild("shader_parser")


SHADERS_GAME: ShaderDict = {}
SHADERS_CUSTOM: ShaderDict = {}


def get_shader_dict(use_custom: bool = False) -> ShaderDict:
    return SHADERS_CUSTOM if use_custom else SHADERS_GAME


def populate_game_shaders() -> None:
    SHADERS_GAME.clear()

    shader_dir = get_fs_data_path(as_path=True) / 'shaders'
    if shader_dir.is_dir():
        SHADERS_GAME.update(load_shaders_from_directory(shader_dir))
    else:
        logger.warning("Game shader directory does not exist: %s", shader_dir)
    logger.info("Loaded %d game shaders", len(SHADERS_GAME))


def populate_custom_shaders() -> None:
    SHADERS_CUSTOM.clear()

    try:
        loaded_paths: set[Path] = set()
        for scene in bpy.data.scenes:
            for entry in scene.i3dio.custom_shader_folders:
                path = Path(bpy.path.abspath(entry.path))
                if path in loaded_paths:
                    continue
                loaded_paths.add(path)
                if path.is_dir():
                    SHADERS_CUSTOM.update(load_shaders_from_directory(path))
                else:
                    logger.warning("Custom shader folder does not exist: %s", entry.path)
    except Exception:
        logger.exception("Error reading custom shader folders")
    logger.info("Loaded %d custom shaders", len(SHADERS_CUSTOM))


@persistent
def populate_shader_cache_handler(_dummy) -> None:
    populate_game_shaders()
    populate_custom_shaders()


def register() -> None:
    if populate_shader_cache_handler not in load_post:
        load_post.append(populate_shader_cache_handler)


def unregister() -> None:
    if populate_shader_cache_handler in load_post:
        load_post.remove(populate_shader_cache_handler)
