#
# Copyright (c) 2026 The SPEAR Development Team. Licensed under the MIT License <http://opensource.org/licenses/MIT>.
#

"""Camera and co-located cone calibration helpers used by collection examples."""

from __future__ import annotations

import math


DEFAULT_CAMERA_HFOV_DEGREES = 63.0
DEFAULT_CAMERA_VFOV_DEGREES = 46.0
DEFAULT_FOV_TOLERANCE_DEGREES = 0.05
DEFAULT_ASPECT_RELATIVE_TOLERANCE = 0.005


def resolve_square_pixel_horizontal_fov_model(
        *, width, height, horizontal_fov_degrees=DEFAULT_CAMERA_HFOV_DEGREES):
    """Resolve a truthful square-pixel camera while preserving horizontal FOV.

    This is the explicit path for fixed image dimensions whose aspect ratio does
    not match a separately requested vertical FOV.  Unreal's ordinary
    perspective camera exposes one horizontal FOV and a constrained aspect
    ratio, so the vertical FOV is derived rather than claimed independently.
    """
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("Camera width and height must be positive integers.")
    horizontal_fov = validate_fov_degrees(
        horizontal_fov_degrees, "Camera horizontal FOV")
    aspect = width / height
    vertical_fov = vertical_fov_from_horizontal(horizontal_fov, aspect)
    return {
        "requested_hfov_degrees": horizontal_fov,
        "requested_vfov_degrees": None,
        "effective_hfov_degrees": horizontal_fov,
        "effective_vfov_degrees": vertical_fov,
        # Fixed output dimensions are part of this explicit camera request, so
        # their square-pixel aspect is requested as well as effective.  Only
        # vertical FOV is derived rather than independently requested.
        "requested_aspect_ratio": aspect,
        "effective_aspect_ratio": aspect,
        "width": width,
        "height": height,
        "conversion_method": "square-pixel-preserve-horizontal-fov-derive-vertical",
        "dimension_method": "fixed-width-height",
        "unreal_fov_degrees": horizontal_fov,
        "unreal_fov_axis": "horizontal (constrained aspect ratio)",
        "tolerance": {
            "fov_degrees": 0.0,
            "aspect_relative": 0.0,
            "hfov_error_degrees": 0.0,
            "vfov_error_degrees": 0.0,
            "within_tolerance": True,
        },
        "readback": {
            "state": "analytically-derived",
            "runtime_readback_performed": False,
            "note": (
                "Square pixels and fixed dimensions preserve horizontal FOV; "
                "vertical FOV is derived from the actual image aspect ratio."),
        },
    }


def validate_fov_degrees(value, name):
    value = float(value)
    if not math.isfinite(value) or not 0.0 < value < 180.0:
        raise ValueError(f"{name} must be finite and in (0, 180).")
    return value


def aspect_ratio_from_fovs(hfov_degrees, vfov_degrees):
    hfov = validate_fov_degrees(hfov_degrees, "Horizontal FOV")
    vfov = validate_fov_degrees(vfov_degrees, "Vertical FOV")
    return math.tan(math.radians(hfov * 0.5)) / math.tan(math.radians(vfov * 0.5))


def vertical_fov_from_horizontal(hfov_degrees, aspect_ratio):
    hfov = validate_fov_degrees(hfov_degrees, "Horizontal FOV")
    aspect_ratio = float(aspect_ratio)
    if not math.isfinite(aspect_ratio) or aspect_ratio <= 0.0:
        raise ValueError("Aspect ratio must be a finite positive value.")
    return math.degrees(2.0 * math.atan(math.tan(math.radians(hfov * 0.5)) / aspect_ratio))


def horizontal_fov_from_vertical(vfov_degrees, aspect_ratio):
    vfov = validate_fov_degrees(vfov_degrees, "Vertical FOV")
    aspect_ratio = float(aspect_ratio)
    if not math.isfinite(aspect_ratio) or aspect_ratio <= 0.0:
        raise ValueError("Aspect ratio must be a finite positive value.")
    return math.degrees(2.0 * math.atan(math.tan(math.radians(vfov * 0.5)) * aspect_ratio))


