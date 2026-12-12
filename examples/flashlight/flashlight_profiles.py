#
# Copyright (c) 2025 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

from __future__ import annotations

import copy
import json
import math
import os

import spear

import camera_calibration


DEFAULT_PROFILE_FILE = os.path.realpath(os.path.join(os.path.dirname(__file__), "flashlight_profiles.json"))
NUMERIC_PROFILE_FIELDS = (
    "intensity",
    "attenuation_radius",
    "indirect_lighting_intensity",
    "inner_cone_angle",
    "outer_cone_angle",
    "source_radius",
    "soft_source_radius",
    "contact_shadow_length",
)
BOOLEAN_PROFILE_FIELDS = (
    "cast_shadows",
    "cast_dynamic_shadows",
    "contact_shadows",
    "use_inverse_squared_falloff",
)
CLI_FLAG_BY_FIELD = {
    "intensity_units": "--flashlight-intensity-units",
    "volumetric_scattering_intensity": "--flashlight-volumetric-scattering",
    "intensity": "--intensity",
    "attenuation_radius": "--attenuation-radius",
    "indirect_lighting_intensity": "--indirect-lighting-intensity",
    "inner_cone_angle": "--inner-cone-angle",
    "outer_cone_angle": "--outer-cone-angle",
    "source_radius": "--source-radius",
    "soft_source_radius": "--soft-source-radius",
    "contact_shadow_length": "--contact-shadow-length",
    "cast_shadows": ("--enable-flashlight-shadows", "--disable-flashlight-shadows"),
    "cast_dynamic_shadows": ("--enable-flashlight-dynamic-shadows", "--disable-flashlight-dynamic-shadows"),
    "contact_shadows": ("--enable-flashlight-contact-shadows", "--disable-flashlight-contact-shadows"),
    "use_inverse_squared_falloff": ("--enable-flashlight-inverse-square", "--disable-flashlight-inverse-square"),
}


def add_flashlight_profile_args(parser):
    parser.add_argument("--flashlight-intensity-units", dest="intensity_units",
                        choices=("Unitless", "Candelas", "Lumens"), default=None)
    parser.add_argument("--flashlight-volumetric-scattering", dest="volumetric_scattering_intensity",
                        type=float, default=None)
    parser.add_argument("--flashlight-profile", default=None)
    parser.add_argument("--flashlight-profile-file", default=DEFAULT_PROFILE_FILE)
    shadow_group = parser.add_mutually_exclusive_group()
    shadow_group.add_argument("--enable-flashlight-shadows", dest="cast_shadows", action="store_true", default=None)
    shadow_group.add_argument("--disable-flashlight-shadows", dest="cast_shadows", action="store_false")
    dynamic_shadow_group = parser.add_mutually_exclusive_group()
    dynamic_shadow_group.add_argument("--enable-flashlight-dynamic-shadows", dest="cast_dynamic_shadows", action="store_true", default=None)
    dynamic_shadow_group.add_argument("--disable-flashlight-dynamic-shadows", dest="cast_dynamic_shadows", action="store_false")
    contact_shadow_group = parser.add_mutually_exclusive_group()
    contact_shadow_group.add_argument("--enable-flashlight-contact-shadows", dest="contact_shadows", action="store_true", default=None)
    contact_shadow_group.add_argument("--disable-flashlight-contact-shadows", dest="contact_shadows", action="store_false")
    inverse_square_group = parser.add_mutually_exclusive_group()
    inverse_square_group.add_argument("--enable-flashlight-inverse-square", dest="use_inverse_squared_falloff", action="store_true", default=None)
    inverse_square_group.add_argument("--disable-flashlight-inverse-square", dest="use_inverse_squared_falloff", action="store_false")
    parser.add_argument("--contact-shadow-length", type=float, default=None)


def get_explicit_cli_flags(argv):
    return {
        arg.split("=", 1)[0]
        for arg in argv
        if arg.startswith("--")
    }


