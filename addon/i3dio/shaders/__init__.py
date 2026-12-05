"""Shader parsing, discovery and material synchronization."""

from . import registry
from .manager import SHADER_DEFAULT, ShaderManager
from .registry import get_shader_dict

__all__ = ["SHADER_DEFAULT", "ShaderManager", "get_shader_dict", "registry"]
