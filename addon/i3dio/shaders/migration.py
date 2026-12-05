from pathlib import Path

import bpy
from bpy.app.handlers import persistent

from ..utility import get_fs_data_path
from .registry import get_shader_dict

OLD_TO_NEW_VARIATIONS = {
    'secondUV_colorMask': 'vmaskUV2',
    'secondUV': 'vmaskUV2',
    'Decal': 'vmaskUV2',
    'Decal_colorMask': 'vmaskUV2',
    'Decal_normalThirdUV': 'vmaskUV2_normalUV3',
    'Decal_normalThirdUV_colorMask': 'vmaskUV2_normalUV3',
    'uvScroll': 'uvTransform',
    'uvScroll_colorMask': 'uvTransform',
    'uvRotate': 'uvTransform',
    'uvRotate_colorMask': 'uvTransform',
    'uvScale': 'uvTransform',
    'uvScale_colorMask': 'uvTransform',
    'Decal_uvScroll': 'uvTransform_vmaskUV2',
    'tirePressureDeformation': 'tirePressureDeformation',
    'tirePressureDeformation_secondUV': 'tirePressureDeformation_vmaskUV2',
    'motionPathRubber': 'motionPathRubber',
    'motionPathRubber_secondUV_colorMask': 'motionPathRubber_vmaskUV2',
    'motionPath': 'motionPath',
    'motionPath_secondUV_colorMask': 'motionPath_vmaskUV2',
    'vtxRotate_colorMask': 'vtxRotate',
    'vtxRotate': 'vtxRotate',
    'meshScroll': 'meshScroll',
    'meshScroll_colorMask': 'meshScroll',
    'rim': 'rim',
    'rim_colorMask': 'rim',
    'rim_numberOfStatics_colorMask': 'rim_numberOfStatics',
    'rimDual_colorMask': 'rimDual_numberOfStatics',
    'hubDual_colorMask': 'hubDual',
    'windBend': 'windBend',
    'windBend_colorMask': 'windBend',
    'windBend_colorMask_vtxColor': 'windBend_vtxColor',
    'windBend_vtxColor_Decal': 'windBend_vtxColor_vmaskUV2',
    'windBend_vtxColor_Decal_colorMask': 'windBend_vtxColor_vmaskUV2',
    'shaking_colorMask': 'shaking',
    'shaking_colorMask_Decal': 'shaking_vmaskUV2',
    'jiggling_colorMask': 'jiggling',
    'cableTrayChain_colorMask': 'cableTrayChain',
    'localCatmullRom': 'localCatmullRom_uvTransform',
    'localCatmullRom_colorMask': 'localCatmullRom_uvTransform',
    'localCatmullRom_colorMask_uvScale': 'localCatmullRom_uvTransform',
    'reflector_colorMask': 'reflector',
    'backLight_colorMask': 'backLight',
}
OLD_TO_NEW_PARAMETERS = {
    'morphPosition': 'morphPos',
    'scrollPosition': 'scrollPos',
    'blinkOffset': 'blinkMulti',
    'offsetUV': 'offsetUV',
    'uvCenterSize': 'uvCenterSize',
    'uvScale': 'uvScale',
    'lengthAndRadius': 'lengthAndRadius',
    'widthAndDiam': 'widthAndDiam',
    'connectorPos': 'connectorPos',
    'numberOfStatics': 'numberOfStatics',
    'connectorPosAndScale': 'connectorPosAndScale',
    'lengthAndDiameter': 'lengthAndDiameter',
    'backLightScale': 'backLightScale',
    'amplFreq': 'amplFreq',
    'shaking': 'shaking',
    'rotationAngle': 'rotationAngle',
    'directionBend': 'directionBend',
    'controlPointAndLength': 'controlPointAndLength',
}
OLD_TO_NEW_CUSTOM_TEXTURES = {'mTrackArray': 'trackArray'}
COLOR_MASK_VARIATIONS = ("colormask", "staticlight", "tirepressuredeformation")
DEBUG = True


def _print(message: str) -> None:
    if DEBUG:
        print(message)


def migrate_variation(i3d_attrs, old_variation_name: str, is_incompatible_vehicle_shader: bool) -> None:
    """Migrates the variation name and assigns it to the new property."""
    if not old_variation_name:
        return
    new_variation = old_variation_name
    if is_incompatible_vehicle_shader:
        # For all vehicleShader variations that is not part of colorMask, we can safely convert with this check
        new_variation = OLD_TO_NEW_VARIATIONS.get(old_variation_name, old_variation_name)

    if new_variation in i3d_attrs.shader_variations:
        i3d_attrs.shader_variation_name = new_variation
    else:
        _print(f"[Migration] Variation '{new_variation}' not found for shader '{i3d_attrs.shader_name}'.")