def load_profile_document(profile_file):
    with open(profile_file, "r", encoding="utf-8") as f:
        document = json.load(f)
    if not isinstance(document, dict):
        raise ValueError("Flashlight profile file must contain a JSON object.")
    if document.get("schema_version") != "1.0.0":
        raise ValueError("Flashlight profile file schema_version must be 1.0.0.")
    if not isinstance(document.get("profiles"), dict) or not document["profiles"]:
        raise ValueError("Flashlight profile file must contain a non-empty profiles object.")
    default_profile = document.get("default_profile")
    if not isinstance(default_profile, str) or default_profile not in document["profiles"]:
        raise ValueError("Flashlight profile file default_profile must name an existing profile.")
    return document


def parse_finite_float(value, context, *, minimum=None, exclusive_minimum=False):
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{context} must be a finite number.") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{context} must be a finite number.")
    if minimum is not None:
        if exclusive_minimum and parsed <= minimum:
            raise ValueError(f"{context} must be greater than {minimum}.")
        if not exclusive_minimum and parsed < minimum:
            raise ValueError(f"{context} must be greater than or equal to {minimum}.")
    return parsed


def compute_outer_cone_angle_from_beam(beam):
    if not isinstance(beam, dict):
        raise ValueError("Flashlight profile beam must be an object.")
    diameter = parse_finite_float(beam.get("diameter"), "Flashlight profile beam diameter", minimum=0.0, exclusive_minimum=True)
    distance = parse_finite_float(beam.get("distance"), "Flashlight profile beam distance", minimum=0.0, exclusive_minimum=True)
    units = beam.get("units", "unitless")
    if not isinstance(units, str) or not units:
        raise ValueError("Flashlight profile beam units must be a non-empty string.")
    return math.degrees(math.atan((diameter * 0.5) / distance))


def normalize_profile(profile_name, profile):
    if not isinstance(profile, dict):
        raise ValueError(f"Flashlight profile {profile_name} must be an object.")
    normalized = copy.deepcopy(profile)
    normalized.setdefault("intensity_units", "Unitless")
    normalized.setdefault("volumetric_scattering_intensity", 1.0)
    if normalized["intensity_units"] not in ("Unitless", "Candelas", "Lumens"):
        raise ValueError("Flashlight intensity_units must be Unitless, Candelas, or Lumens.")
    normalized["volumetric_scattering_intensity"] = parse_finite_float(
        normalized["volumetric_scattering_intensity"], "volumetric scattering intensity", minimum=0.)
    if "outer_cone_angle" not in normalized:
        if "beam" not in normalized:
            raise ValueError(f"Flashlight profile {profile_name} must define outer_cone_angle or beam.")
        normalized["outer_cone_angle"] = compute_outer_cone_angle_from_beam(normalized["beam"])
    for field in NUMERIC_PROFILE_FIELDS:
        if field not in normalized:
            raise ValueError(f"Flashlight profile {profile_name} is missing {field}.")
        minimum = 0.0
        exclusive = field == "attenuation_radius"
        normalized[field] = parse_finite_float(
            normalized[field],
            f"Flashlight profile {profile_name} {field}",
            minimum=minimum,
            exclusive_minimum=exclusive)
    if normalized["outer_cone_angle"] < normalized["inner_cone_angle"]:
        raise ValueError(f"Flashlight profile {profile_name} outer_cone_angle must be >= inner_cone_angle.")
    for field in BOOLEAN_PROFILE_FIELDS:
        if field == "use_inverse_squared_falloff" and field not in normalized:
            normalized[field] = False
        if field not in normalized:
            raise ValueError(f"Flashlight profile {profile_name} is missing {field}.")
        if not isinstance(normalized[field], bool):
            raise ValueError(f"Flashlight profile {profile_name} {field} must be a JSON boolean.")
    return normalized


