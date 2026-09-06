"""Transient real-RHI asymmetric chart for calibrated stereo acceptance.

The helper creates only RF_Transient actors using engine/plugin assets. It
never creates or saves a package. Acceptance is measured from renderer pixels.
"""
import hashlib

import cv2
import numpy as np

import sewer_stereo_raw as stereo

MESH = "/Engine/BasicShapes/Sphere.Sphere"
MATERIALS = (
    "/SpContent/Materials/MI_BasicShapeMaterial_Inst_Red.MI_BasicShapeMaterial_Inst_Red",
    "/SpContent/Materials/MI_BasicShapeMaterial_Inst_Green.MI_BasicShapeMaterial_Inst_Green",
    "/SpContent/Materials/MI_BasicShapeMaterial_Inst_Blue.MI_BasicShapeMaterial_Inst_Blue",
)
# Unreal camera coordinates in cm: forward, right, up. Deliberately asymmetric.
POINTS_UE_CM = np.array(((300, -30, 25), (300, 25, 40), (300, 45, -25),
                         (300, -20, -40), (300, 8, 0)), dtype=float)


def _fiducial_centroid(image, target, color_index, radius=18):
    x, y = map(int, np.rint(target))
    x0, y0 = max(0, x-radius), max(0, y-radius)
    patch = image[y0:y+radius+1, x0:x+radius+1]
    other = np.max(np.delete(patch, color_index, axis=2), axis=2)
    score = patch[..., color_index] - other
    if patch.size == 0 or float(score.max()) <= .01:
        return None
    mask = score >= .5 * float(score.max())
    py, px = np.nonzero(mask)
    weights = score[mask]
    return np.array((x0 + np.average(px, weights=weights),
                     y0 + np.average(py, weights=weights)), dtype=float)


def expected_pixels(calibration, warps):
    """Project the known chart through independent K/extrinsic equations."""
    points_left_cv_m = (stereo.CV_FROM_UE @ POINTS_UE_CM.T).T / 100.0
    result = {}
    for eye in ("left", "right"):
        points = points_left_cv_m
        if eye == "right":
            r = np.asarray(calibration["R_left_to_right"], dtype=float)
            t = np.asarray(calibration["T_left_to_right_m"], dtype=float)
            points = (r @ points.T).T + t
        k = np.asarray(warps[eye]["K"])
        pixels = np.column_stack((k[0, 0] * points[:, 0] / points[:, 2] + k[0, 2],
                                  k[1, 1] * points[:, 1] / points[:, 2] + k[1, 2]))
        result[eye] = pixels
    return result


def expected_distorted_pixels(calibration):
    points_left_cv_m = (stereo.CV_FROM_UE @ POINTS_UE_CM.T).T / 100.0
    result = {}
    for eye in ("left", "right"):
        points = points_left_cv_m
        if eye == "right":
            points = ((np.asarray(calibration["R_left_to_right"]) @ points.T).T +
                      np.asarray(calibration["T_left_to_right_m"]))
        camera = calibration["cameras"][f"flir_{eye}"]
        pixels, _ = cv2.projectPoints(points, np.zeros(3), np.zeros(3),
                                      np.asarray(camera["K"], dtype=float),
                                      np.asarray(camera["D"], dtype=float))
        result[eye] = pixels.reshape(-1, 2)
    return result


def spawn_chart(game, left_pose):
    """Spawn five transient, non-colliding fiducials in the authored left pose."""
    rotation = stereo._ue_rotator_matrix(left_pose["rotation"])
    origin = np.array([left_pose["location"][key] for key in "xyz"], dtype=float)
    mesh = game.unreal_service.load_object(uclass="UStaticMesh", name=MESH)
    materials = [game.unreal_service.load_object(uclass="UMaterialInterface", name=name)
                 for name in MATERIALS]
    actors = []
    for index, local in enumerate(POINTS_UE_CM):
        world = origin + rotation @ local
        actor = game.unreal_service.spawn_actor(
            uclass="AStaticMeshActor", location=dict(zip("XYZ", map(float, world))),
            spawn_parameters={"SpawnCollisionHandlingOverride": "AlwaysSpawn",
                              "ObjectFlags": ["RF_Transient"]})
        component = game.unreal_service.get_component_by_class(
            actor=actor, uclass="UStaticMeshComponent")
        component.SetMobility(NewMobility="Movable")
        component.SetStaticMesh(NewMesh=mesh)
        component.SetMaterial(ElementIndex=0, Material=materials[index % 3])
        component.SetCollisionEnabled(NewType="NoCollision")
        actor.SetActorScale3D(NewScale3D={"X": .08, "Y": .08, "Z": .08})
        actors.append(actor)
    return actors