def resolve_camera_model(
        *,
        width,
        height,
        camera_hfov=None,
        camera_vfov=None,
        legacy_fov_degrees=None,
        width_constrained=False,
        height_constrained=False,
        aspect_relative_tolerance=DEFAULT_ASPECT_RELATIVE_TOLERANCE,
        fov_tolerance_degrees=DEFAULT_FOV_TOLERANCE_DEGREES):
    """Resolve an integer image size and one unambiguous horizontal/vertical FOV pair.

    ``fov_degrees`` was historically passed straight to Unreal. Compatibility mode
    treats it as horizontal FOV and derives vertical FOV from the rendered pixels.
    The calibrated path constrains the pixel aspect to the tangent-space aspect
    implied by the requested horizontal and vertical FOVs.
    """
    width = int(width)
    height = int(height)
    if width <= 0 or height <= 0:
        raise ValueError("Camera width and height must be positive integers.")
    tolerance = float(aspect_relative_tolerance)
    if not math.isfinite(tolerance) or tolerance < 0.0:
        raise ValueError("Aspect relative tolerance must be finite and non-negative.")

    if legacy_fov_degrees is not None and camera_hfov is None and camera_vfov is None:
        requested_hfov = validate_fov_degrees(legacy_fov_degrees, "Deprecated FOV")
        effective_aspect = width / height
        requested_vfov = vertical_fov_from_horizontal(requested_hfov, effective_aspect)
        requested_aspect = effective_aspect
        method = "deprecated-fov-degrees-as-horizontal-derived-vertical"
        dimension_method = "preserved-legacy-width-height"
    else:
        requested_hfov = validate_fov_degrees(
            DEFAULT_CAMERA_HFOV_DEGREES if camera_hfov is None else camera_hfov,
            "Camera horizontal FOV")
        requested_vfov = validate_fov_degrees(
            DEFAULT_CAMERA_VFOV_DEGREES if camera_vfov is None else camera_vfov,
            "Camera vertical FOV")
        requested_aspect = aspect_ratio_from_fovs(requested_hfov, requested_vfov)
        supplied_aspect = width / height
        relative_error = abs(supplied_aspect - requested_aspect) / requested_aspect
        if width_constrained and height_constrained and relative_error > tolerance:
            raise ValueError(
                "Camera FOVs are inconsistent with constrained render dimensions: "
                f"requested aspect {requested_aspect:.9f}, dimensions {width}x{height} "
                f"have aspect {supplied_aspect:.9f}, relative error {relative_error:.6g} "
                f"exceeds tolerance {tolerance:.6g}.")
        if not (width_constrained and height_constrained) and relative_error > tolerance:
            if height_constrained and not width_constrained:
                width = max(int(round(height * requested_aspect)), 1)
                dimension_method = "derived-width-from-height-and-fov-aspect"
            else:
                height = max(int(round(width / requested_aspect)), 1)
                dimension_method = "derived-height-from-width-and-fov-aspect"
        else:
            dimension_method = "validated-width-height-against-fov-aspect"
        method = "horizontal-vertical-tangent-aspect"

    effective_aspect = width / height
    effective_hfov = requested_hfov
    effective_vfov = vertical_fov_from_horizontal(effective_hfov, effective_aspect)
    hfov_error = abs(effective_hfov - requested_hfov)
    vfov_error = abs(effective_vfov - requested_vfov)
    fov_tolerance = float(fov_tolerance_degrees)
    if not math.isfinite(fov_tolerance) or fov_tolerance < 0.0:
        raise ValueError("FOV tolerance must be finite and non-negative.")
    within_tolerance = max(hfov_error, vfov_error) <= fov_tolerance
    if not within_tolerance:
        raise ValueError(
            "Effective camera optics exceed the FOV tolerance: "
            f"requested {requested_hfov:.9g}x{requested_vfov:.9g} degrees, "
            f"dimensions {width}x{height} produce {effective_hfov:.9g}x{effective_vfov:.9g} degrees, "
            f"maximum error {max(hfov_error, vfov_error):.9g} exceeds {fov_tolerance:.9g} degrees.")
    return {
        "requested_hfov_degrees": requested_hfov,
        "requested_vfov_degrees": requested_vfov,
        "effective_hfov_degrees": effective_hfov,
        "effective_vfov_degrees": effective_vfov,
        "requested_aspect_ratio": requested_aspect,
        "effective_aspect_ratio": effective_aspect,
        "width": width,
        "height": height,
        "conversion_method": method,
        "dimension_method": dimension_method,
        "unreal_fov_degrees": effective_hfov,
        "unreal_fov_axis": "horizontal (constrained aspect ratio)",
        "tolerance": {
            "fov_degrees": fov_tolerance,
            "aspect_relative": tolerance,
            "hfov_error_degrees": hfov_error,
            "vfov_error_degrees": vfov_error,
            "within_tolerance": within_tolerance,
        },
        "readback": {
            "state": "analytically-derived",
            "runtime_readback_performed": False,
            "note": "Effective FOV is analytically derived from the requested horizontal FOV and integer render dimensions.",
        },
    }