def field_was_explicit(field, explicit_flags):
    flags = CLI_FLAG_BY_FIELD[field]
    if isinstance(flags, tuple):
        return any(flag in explicit_flags for flag in flags)
    return flags in explicit_flags


def apply_profile_to_args(args, argv):
    explicit_flags = get_explicit_cli_flags(argv)
    document = load_profile_document(args.flashlight_profile_file)
    # clid_collection_60_full is intentionally the global default. An explicit
    # named profile remains authoritative and keeps that profile's own semantics.
    profile_name = args.flashlight_profile or document["default_profile"]
    profiles = document["profiles"]
    if profile_name not in profiles:
        raise ValueError(f"Unknown flashlight profile: {profile_name}")
    profile = normalize_profile(profile_name=profile_name, profile=profiles[profile_name])

    for field in NUMERIC_PROFILE_FIELDS + BOOLEAN_PROFILE_FIELDS + ("intensity_units", "volumetric_scattering_intensity"):
        if getattr(args, field, None) is None or not field_was_explicit(field, explicit_flags):
            setattr(args, field, profile[field])

    args.volumetric_scattering_intensity = parse_finite_float(
        args.volumetric_scattering_intensity, "volumetric scattering intensity", minimum=0.)
    if args.intensity_units != "Unitless" and not args.use_inverse_squared_falloff:
        raise ValueError("Physical flashlight units require inverse-square falloff.")

    args.flashlight_profile = profile_name
    args.flashlight_profile_desc = {
        "profile_file": os.path.realpath(args.flashlight_profile_file),
        "profile_name": profile_name,
        "profile": profile,
        "explicit_cli_flags": sorted(explicit_flags),
    }
    return args


def get_resolved_flashlight_settings(args):
    settings = {
        "profile_file": os.path.realpath(args.flashlight_profile_file),
        "profile_name": args.flashlight_profile,
        "intensity": float(args.intensity),
        "intensity_units": getattr(args, "intensity_units", "Unitless"),
        "volumetric_scattering_intensity": float(getattr(args, "volumetric_scattering_intensity", 1.0)),
        "attenuation_radius": float(args.attenuation_radius),
        "indirect_lighting_intensity": float(args.indirect_lighting_intensity),
        "inner_cone_angle": float(args.inner_cone_angle),
        "outer_cone_angle": float(args.outer_cone_angle),
        "source_radius": float(args.source_radius),
        "soft_source_radius": float(args.soft_source_radius),
        "cast_shadows": bool(args.cast_shadows),
        "cast_dynamic_shadows": bool(args.cast_dynamic_shadows),
        "contact_shadows": bool(args.contact_shadows),
        "use_inverse_squared_falloff": bool(args.use_inverse_squared_falloff),
        "contact_shadow_length": float(args.contact_shadow_length),
    }
    settings["cone_semantics"] = {
        "unreal_inner_half_angle_degrees": settings["inner_cone_angle"],
        "unreal_outer_half_angle_degrees": settings["outer_cone_angle"],
        "inner_full_cone_fov_degrees": settings["inner_cone_angle"] * 2.0,
        "outer_full_cone_fov_degrees": settings["outer_cone_angle"] * 2.0,
        "inner_cone_role": "fully-bright-core-boundary",
        "outer_cone_role": "outer-support-cutoff",
        "note": (
            "Unreal spotlight InnerConeAngle is the fully bright core half-angle; "
            "OuterConeAngle is the outer cutoff half-angle."),
    }
    return settings


def get_camera_light_coverage(camera_model, args):
    return camera_calibration.centered_cone_coverage(
        hfov_degrees=camera_model["effective_hfov_degrees"],
        vfov_degrees=camera_model["effective_vfov_degrees"],
        inner_half_angle_degrees=float(args.inner_cone_angle),
        outer_half_angle_degrees=float(args.outer_cone_angle))