def _verify_rggb_phase(raw, warped):
    expected = stereo.rggb_from_linear(warped, stereo.REFERENCE_EXPOSURE_US)
    if not np.array_equal(raw, expected):
        raise ValueError("Chart mosaic does not match declared RGGB phase")
    scale = stereo.CODES_PER_LINEAR_AT_REFERENCE
    channels = ((0, 0, 0), (0, 1, 1), (1, 0, 1), (1, 1, 2))
    for row, column, channel in channels:
        expected_plane = np.clip(np.floor(np.maximum(
            warped[row::2, column::2, channel], 0) * scale + .5), 0, 65535).astype(np.uint16)
        if not np.array_equal(raw[row::2, column::2], expected_plane):
            raise ValueError("Chart CFA parity/channel correspondence failed")


def assess(rendered_by_eye, calibration, warps, tolerance_px=1.5):
    """Gate effective projection, warp orientation, disparity, and RGGB CFA."""
    expected = expected_pixels(calibration, warps)
    expected_distorted = expected_distorted_pixels(calibration)
    report = {"contract": "spear.stereo_asymmetric_chart.v1", "eyes": {}}
    centers = {}
    for eye in ("left", "right"):
        image = np.asarray(rendered_by_eye[eye], dtype=np.float32)[..., :3]
        eye_centers = []
        point_reports = []
        for index, target in enumerate(expected[eye]):
            observed = _fiducial_centroid(image, target, index % 3)
            if observed is None:
                raise ValueError(f"{eye} chart fiducial {index} was not rendered at its predicted pixel")
            error = float(np.linalg.norm(observed - target))
            if error > tolerance_px:
                raise ValueError(f"{eye} chart fiducial {index} projection error {error:.3f}px")
            eye_centers.append(observed)
            point_reports.append({"expected_xy": target.tolist(), "observed_xy": observed.tolist(),
                                  "error_px": error})
        centers[eye] = np.asarray(eye_centers)
        warped = stereo.warp_linear_rgb(rendered_by_eye[eye], warps[eye])
        raw = stereo.rggb_from_linear(warped, stereo.REFERENCE_EXPOSURE_US)
        if raw.dtype != np.uint16 or raw.shape != (stereo.HEIGHT, stereo.WIDTH):
            raise ValueError("Chart CFA synthesis did not produce native RGGB uint16")
        distorted_reports = []
        for index, target in enumerate(expected_distorted[eye]):
            observed = _fiducial_centroid(warped, target, index % 3)
            if observed is None:
                raise ValueError(f"{eye} warped chart fiducial {index} is missing or flipped")
            error = float(np.linalg.norm(observed - target))
            if error > tolerance_px:
                raise ValueError(f"{eye} warped chart fiducial {index} error {error:.3f}px")
            distorted_reports.append({"expected_xy": target.tolist(),
                                      "observed_xy": observed.tolist(), "error_px": error})
        _verify_rggb_phase(raw, warped)
        # Also ensure the actual synthesized mosaic remains visibly decodable.
        demosaiced = cv2.cvtColor(raw, cv2.COLOR_BayerRGGB2RGB)
        if int(demosaiced.max()) == 0:
            raise ValueError("Chart RGGB mosaic lost all rendered fiducial signal")
        report["eyes"][eye] = {"points": point_reports,
            "warped_points": distorted_reports,
            "renderer_sha256": hashlib.sha256(np.asarray(rendered_by_eye[eye]).tobytes()).hexdigest(),
            "warped_sha256": hashlib.sha256(warped.tobytes()).hexdigest(),
            "raw_sha256": hashlib.sha256(raw.tobytes()).hexdigest(),
            "cfa": "RGGB", "orientation": "top-left origin, x right, y down"}
    disparity = centers["left"][:, 0] - centers["right"][:, 0]
    expected_disparity = expected["left"][:, 0] - expected["right"][:, 0]
    if (not np.all(np.isfinite(disparity)) or float(np.max(np.abs(disparity))) < .25 or
            not np.allclose(disparity, expected_disparity, atol=2.0, rtol=0)):
        raise ValueError("Chart stereo disparity disagrees with calibrated R,T")
    report["disparity_px"] = disparity.tolist()
    report["expected_disparity_px"] = expected_disparity.tolist()
    report["verified"] = True
    return report
