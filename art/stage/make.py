"""Makes the pictures in this folder: two empty halls, and each machine cut out of its photograph and standing on its own shadow.
Only for whoever changes the art. Needs a Mac, Pillow, NumPy, SciPy and OpenCV:  python3 art/stage/make.py"""
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage

HERE, ART = Path(__file__).parent, Path(__file__).parent.parent
FINE, ROOM = 4, 70  # The outline is drawn four times finer than the photograph. The shadow needs this much room, in pixels.

# Where one looks through a thing at the floor behind it and the Mac doesn't see that, in half pixels from (230, 420).
THROUGH = {"clean": [[(408, 302), (408, 332), (428, 334), (432, 360), (415, 378), (480, 380), (462, 355), (470, 330), (487, 325), (487, 285), (1292, 378), (1288, 572), (560, 458), (160, 397), (150, 400)],
                     [(487, 190), (1295, 275), (1295, 322), (487, 238)], [(137, 155), (405, 183), (405, 238), (142, 378)], [(1410, 392), (1498, 398), (1410, 500)]]}


def cut(photo, mask, straight=1.6):
    """The outline that the Mac finds is a little wavy. Machines have straight edges, so it is drawn again with as few corners as it needs."""
    image = np.asarray(Image.open(photo).convert("RGB"), float) / 255
    high, wide = image.shape[:2]
    found = cv2.resize(cv2.imread(str(mask), 0).astype(np.float32) / 255, (wide * FINE, high * FINE), interpolation=cv2.INTER_CUBIC)
    lines, _ = cv2.findContours((cv2.GaussianBlur(found, (0, 0), 1.2 * FINE) > .55).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    least = max(map(cv2.contourArea, lines)) * .0015
    lines = [cv2.approxPolyDP(line, straight * FINE, True) for line in lines if cv2.contourArea(line) > least]
    shape = cv2.fillPoly(np.zeros((high * FINE, wide * FINE), np.uint8), [line for line in lines if len(line) > 2], 255)
    for gap in THROUGH.get(Path(photo).stem, ()):
        cv2.fillPoly(shape, [np.array([((x / 2 + 230) * FINE, (y / 2 + 420) * FINE) for x, y in gap], np.int32)], 0)
    shape = cv2.erode(shape, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * FINE + 1, 2 * FINE + 1)))
    alpha = cv2.resize(cv2.GaussianBlur(shape, (0, 0), .45 * FINE), (wide, high), interpolation=cv2.INTER_AREA) / 255.
    near = ndimage.distance_transform_edt(alpha <= .99, return_distances=False, return_indices=True)  # The wall behind it would show in a soft edge.
    rows, columns = np.flatnonzero((alpha > .1).any(1)), np.flatnonzero((alpha > .1).any(0))
    return np.dstack([image[near[0], near[1]], alpha])[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]


def stand(thing):
    """The shadow lies between the feet and the body, darkest where it touches the floor."""
    high, wide = thing.shape[:2]
    big = np.zeros((high + ROOM, wide + 2 * ROOM, 4))
    big[:high, ROOM:ROOM + wide] = thing
    solid, down = big[..., 3] > .5, np.arange(high + ROOM)[:, None]
    hull = cv2.fillConvexPoly(np.zeros(solid.shape, np.uint8), cv2.convexHull(cv2.findNonZero(solid.astype(np.uint8))), 1) > 0
    lowest = lambda m: np.where(m.any(0), len(m) - 1 - m[::-1].argmax(0), -99)
    body, foot = lowest(solid), lowest(hull)
    below = (down > body - 40) & (down <= foot) & (body >= 0)
    line = np.abs(down - foot) < 7
    # What stands close to the floor lets no light under it. What hangs high above it does.
    close = cv2.GaussianBlur(np.clip(1.15 - (foot - body) / 150, .12, 1)[None].astype(float), (0, 0), 24)
    soft = lambda m, by, most: np.clip(cv2.GaussianBlur(m * close, (0, 0), by), 0, most)
    shade = 1 - (1 - soft(below, 7, .82)) * (1 - soft(line, 9, .5)) * (1 - np.roll(soft(below | line, 26, .5), 10, 0))
    alpha = big[..., 3] + shade * (1 - big[..., 3])
    return np.dstack([big[..., :3] * (big[..., 3] / np.maximum(alpha, 1e-6))[..., None], alpha])


if __name__ == "__main__":
    for name, source, box in (("night", "hall.jpg", (0, 400, 1650, 1431)), ("day", "day.jpg", (0, 330, 1456, 1240))):
        Image.open(ART / source).crop(box).resize((2400, 1500), Image.LANCZOS).save(HERE / f"{name}.webp", quality=80)
    with tempfile.TemporaryDirectory() as folder:
        tool, mask = Path(folder) / "cut", Path(folder) / "mask.png"
        subprocess.run(["swiftc", "-O", str(HERE / "cut.swift"), "-o", str(tool)], check=True)
        for photo in sorted((ART / "machines").glob("*.jpg")):
            subprocess.run([str(tool), str(photo), str(mask)], check=True)
            picture = Image.fromarray((stand(cut(photo, mask)) * 255).round().clip(0, 255).astype(np.uint8))
            picture.save(HERE / f"{photo.stem}.webp", quality=86, alpha_quality=90)
            print(photo.stem, *picture.size)