def _get_spear_unreal_function_names(obj):
    """Return cached reflected names without invoking UnrealObject.__getattr__."""
    if not isinstance(obj, spear.UnrealObject):
        return None
    try:
        derived_state = object.__getattribute__(obj, "derived_state")
    except (AttributeError, TypeError):
        return set()
    if not isinstance(derived_state, dict):
        return set()
    unqualified = derived_state.get("unqualified_function_descs")
    qualified = derived_state.get("qualified_function_descs")
    if not isinstance(unqualified, dict) or not isinstance(qualified, dict):
        return set()
    return set(unqualified) | set(qualified)


UE55_REFLECTED_FUNCTION_INPUTS = {
    "SetIntensityUnits": frozenset(("NewIntensityUnits",)),
    "SetVolumetricScatteringIntensity": frozenset(("NewIntensity",)),
    # UE 5.5 Engine headers audited for the viewport and planar command paths.
    "ConsoleCommand": frozenset(("Command", "bWriteToLog")),
    "ExecuteConsoleCommand": frozenset(("Command", "SpecificPlayer")),
    "GetActorLocation": frozenset(),
    "GetActorRotation": frozenset(),
    "GetActorScale3D": frozenset(),
    "GetCameraLocation": frozenset(),
    "GetCameraRotation": frozenset(),
    "GetFOVAngle": frozenset(),
    "GetMaterial": frozenset(("ElementIndex",)),
    "GetRuntimeAlwaysPersistRenderingState": frozenset(),
    "GetRuntimeCameraCutThisFrame": frozenset(),
    "GetRuntimeCLIDIsolationShowFlagsConfigured": frozenset(),
    "ConfigureCLIDRawLinearCapture": frozenset(),
    "ConfigureLumenRawLinearCapture": frozenset(),
    "ConfigureCalibratedOffAxisProjection": frozenset({
        "FxPixels", "FyPixels", "CxPixels", "CyPixels", "ImageWidth", "ImageHeight", "NearPlaneCm"}),
    "GetRuntimeCalibratedOffAxisProjectionValid": frozenset(),
    "GetRuntimeEffectiveProjectionMatrixCsv": frozenset(),
    "GetRuntimeEffectiveProjectionWidth": frozenset(),
    "GetRuntimeEffectiveProjectionHeight": frozenset(),
    "SetCaptureWorldPaused": frozenset({"Paused"}),
    "GetRuntimeCaptureWorldPaused": frozenset(),
    "GetRuntimeCaptureWorldTimeSeconds": frozenset(),
    "PrepareCLIDCapture": frozenset(("CaptureTransactionIdentity",)),
    "PrepareCLIDRenderOnlyCapture": frozenset(("CaptureTransactionIdentity",)),
    "CompleteCLIDRenderOnlyCapture": frozenset(),
    "GetRuntimeCompletedCaptureHasPixels": frozenset(),
    "GetRuntimeCLIDRawConfigurationValid": frozenset(),
    "GetRuntimeLumenRawConfigurationValid": frozenset(),
    "GetRuntimeLumenRawViewObserved": frozenset(),
    "GetRuntimeReadPixelData": frozenset(),
    "GetRuntimeCaptureSourceDeclaration": frozenset(),
    "GetRuntimeRenderTargetFormatDeclaration": frozenset(),
    "GetRuntimePixelFormatDeclaration": frozenset(),
    "GetRuntimeChannelDataTypeDeclaration": frozenset(),
    "GetRuntimeNumChannelsPerPixel": frozenset(),
    "GetRuntimeRenderTargetSRGB": frozenset(),
    "GetRuntimeRenderTargetForceLinearGamma": frozenset(),
    "GetRuntimeRenderTargetGamma": frozenset(),
    "GetRuntimeOverrideTextureRenderTargetFormat": frozenset(),
    "GetRuntimeOverrideTextureRenderTargetSRGB": frozenset(),
    "GetRuntimeOverrideTextureRenderTargetForceLinearGamma": frozenset(),
    "GetRuntimeOverrideTextureRenderTargetGamma": frozenset(),
    "GetRuntimeUseSceneViewExtension": frozenset(),
    "GetRuntimeCaptureEveryFrame": frozenset(),
    "GetRuntimeCaptureOnMovement": frozenset(),
    "GetRuntimePostProcessBlendWeight": frozenset(),
    "GetRuntimeBufferingModeDeclaration": frozenset(),
    "GetRuntimePreExposureDisabled": frozenset(),
    "GetRuntimeManualExposureConfigured": frozenset(),
    "GetRuntimePostProcessConfigurationIntentValid": frozenset(),
    "GetRuntimeTemporalStateDisabled": frozenset(),
    "GetRuntimeReadbackRowPitchBytes": frozenset(),
    "GetRuntimeReadbackBufferHeight": frozenset(),
    "GetRuntimeReadbackOrientationDeclaration": frozenset(),
    "GetRuntimeEngineFrameIdentity": frozenset(),
    "GetRuntimeCaptureSerial": frozenset(),
    "GetRuntimeCaptureTransactionIdentity": frozenset(),
    "GetRuntimeCameraCutAppliedToCompletedCapture": frozenset(),
    "GetRuntimeCapturePreExposure": frozenset(),
    "GetRuntimeCaptureExposureScale": frozenset(),
    "GetRuntimeDynamicGlobalIlluminationDisabled": frozenset(),
    "GetRuntimeFOVAngle": frozenset(),
    "GetRuntimeHeight": frozenset(),
    "GetRuntimeReflectionDisabled": frozenset(),
    "GetRuntimeWidth": frozenset(),
    "GetSpotLightIntensity": frozenset(("SpotLightComponent",)),
    "GetSpotLightInnerConeAngle": frozenset(("SpotLightComponent",)),
    "GetSpotLightOuterConeAngle": frozenset(("SpotLightComponent",)),
    "K2_GetActorLocation": frozenset(),
    "K2_GetActorRotation": frozenset(),
    "RecaptureSky": frozenset(),
    "SetCastShadow": frozenset(("NewCastShadow",)),
    "SetCastShadows": frozenset(("bNewValue",)),
    "SetCollisionEnabled": frozenset(("NewType",)),
    "SetFOV": frozenset(("NewFOV",)),
    "SetFogDensity": frozenset(("Value",)),
    "SetIndirectLightingIntensity": frozenset(("NewIntensity",)),
    "SetIntensity": frozenset(("NewIntensity",)),
    "SetSoftSourceRadius": frozenset(("bNewValue",)),
    "SetSourceRadius": frozenset(("bNewValue",)),
    "SetStartDistance": frozenset(("Value",)),
    "SetUseInverseSquaredFalloff": frozenset(("bNewValue",)),
    "SetVisibility": frozenset(("bNewVisibility", "bPropagateToChildren")),
    "ConfigureCLIDIsolation": frozenset(),
}