def migrate_and_apply_parameters(new_mat_attrs, old_mat_attrs) -> None:
    """
    Migrates all user-defined parameters from an old material to a new one.
    - Handles "old-old" legacy data from 'shader_parameters' (list of dicts).
    - Handles "new-old" legacy data from 'shader_material_params' (collection).
    - Translates old parameter names to new ones using OLD_TO_NEW_PARAMETERS.
    """
    new_params_collection = new_mat_attrs.shader_material_params
    params_to_migrate = {}

    # Gather all parameters to migrate
    if 'shader_parameters' in old_mat_attrs:
        # "Old-Old" Legacy (from the list of dicts)
        for old_param in old_mat_attrs.get('shader_parameters', []):
            if name := old_param.get('name'):
                value = next(
                    (
                        old_param.get(k)
                        for k in ('data_float_4', 'data_float_3', 'data_float_2', 'data_float_1')
                        if k in old_param
                    ),
                    None,
                )
                if value is not None:
                    if isinstance(value, (float, int)):
                        value = [float(value)]
                    elif isinstance(value, (list, tuple)):
                        value = [float(v) for v in value]
                    params_to_migrate[name] = value

    elif 'shader_material_params' in old_mat_attrs:
        # Iterate over the keys (the parameter names) of the collection.
        for param_name in old_mat_attrs.shader_material_params.keys():
            param_value = old_mat_attrs.shader_material_params[param_name]
            params_to_migrate[param_name] = param_value

    if not params_to_migrate:
        return  # No parameters to migrate

    for old_name, old_value in params_to_migrate.items():
        new_name = OLD_TO_NEW_PARAMETERS.get(old_name, old_name)
        if new_name in new_params_collection:
            try:
                target_param = new_params_collection[new_name]
                expected_length = len(target_param)
                value_to_assign = list(old_value)
                sliced_value = value_to_assign[:expected_length]
                print(
                    f"[Migration] Migrating '{old_name}' -> '{new_name}'. "
                    f"Original value: {value_to_assign} (len {len(value_to_assign)}), "
                    f"Target length: {expected_length}, "
                    f"Assigned: {sliced_value}"
                )
                new_params_collection[new_name] = sliced_value
            except (TypeError, ValueError, KeyError, AttributeError) as e:
                _print(f"[Migration] Could not apply param '{old_name}' as '{new_name}': {e}")


def migrate_material_parameters(target_attrs, source_attrs=None) -> None:
    """
    Migrates parameters from the legacy 'shader_parameters' collection
    to the new 'shader_material_params' collection.
    This function also cleans up the old collection.
    """
    if source_attrs is None:
        source_attrs = target_attrs
    if not (old_params := source_attrs.get('shader_parameters')):
        return
    new_params_collection = target_attrs.shader_material_params
    for old_param in old_params:
        if (old_name := old_param.get('name')) is None:
            continue
        if (new_name := OLD_TO_NEW_PARAMETERS.get(old_name, old_name)) not in new_params_collection:
            continue

        value = None
        for key, length in {'data_float_1': 1, 'data_float_2': 2, 'data_float_3': 3, 'data_float_4': 4}.items():
            if key in old_param:
                data = old_param[key]
                if isinstance(data, (float, int)):
                    value = [float(data)]
                else:
                    value = [float(v) for v in data]
                value = (value + [0.0] * length)[:length]
                break
        if value is None:
            continue
        try:
            target_param = new_params_collection[new_name]
            expected_length = len(target_param)
            value_to_assign = list(value)
            sliced_value = value_to_assign[:expected_length]
            new_params_collection[new_name] = sliced_value
        except (TypeError, ValueError, KeyError) as e:
            _print(f"[Migration] Could not set param '{new_name}': {e}")
    # Always remove the old collection after migration to prevent leftover legacy data.
    if 'shader_parameters' in target_attrs:
        del target_attrs['shader_parameters']


