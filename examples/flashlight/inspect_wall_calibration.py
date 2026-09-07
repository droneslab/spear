"""Bounded, offline Mono8 wall-input inspection; does not fit or install a beam.

Checks 0/50/100% exposure brackets and detects tags in one image per session.
Camera identity, light pose, and camera response must be resolved before using
these observations as an absolute photometric calibration.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np


EXPOSURES = (3999, 7997, 15994)


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def tag_pose(corners, camera, side_m):
    if not np.isfinite(side_m) or side_m <= 0:
        raise ValueError('Tag side must be finite and positive')
    s = side_m / 2
    # IPPE_SQUARE order corresponds to detector TL, TR, BR, BL corners.
    points = np.array([[-s,s,0],[s,s,0],[s,-s,0],[-s,-s,0]], np.float64)
    pixels = np.asarray(corners, np.float64).reshape(4,2)
    k, d = np.asarray(camera['K'], float), np.asarray(camera['D'], float)
    ok, rotation, translation = cv2.solvePnP(points, pixels, k, d, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    if not ok or not np.isfinite(translation).all() or translation[2,0] <= 0:
        raise ValueError('No positive-depth tag pose')
    matrix = cv2.Rodrigues(rotation)[0]
    projected = cv2.projectPoints(points, rotation, translation, k, d)[0].reshape(4,2)
    normal = matrix[:,2]
    return dict(camera_to_tag_plane_normal_distance_m=float(abs(normal @ translation.ravel())),
                tag_center_optical_xyz_m=translation.ravel().tolist(),
                tag_normal_optical=normal.tolist(),
                reprojection_rms_px=float(np.sqrt(np.mean(np.sum((projected-pixels)**2,axis=1)))))


def exposure_response(images, off_images, minimum_signal_dn=10, saturation_dn=240):
    if set(images) != set(EXPOSURES) or set(off_images) != set(EXPOSURES):
        raise ValueError('Expected all three actual exposure brackets')
    shape = images[EXPOSURES[0]].shape
    for image in (*images.values(), *off_images.values()):
        if image.dtype != np.uint8 or image.ndim != 2 or image.shape != shape:
            raise ValueError('Expected same-size Mono8 images')
    signal = {e: images[e].astype(np.float64)-off_images[e].astype(np.float64) for e in EXPOSURES}
    mask = signal[EXPOSURES[0]] > minimum_signal_dn
    for e in EXPOSURES:
        mask &= (images[e] < saturation_dn) & (off_images[e] < saturation_dn)
    count = int(mask.sum())
    if not count:
        return dict(valid_pixels=0, comparisons=[], interpretation='insufficient unsaturated signal')
    means = {e:float(signal[e][mask].mean()) for e in EXPOSURES}
    comparisons = []
    for e in EXPOSURES[1:]:
        observed, expected = means[e]/means[EXPOSURES[0]], e/EXPOSURES[0]
        comparisons.append(dict(exposure_us=e, observed_signal_ratio=observed,
            expected_linear_ratio=expected, relative_error=observed/expected-1))
    return dict(valid_pixels=count, mean_beacon_minus_off_dn=means, comparisons=comparisons,
        mask=dict(minimum_4ms_signal_dn=minimum_signal_dn, maximum_saved_value_exclusive=saturation_dn),
        interpretation='exposure-scaling observation; not proof of a particular gamma/LUT or absolute response')


def inspect_session(session, cameras, detector, tag_side_m):
    with (session/'captures.csv').open() as stream:
        rows = list(csv.DictReader(stream))
    keyed = {(int(float(r['level_percent'])), int(float(r['actual_exposure_us']))):r for r in rows}
    expected = {(power,e) for power in range(0,101,10) for e in EXPOSURES}
    if len(rows) != 33 or set(keyed) != expected:
        raise ValueError(f'{session.name}: incomplete/duplicate power-exposure matrix')
    inputs = []
    images = {}
    for (power,e), row in keyed.items():
        if power not in (0,50,100):
            continue
        # Original CSV paths are absolute Mac paths; never follow them locally.
        path = (session/'sweep'/Path(row['path']).name).resolve()
        if session.resolve() not in path.parents:
            raise ValueError('Image path escapes session')
        image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if image is None or image.dtype != np.uint8 or image.shape != (1200,1920):
            raise ValueError(f'{path}: expected 1920x1200 Mono8')
        images[power,e] = image
        inputs.append(dict(path=str(path),sha256=sha256(path)))
    corners, ids, _ = detector.detectMarkers(images[100,7997])
    ids = [] if ids is None else ids.ravel().tolist()
    poses = {}
    for name, camera in cameras.items():
        records = [dict(tag_id=tag_id,corners_px=np.asarray(c).reshape(4,2).tolist(),
                        **tag_pose(c,camera,tag_side_m)) for tag_id,c in zip(ids,corners)]
        distances = [r['camera_to_tag_plane_normal_distance_m'] for r in records]
        poses[name] = dict(tags=records,
            median_camera_to_wall_normal_distance_m=float(np.median(distances)) if distances else None,
            independently_measured_camera_calibration=False,
            warning='conditional on this supplied camera model; single-tag poses may be ambiguous')
    gains = [float(r['gain_db']) for r in rows]
    return dict(session=session.name, csv_sha256=sha256(session/'captures.csv'),
        gain_db_range=[min(gains),max(gains)], inspected_images=inputs, detected_ids=ids,
        conditional_camera_models=poses,
        exposure_checks={str(power):exposure_response(
            {e:images[power,e] for e in EXPOSURES},{e:images[0,e] for e in EXPOSURES}) for power in (50,100)})


def run(input_root, rig_path, output, tag_side_m=.1215, camera_model='both'):
    root, output = Path(input_root).resolve(), Path(output).resolve()
    if output == Path('/mnt/share/nas') or Path('/mnt/share/nas') in output.parents:
        raise ValueError('NAS is read-only')
    if output.exists():
        raise ValueError('Refusing to overwrite inspection output')
    if camera_model not in ('both','left','right'):
        raise ValueError('Camera model must be both, left or right')
    rig = json.loads(Path(rig_path).read_text())
    names = ('flir_left','flir_right') if camera_model == 'both' else ('flir_'+camera_model,)
    cameras = {name:rig['cameras'][name] for name in names}
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11),params)
    sessions = sorted(p for p in root.glob('light_calib_out_*') if p.is_dir())
    if not sessions or len(sessions) > 20:
        raise ValueError('Expected 1..20 wall sessions for this bounded inspection')
    report = dict(contract='spear.wall_input_inspection.v1', status='observations_only',
        user_confirmed=dict(beacon_full_angle_degrees=60,pixel_format='Mono8',tag_outer_black_square_side_m=tag_side_m),
        rig_source=str(Path(rig_path).resolve()),rig_sha256=sha256(rig_path),
        hardware_beam_calibrated=False, camera_identity_confirmed=False,
        camera_model_selection=camera_model,
        camera_selection_provenance='working assumption, not recorded wall-run camera identity',
        limitations=['Selected camera model is assumed; gamma/LUT state is unrecorded',
            'Distance is camera-to-tag-plane, not measured beacon-to-wall distance',
            'No light offset/aim, wall reflectance or absolute sensor response fit',
            'Pixel mask excludes saved values >=240; upstream clipping remains possible'],
        sessions=[inspect_session(session,cameras,detector,tag_side_m) for session in sessions])
    with output.open('x') as stream:
        json.dump(report,stream,indent=2,allow_nan=False)
        stream.write('\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-root', required=True, type=Path)
    parser.add_argument('--rig-file', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--tag-side-m', type=float, default=.1215)
    parser.add_argument('--camera-model', choices=['both','left','right'], default='both',
                        help='Working camera-model assumption, never a claim of recorded camera identity')
    args = parser.parse_args()
    report = run(args.input_root,args.rig_file,args.output,args.tag_side_m,args.camera_model)
    print(f'Inspected {len(report["sessions"])} sessions; observations saved to {args.output}')