def has_proven_ue55_reflected_signature(method_name, kwargs):
    """Only allow SPEAR calls whose supplied names were audited against UE 5.5."""
    input_names = UE55_REFLECTED_FUNCTION_INPUTS.get(method_name)
    return input_names is not None and set(kwargs).issubset(input_names)


def try_call_method(obj, method_name, **kwargs):
    if obj is None:
        return False
    unreal_function_names = _get_spear_unreal_function_names(obj)
    if unreal_function_names is not None:
        if method_name not in unreal_function_names:
            return False
        if not has_proven_ue55_reflected_signature(method_name, kwargs):
            return False
        try:
            call = object.__getattribute__(obj, "call")
            call(function_name=method_name, args=kwargs)
            return True
        except Exception:
            return False

    method = getattr(obj, method_name, None)
    if method is None:
        call = getattr(obj, "call", None)
        if call is None:
            return False
        try:
            call(method_name, args=kwargs)
        except Exception:
            return False
        return True
    try:
        method(**kwargs)
    except TypeError:
        try:
            method(*kwargs.values())
        except Exception:
            return False
    except Exception:
        return False
    return True


def try_call_any_method(obj, method_name, value):
    for key in ("bNewValue", "NewValue", "Value", "bEnabled", "Enabled"):
        if try_call_method(obj, method_name, **{key: value}):
            return True
    return False