def _centered_circle_coverage(half_width, half_height, half_angle_degrees):
    radius = math.tan(math.radians(half_angle_degrees))
    diagonal_half_angle = math.degrees(math.atan(math.hypot(half_width, half_height)))

    # Integrate the circle/rectangle intersection in one quadrant, then divide
    # by the quadrant rectangle area. This is exact for a centered frame.
    x_limit = min(half_width, radius)
    x_full_height = min(
        math.sqrt(max(radius * radius - half_height * half_height, 0.0))
        if radius > half_height
        else 0.0,
        x_limit)

    def circle_integral(x):
        ratio = max(min(x / radius, 1.0), -1.0)
        return 0.5 * (
            x * math.sqrt(max(radius * radius - x * x, 0.0))
            + radius * radius * math.asin(ratio))

    quadrant_intersection = half_height * x_full_height
    if x_limit > x_full_height:
        quadrant_intersection += circle_integral(x_limit) - circle_integral(x_full_height)
    area_fraction = min(max(quadrant_intersection / (half_width * half_height), 0.0), 1.0)
    return {
        "half_angle_degrees": half_angle_degrees,
        "full_cone_fov_degrees": half_angle_degrees * 2.0,
        "projected_frame_width_fraction": min(radius / half_width, 1.0),
        "projected_frame_height_fraction": min(radius / half_height, 1.0),
        "horizontal_edge_reach_fraction": radius / half_width,
        "horizontal_edges_reached": radius >= half_width,
        "vertical_edge_reach_fraction": radius / half_height,
        "vertical_overscan_fraction": radius / half_height,
        "vertical_edges_reached": radius >= half_height,
        "diagonal_corner_half_angle_degrees": diagonal_half_angle,
        "diagonal_corner_reach_fraction": radius / math.hypot(half_width, half_height),
        "diagonal_corners_reached": half_angle_degrees >= diagonal_half_angle,
        "projected_rectangular_frame_area_fraction": area_fraction,
    }


def centered_cone_coverage(
        hfov_degrees,
        vfov_degrees,
        outer_half_angle_degrees,
        inner_half_angle_degrees=None):
    """Return tangent-plane frame coverage of a centered co-located spotlight.

    Unreal's inner and outer spotlight cone values are half-angles. The inner
    cone is the fully bright core; the outer cone is the cutoff support. Existing
    top-level outer-support fields are retained for metadata compatibility.
    """
    hfov = validate_fov_degrees(hfov_degrees, "Camera horizontal FOV")
    vfov = validate_fov_degrees(vfov_degrees, "Camera vertical FOV")
    outer = validate_fov_degrees(
        outer_half_angle_degrees * 2.0, "Light outer full cone FOV") * 0.5
    if outer >= 90.0:
        raise ValueError("Light outer half-angle must be less than 90 degrees.")
    if inner_half_angle_degrees is not None:
        inner = float(inner_half_angle_degrees)
        if not math.isfinite(inner) or inner < 0.0:
            raise ValueError("Light inner half-angle must be finite and non-negative.")
        if inner >= 90.0:
            raise ValueError("Light inner half-angle must be less than 90 degrees.")
        if inner > outer:
            raise ValueError("Light inner half-angle must not exceed the outer half-angle.")
    else:
        inner = None

    half_width = math.tan(math.radians(hfov * 0.5))
    half_height = math.tan(math.radians(vfov * 0.5))
    outer_support = _centered_circle_coverage(half_width, half_height, outer)
    coverage = {
        "model": "centered-colocated-circular-cone-tangent-plane",
        "camera_hfov_degrees": hfov,
        "camera_vfov_degrees": vfov,
        "cone_angle_semantics": "unreal-half-angles",
        "outer_cone_support": outer_support,
        "outer_half_angle_degrees": outer,
        "outer_full_cone_fov_degrees": outer * 2.0,
    }
    coverage.update({
        key: value
        for key, value in outer_support.items()
        if key not in ("half_angle_degrees", "full_cone_fov_degrees")
    })
    if inner is not None:
        inner_core = _centered_circle_coverage(half_width, half_height, inner)
        coverage.update({
            "inner_cone_bright_core": inner_core,
            "inner_half_angle_degrees": inner,
            "inner_full_cone_fov_degrees": inner * 2.0,
        })
    return coverage
