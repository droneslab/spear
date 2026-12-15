# DJI 2025-05-09 sparse fit to Culvert 110

Work directory /home/yashturkar/Workspace/nh-culvert/work/dronefit
Video source /mnt/share/nas/per/INSPECTOR/Canals-Media-WFR++/DJI_202505091310_002/
Frame naming <clip>_<time in seconds>.jpg. All input data remained read-only.
System time 2026-12-15 UTC. No Unreal, simulation, GPU, or online model calls.

## Reproduction

Use a new empty working directory, CPU-only Python environment
/home/yashturkar/miniconda3/envs/spear-env/bin/python with numpy scipy opencv imageio_ffmpeg.
Install pycolmap 4.2.1 into a local pydeps directory and set PYTHONPATH=pydeps.
Run python extract.py, sfm.py, fit.py, hard.py, ground.py, material.py and report.py in sequence.
All writes local to this directory. fit.py creates an intermediate unconstrained fit in cameras.json
and cloud.npz. Use metric_cameras.json and metric_sparse.npz instead. Calibration is approximate.

## Results

24 temporally spaced stills from 3 DJI videos. Full-size stills in high/, 1600×900 analysis frames in images/.
SIFT features extracted and matched using exhaustive CPU pairing; COLMAP incremental mapping registered
24/24 images into one scene, yielding 8,902 sparse points with 43,040 observations and mean reprojection error
0.4382 px at 1600×900. The fitted single SIMPLE_RADIAL model has f=1125.62 px, cx=800,cy=450,k1=0.01095.
Hero 3_066 and overhead 1_170 have a fitted baseline of 4.37 m and a median angular separation of ~52°
across sparse points near the entrance. 1_216 is 1.92 m away, ~24°. 3_069 is only ~1 cm away from 3_066.
3_034 is a weak outlier registered with only 47 points and omitted from the gravity calculation.

Metric alignment assumes the aperture is 1.20 m across and approximately horizontal. Gimbal roll and
pitch metadata for 23 frames gives an up direction consistent to ~0.7°. Fitted one similarity transform
and an approximate flared metal rim model with regularized dimensions by minimizing distances to manually
identified silhouette points in 1_170, 1_216, and 3_066 plus the arch of the bore in 3_066.
Median wing silhouette errors 5.0, 7.0 and 9.9 px respectively, including manual control uncertainty.
No independent absolute scale measurement or held-out accuracy claim. Individual 3D coordinates may
have correlated centimetre to decimetre errors. Model camera translation in metres, rotation is Blender
camera-to-world (columns right, up and backward). Pinhole lens 25.33 mm for a 36 mm wide sensor.
For precise image reprojection use radial distortion and CV_world_to_cam as in fit.py.
X along the bore, Y left looking into bore, Z up, origin approximately invert.

## Assets

metric_sparse.ply and metric_sparse.npz contain unfiltered sparse XYZ, sRGB colors; NPZ includes track
counts and reconstruction errors. Moving robot and personnel were present and these files may contain
their geometry. Three *_match.jpg previews show the projected circles in yellow and lip in cyan.
These are visual controls only, not annotation masks.

ground_grid.npz contains x,y,z 211x211 height field, confidence (support density), exclude (approximate
cutout for the opening). 4,076 locally consistent tracks were retained, then gridded with weighted-neighbor
interpolation. Unsupported regions are blended into a simple sloping terrain. ground_field.jpg is a
2048² color reference projected from May 4K frames 1_202,1_216,1_186,1_181,1_170. To sample at (x,y),
use normalized Blender UV U=(X+4)/7, V=(Y+3.5)/7. ground_mask.png identifies approximate support (255) vs
tiled placeholders (0). Color includes direct light, shadow, perspective and parallax artifacts. Never
assume this is calibrated albedo. ground.png and ground-check.jpg are unmasked intermediates only.