def try_set_reflected_property(obj, property_names, value):
    if isinstance(obj, spear.UnrealObject):
        return False

    for property_name in property_names:
        set_editor_property = getattr(obj, "set_editor_property", None)
        if set_editor_property is not None:
            try:
                set_editor_property(property_name, value)
                get_editor_property = getattr(obj, "get_editor_property", None)
                if get_editor_property is None or get_editor_property(property_name) == value:
                    return True
            except Exception:
                pass

        properties = getattr(obj, "__dict__", None)
        if isinstance(properties, dict) and property_name in properties:
            try:
                setattr(obj, property_name, value)
                if getattr(obj, property_name) == value:
                    return True
            except Exception:
                pass

    return False


def try_get_reflected_property(obj, property_names):
    if isinstance(obj, spear.UnrealObject):
        return False, None

    for property_name in property_names:
        get_editor_property = getattr(obj, "get_editor_property", None)
        if get_editor_property is not None:
            try:
                return True, get_editor_property(property_name)
            except Exception:
                pass
        if hasattr(obj, property_name):
            try:
                return True, getattr(obj, property_name)
            except Exception:
                pass
    return False, None


def apply_spot_light_inverse_square_controls(spot_light_component, args):
    state = {
        "requested": bool(args.use_inverse_squared_falloff),
        "method_set": False,
        "property_set": False,
        "applied": False,
    }
    # Legacy profiles retain the engine's defaults. Physical profiles declare
    # both units and fog coupling so intensity does not silently change meaning.
    units = getattr(args, "intensity_units", "Unitless")
    scattering = float(getattr(args, "volumetric_scattering_intensity", 1.0))
    if units != "Unitless" or scattering != 1.0:
        state["photometry"] = {"intensity_units": units, "volumetric_scattering_intensity": scattering}
    if units != "Unitless":
        if not try_call_method(spot_light_component, "SetIntensityUnits", NewIntensityUnits=units):
            raise RuntimeError("Could not apply declared physical flashlight units.")
    if scattering != 1.0:
        if not try_call_method(spot_light_component, "SetVolumetricScatteringIntensity", NewIntensity=scattering):
            raise RuntimeError("Could not apply flashlight volumetric scattering intensity.")
    if "photometry" in state and isinstance(spot_light_component, spear.UnrealObject):
        actual_units = spot_light_component.get_property_value("IntensityUnits", as_value=True)
        actual_scattering = spot_light_component.get_property_value("VolumetricScatteringIntensity", as_value=True)
        if actual_units != units or not math.isclose(float(actual_scattering), scattering, abs_tol=1.e-6):
            raise RuntimeError("Flashlight photometry readback disagrees with requested settings.")
        state["photometry"]["runtime_readback"] = {"intensity_units": actual_units,
                                                   "volumetric_scattering_intensity": actual_scattering}
    value = bool(args.use_inverse_squared_falloff)
    for method_name in (
            "SetUseInverseSquaredFalloff",
            "SetUseInverseSquareFalloff",
            "SetInverseSquaredFalloff"):
        if try_call_any_method(spot_light_component, method_name, value):
            state["method_set"] = True
            state["applied"] = True
            return state

    state["property_set"] = try_set_reflected_property(
        obj=spot_light_component,
        property_names=(
            "UseInverseSquaredFalloff",
            "bUseInverseSquaredFalloff",
            "use_inverse_squared_falloff",
            "b_use_inverse_squared_falloff"),
        value=value)
    state["applied"] = state["property_set"]
    return state


