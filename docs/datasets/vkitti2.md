# Virtual KITTI 2

## Authoritative source information

Virtual KITTI 2 (VKITTI2) is a synthetic driving dataset built from five
KITTI-derived virtual locations. Each location has ten appearance or camera
variations and left/right camera views. The released directory structure pairs
RGB JPEGs with grayscale 16-bit PNG depth maps and includes per-frame
`intrinsic.txt` and `extrinsic.txt` calibration tables. NAVER LABS documents
the depth values as camera-plane distances in centimeters; the 655.35 m far
plane is encoded as 65535.

Sources: [NAVER LABS VKITTI2 format and depth description](https://europe.naverlabs.com/proxy-virtual-worlds-vkitti-2/),
[Virtual KITTI 2 paper](https://www.europe.naverlabs.com/wp-content/uploads/2020/01/vkitti2.pdf).

## Adapter and hierarchy

Each source camera view is a separate monocular sample. The preserved curation
hierarchy is scene, variation, camera. Per-frame/per-camera intrinsics define a
central pinhole ray grid. Axial Z in centimeters is converted to meters and
multiplied by each ray's length to produce canonical Euclidean range. Zero and
65535 depth values are invalid; other positive 16-bit values are retained as
observed. The source 3x4 extrinsic transform is preserved in metadata but is
not needed for per-camera depth backprojection.

## Local inventory and validation

The configured extracted copy contains 42,520 paired RGB/depth camera views:
five scenes × ten variations × two cameras, with 21,260 views per camera.
Frames are 1242×375. Representative samples from the beginning, middle and end
of the inventory have matching RGB/depth dimensions, finite positive focal
lengths from the corresponding calibration row, and valid unit rays/range
arrays under the canonical sample contract. Depth values span near road and
vehicle geometry through distant surfaces; the documented far-plane code is
excluded from valid geometry.

The dataset is synthetic and derives from KITTI scenes; it should not be
interpreted as independent real-world capture diversity. No human completion
validation or quality coefficient has been assigned.