def migrate_material_textures(target_attrs, source_attrs=None) -> None:
    """
    Migrates textures from the legacy 'shader_textures' collection
    to the new 'shader_material_textures' collection.
    This function also cleans up the old collection.
    """
    if source_attrs is None:
        source_attrs = target_attrs
    if not (old_textures := source_attrs.get('shader_textures')):
        return
    new_textures_collection = target_attrs.get('shader_material_textures')
    for old_tex in old_textures:
        if (old_name := old_tex.get('name')) is None:
            continue
        new_name = OLD_TO_NEW_CUSTOM_TEXTURES.get(old_name, old_name)
        target_tex_slot = next((t for t in new_textures_collection if t.name == new_name), None)
        if target_tex_slot:
            old_source_path = old_tex.get('source', '')
            # Only overwrite if the user had set a custom path
            if old_source_path and old_source_path != target_tex_slot.default_source:
                target_tex_slot.source = old_source_path
    # Always remove the old collection after migration to prevent leftover legacy data.
    if 'shader_textures' in target_attrs:
        del target_attrs['shader_textures']


def detect_fs_version(path_str: str) -> str | None:
    """Extracts FS version ('19', '22', '25') from the path string, if present."""
    return next((v for v in ("19", "22", "25") if v in path_str), None)


def is_version_compatible(old_ver: str | None, current_ver: str | None) -> bool:
    """Check if the old shader version is compatible with the current version (only relevant for vehicleShader).
    Compatibility rules:
    - Version 19 and 22 are compatible with 22.
    - Version 25 is only compatible with 25.
    """
    if old_ver == current_ver:
        return True
    if current_ver == "22" and old_ver in ("19", "22"):
        return True
    return False


@persistent
def migrate_old_shader_format(file) -> None:
    # Old -> new property names:
    # source -> shader_name
    # variation -> shader_variation_name
    # shader_parameters -> shader_material_params
    # shader_textures -> shader_material_textures
    fs_data_path = get_fs_data_path()
    if not file or not fs_data_path:
        return
    _print(f"[ShaderUpgrade] Handling old shader format for: {file}")

    for mat in bpy.data.materials:
        i3d_attr = mat.i3d_attributes
        if not (old_source := i3d_attr.get('source')) or not old_source.endswith('.xml'):
            continue  # No old source, nothing to do

        old_shader_path = Path(bpy.path.abspath(old_source))
        old_shader_stem = old_shader_path.stem
        old_version = detect_fs_version(str(old_shader_path))
        current_version = detect_fs_version(fs_data_path)
        version_compatible = is_version_compatible(old_version, current_version)

        if not old_shader_stem:
            continue  # No shader, nothing to do

        old_variation_name = ""
        if (old_variation_index := i3d_attr.get('variation')) is not None and (
            old_variations := i3d_attr.get('variations')
        ) is not None:
            if 0 <= old_variation_index < len(old_variations):
                old_variation_name = old_variations[old_variation_index].get('name')
            del i3d_attr['variation']  # Remove old variation index
            del i3d_attr['variations']  # Remove old variations list

        if any(old_shader_path == s.path for s in get_shader_dict().values()):
            _print(f"[ShaderUpgrade] Found game shader: {old_shader_stem} through path match")
            i3d_attr.shader_name = old_shader_stem
        elif old_shader_stem in get_shader_dict():  # Check if the shader name matches any of the game shaders
            # Special handling for incompatible vehicleShaders
            if old_shader_stem == "vehicleShader" and not version_compatible:
                _print("[ShaderUpgrade] Skipping vehicleShader")
                # Store old variation name to be handled later
                i3d_attr['temp_old_variation_name'] = old_variation_name
                continue
            # For all other game shaders, proceed
            _print(f"[ShaderUpgrade] Found game shader: {old_shader_stem} by name. Old variation: {old_variation_name}")
            i3d_attr.shader_name = old_shader_stem
        elif old_shader_path.exists():  # We have to assume this is a custom shader
            _print(f"[ShaderUpgrade] Found custom shader: {old_shader_stem} through path match to directory")
            if old_shader_stem not in get_shader_dict(True):
                shader_folder_item = bpy.context.scene.i3dio.custom_shader_folders.add()
                shader_folder_item.name = old_shader_path.parent.stem
                shader_folder_item.path = str(old_shader_path.parent)
            i3d_attr.use_custom_shaders = True
            i3d_attr.shader_name = old_shader_stem
        else:  # No shader found
            _print(f"[ShaderUpgrade] No shader found for: {old_shader_stem}")
            continue  # No shader found, nothing to do
        del i3d_attr['source']  # New shader is set, remove old source

        is_incompatible_vehicle = old_shader_stem == "vehicleShader" and not version_compatible
        migrate_variation(i3d_attr, old_variation_name, is_incompatible_vehicle)
        migrate_material_parameters(i3d_attr)
        migrate_material_textures(i3d_attr)