def apply_spot_light_shadow_controls(spot_light_component, args):
    state = {
        "cast_shadows_set": False,
        "cast_dynamic_shadows_set": False,
        "contact_shadows_set": False,
        "contact_shadow_length_set": False,
    }
    state["cast_shadows_set"] = try_call_any_method(
        spot_light_component,
        "SetCastShadows",
        args.cast_shadows)
    if not state["cast_shadows_set"]:
        state["cast_shadows_set"] = try_set_reflected_property(
            obj=spot_light_component,
            property_names=("CastShadows", "cast_shadows"),
            value=args.cast_shadows)
    state["cast_dynamic_shadows_set"] = (
        try_call_any_method(
            spot_light_component,
            "SetCastDynamicShadows",
            args.cast_dynamic_shadows)
        or try_set_reflected_property(
            obj=spot_light_component,
            property_names=("CastDynamicShadows", "bCastDynamicShadow", "cast_dynamic_shadows", "b_cast_dynamic_shadow"),
            value=args.cast_dynamic_shadows))
    for method_name in ("SetUseContactShadow", "SetContactShadows", "SetContactShadow"):
        if try_call_any_method(spot_light_component, method_name, args.contact_shadows):
            state["contact_shadows_set"] = True
            break
    if not state["contact_shadows_set"]:
        state["contact_shadows_set"] = try_set_reflected_property(
            obj=spot_light_component,
            property_names=("UseContactShadow", "bUseContactShadow", "ContactShadows", "contact_shadows", "use_contact_shadow"),
            value=args.contact_shadows)
    if args.contact_shadows:
        state["contact_shadow_length_set"] = (
            try_call_any_method(
                spot_light_component,
                "SetContactShadowLength",
                args.contact_shadow_length)
            or try_set_reflected_property(
                obj=spot_light_component,
                property_names=("ContactShadowLength", "contact_shadow_length"),
                value=args.contact_shadow_length))
    return state


def apply_spot_light_ray_traced_shadow_intent(spot_light_component, requested):
    property_names = (
        "CastRaytracedShadow",
        "CastRaytracedShadows",
        "CastRayTracedShadow",
        "CastRayTracedShadows",
        "bCastRaytracedShadow",
        "bCastRayTracedShadow",
        "cast_raytraced_shadow",
        "cast_ray_traced_shadow",
        "cast_ray_traced_shadows",
    )
    state = {
        "requested": bool(requested),
        "method_set": False,
        "property_set": False,
        "applied": False,
        "candidate_strategy": "bool_only",
        "readback_available": False,
        "readback_value": None,
    }
    if not requested:
        return state

    value = True
    for method_name in (
            "SetCastRaytracedShadow",
            "SetCastRaytracedShadows",
            "SetCastRayTracedShadow",
            "SetCastRayTracedShadows",
            "SetRayTracedShadows",
            "SetCastRayTracingShadow",
            "SetCastRayTracingShadows"):
        if try_call_any_method(spot_light_component, method_name, value):
            state["method_set"] = True
            state["applied"] = True
            readback_available, readback_value = try_get_reflected_property(
                obj=spot_light_component,
                property_names=property_names)
            state["readback_available"] = readback_available
            state["readback_value"] = readback_value
            return state

    if try_set_reflected_property(
            obj=spot_light_component,
            property_names=property_names,
            value=value):
        state["property_set"] = True
        state["applied"] = True
        readback_available, readback_value = try_get_reflected_property(
            obj=spot_light_component,
            property_names=property_names)
        state["readback_available"] = readback_available
        state["readback_value"] = readback_value
        return state

    readback_available, readback_value = try_get_reflected_property(
        obj=spot_light_component,
        property_names=property_names)
    state["readback_available"] = readback_available
    state["readback_value"] = readback_value
    return state
