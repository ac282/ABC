"""Lightweight package label / orientation analysis for the sorting demo.

The camera does not need a deep-learning model: the parcel top is kraft brown,
the label is white and the table is grey.  We segment those two colours, then
use the white-label area ratio and the black bars inside the label.  This mirrors
the plan document's HSV + contour approach without adding OpenCV as a runtime
dependency.
"""
from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

WHITE_MIN = 180
SAT_MAX = 0.22
PACKAGE_MIN_AREA = 2500


def _groups(columns: np.ndarray, threshold: float) -> int:
    count = 0
    inside = False
    for value in columns:
        if value >= threshold and not inside:
            inside = True
            count += 1
        elif value < threshold and inside:
            inside = False
    return count


_COLOR_KEYS = {
    "red": "red", "红": "red", "红色": "red",
    "green": "green", "绿": "green", "绿色": "green",
    "blue": "blue", "蓝": "blue", "蓝色": "blue",
    "yellow": "yellow", "黄": "yellow", "黄色": "yellow",
}

# Hue windows / saturation / value floors measured on this OpenMV camera.
# The colour cubes are close to pure paint (S 0.8-1.0); cloth, the curtain,
# denim and the wooden table all stay well below that, so a real block is
# separated from the room by saturation and hue alone.
_HUE_WINDOWS = {
    "red": ((0.0, 14.0), (334.0, 360.0)),
    "yellow": ((42.0, 72.0),),
    "green": ((85.0, 168.0),),
    "blue": ((185.0, 265.0),),
}
# Stricter saturation/value floors: the loose ones included the pale halo of
# reflected light around a cube, which made the drawn box bigger than the cube
# and shifted its centre.  These keep only the saturated body of the block.
# Back to the previous floors: tightening them shifted the mask centre enough
# that near grabs started closing on air.
_SAT_MIN = {"red": 0.45, "yellow": 0.55, "green": 0.45, "blue": 0.40}
_VAL_MIN = {"red": 0.10, "yellow": 0.32, "green": 0.10, "blue": 0.12}


def _hsv(pixels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorised RGB -> (hue degrees, saturation, value)."""
    red = pixels[:, :, 0]
    green = pixels[:, :, 1]
    blue = pixels[:, :, 2]
    maximum = pixels.max(axis=2)
    minimum = pixels.min(axis=2)
    delta = np.maximum(maximum - minimum, 1e-6)
    saturation = (maximum - minimum) / np.maximum(maximum, 1.0)
    hue = np.zeros_like(maximum)
    is_red = maximum == red
    is_green = (maximum == green) & ~is_red
    is_blue = (maximum == blue) & ~is_red & ~is_green
    hue[is_red] = ((green - blue) / delta)[is_red] % 6.0
    hue[is_green] = ((blue - red) / delta + 2.0)[is_green]
    hue[is_blue] = ((red - green) / delta + 4.0)[is_blue]
    hue *= 60.0
    # Value is returned in 0-1 like saturation, so the per-colour floors below
    # mean the same thing.
    return hue, saturation, maximum / 255.0


def _components(mask: np.ndarray, min_area: int = 1) -> list[dict]:
    """Exact 4-connected components of the mask, largest first."""
    height, width = mask.shape
    data = mask.tobytes()
    seen = bytearray(height * width)
    found: list[dict] = []
    for start in np.flatnonzero(mask.ravel()):
        index = int(start)
        if seen[index]:
            continue
        stack = [index]
        seen[index] = 1
        area = 0
        sum_x = 0
        sum_y = 0
        min_x = max_x = index % width
        min_y = max_y = index // width
        points: list[int] = []
        while stack:
            point = stack.pop()
            y = point // width
            x = point - y * width
            area += 1
            sum_x += x
            sum_y += y
            if x < min_x:
                min_x = x
            elif x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            elif y > max_y:
                max_y = y
            points.append(point)
            if x > 0 and data[point - 1] and not seen[point - 1]:
                seen[point - 1] = 1
                stack.append(point - 1)
            if x + 1 < width and data[point + 1] and not seen[point + 1]:
                seen[point + 1] = 1
                stack.append(point + 1)
            if y > 0 and data[point - width] and not seen[point - width]:
                seen[point - width] = 1
                stack.append(point - width)
            if y + 1 < height and data[point + width] and not seen[point + width]:
                seen[point + width] = 1
                stack.append(point + width)
        if area >= min_area:
            found.append({
                "area": area,
                "sum_x": sum_x,
                "sum_y": sum_y,
                "bbox": (min_x, min_y, max_x, max_y),
                "points": points,
            })
    found.sort(key=lambda item: item["area"], reverse=True)
    return found


def detect_color(frame: bytes, color: str, min_fill: float = 0.28, max_area_fraction: float = 0.22, min_area: int = 250) -> dict:
    """Find the compact, saturated colour blob (eye-in-hand servoing).

    Returns the largest component together with the numbers the picker needs to
    tell a cube from the background: fill (area / axis-aligned box), solidity
    (area / oriented box) and border (how many frame edges the box touches).
    """
    key = _COLOR_KEYS.get(str(color).strip().lower())
    if key is None:
        raise ValueError("只支持 red/green/blue/yellow")
    image = Image.open(io.BytesIO(frame)).convert("RGB")
    pixels = np.asarray(image, dtype=np.float32)
    # Grey-world white balance before the colour test.  The room light is cool,
    # which tints every channel and DROPS the saturation of the blue cube to
    # ~0.16 (it then fails a 0.4 threshold).  Normalising the channel means puts
    # the colours back on the hue circle, a standard pre-step in OpenCV colour
    # tracking pipelines.
    try:
        mean = pixels.reshape(-1, 3).mean(axis=0) + 1e-3
        gain = float(mean.mean()) / mean
        gain = np.clip(gain, 0.75, 1.35)
        pixels = np.clip(pixels * gain, 0.0, 255.0)
    except Exception:
        pass
    hue, saturation, value = _hsv(pixels)
    mask = np.zeros(hue.shape, dtype=bool)
    for low, high in _HUE_WINDOWS[key]:
        mask |= (hue >= low) & (hue <= high)
    mask &= saturation >= _SAT_MIN[key]
    mask &= value >= _VAL_MIN[key]

    height, width = mask.shape
    floor = max(1, int(min_area))
    total = int(mask.sum())
    if total < floor:
        return {"found": False, "color": key, "area": total}

    # Morphological OPEN (erode -> dilate, 3x3) before labelling.  This is the
    # standard cv2.morphologyEx(MORPH_OPEN) cleanup used by every OpenCV colour
    # tracking sample: it deletes 1-2 px speckles (reflections, curtain edges)
    # that used to wobble the box centre from frame to frame.
    try:
        m = mask
        er = m & np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1)
        di = er | np.roll(er, 1, 0) | np.roll(er, -1, 0) | np.roll(er, 1, 1) | np.roll(er, -1, 1)
        if int(di.sum()) >= max(min_area, floor):
            mask = di
    except Exception:
        pass

    components = _components(mask, floor)
    if not components:
        return {"found": False, "color": key, "area": total}

    best = components[0]
    area = best["area"]
    x0, y0, x1, y1 = best["bbox"]
    box_area = max(1, (x1 - x0 + 1) * (y1 - y0 + 1))
    fill = area / box_area
    center_x = best["sum_x"] / area
    center_y = best["sum_y"] / area

    # Oriented (minimum-area) box.  PCA is NOT used: a square blob has an
    # almost isotropic covariance, so its principal axis is numerically random
    # and the marker came out as a diamond 45 degrees off the cube.  A small
    # angle sweep always finds the true edge orientation instead.
    pts = np.empty((area, 2), dtype=np.float32)
    for index, point in enumerate(best["points"]):
        yy = point // width
        pts[index, 0] = point - yy * width
        pts[index, 1] = yy
    mean = pts.mean(axis=0)
    # Fit the box to the CONVEX HULL of the blob, exactly like
    # cv2.minAreaRect(cv2.convexHull(contour)) does: the hull is the true outer
    # extent, so the rectangle ends up exactly the size of the cube instead of
    # being inflated by stray pixels or cut into by percentile trimming.
    fit_pts = pts
    try:
        inside = np.zeros((height, width), dtype=bool)
        inside[pts[:, 1].astype(np.int32), pts[:, 0].astype(np.int32)] = True
        nb = (inside & np.roll(inside, 1, 0)).astype(np.int8)
        nb += (inside & np.roll(inside, -1, 0)).astype(np.int8)
        nb += (inside & np.roll(inside, 1, 1)).astype(np.int8)
        nb += (inside & np.roll(inside, -1, 1)).astype(np.int8)
        by_, bx_ = np.nonzero(inside & (nb < 4))
        boundary = np.stack([bx_, by_], axis=1).astype(np.float32)
        if 8 <= len(boundary) <= 4000:
            order = np.lexsort((boundary[:, 1], boundary[:, 0]))
            bpts = boundary[order]
            def cross(o, a, b):
                return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
            lower = []
            for point in bpts:
                while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
                    lower.pop()
                lower.append(point)
            upper = []
            for point in bpts[::-1]:
                while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
                    upper.pop()
                upper.append(point)
            hull = np.array(lower[:-1] + upper[:-1], dtype=np.float32)
            if len(hull) >= 3:
                fit_pts = hull
    except Exception:
        fit_pts = pts
    px = fit_pts[:, 0] - mean[0]
    py = fit_pts[:, 1] - mean[1]
    solidity = fill
    corners = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    angle = 0.0
    try:
        best_angle = 0
        best_box = None
        for coarse in range(0, 180, 3):
            t = math.radians(coarse)
            c, s = math.cos(t), math.sin(t)
            u = px * c + py * s
            w = -px * s + py * c
            box = float((u.max() - u.min()) * (w.max() - w.min()))
            if best_box is None or box < best_box:
                best_box = box
                best_angle = coarse
        for fine in (best_angle - 2, best_angle - 1, best_angle + 1, best_angle + 2):
            t = math.radians(fine)
            c, s = math.cos(t), math.sin(t)
            u = px * c + py * s
            w = -px * s + py * c
            box = float((u.max() - u.min()) * (w.max() - w.min()))
            if box < best_box:
                best_box = box
                best_angle = fine
        best_angle %= 180
        t = math.radians(best_angle)
        c, s = math.cos(t), math.sin(t)
        u = px * c + py * s
        w = -px * s + py * c
        # Trim the outermost 2 % per side: a few stray pixels would otherwise
        # inflate the marker and the solidity measure beyond the cube.
        # Exact extent of the convex hull -- no percentile trimming needed now
        # that the fit uses the hull instead of every stray pixel.
        a0, a1 = float(u.min()), float(u.max())
        b0, b1 = float(w.min()), float(w.max())
        # The colour mask still carries the cube's own SHADOW on the table, which
        # sticks out on one side and made the drawn box bigger than the cube.
        # Inset by 4 % of each extent per side: ~6 px on a 150 px face, enough to
        # drop the shadow fringe while staying outside the cube body.
        _ia = (a1 - a0) * 0.04
        _ib = (b1 - b0) * 0.04
        a0, a1 = a0 + _ia, a1 - _ia
        b0, b1 = b0 + _ib, b1 - _ib
        if a1 - a0 < 3.0 or b1 - b0 < 3.0:
            a0, a1 = float(u.min()), float(u.max())
            b0, b1 = float(w.min()), float(w.max())
        # Solidity from the untrimmed minimum-area box (the trim is only there
        # to keep a couple of stray pixels from inflating the drawn marker).
        solidity = min(1.0, area / max(1.0, best_box))
        shape_corners = []
        for a, b in ((a0, b0), (a1, b0), (a1, b1), (a0, b1)):
            cx_ = mean[0] + c * a - s * b
            cy_ = mean[1] + s * a + c * b
            shape_corners.append([
                round(float(min(max(cx_, 0.0), width - 1)), 1),
                round(float(min(max(cy_, 0.0), height - 1)), 1),
            ])
        corners = shape_corners
        angle = round(float(best_angle), 1)
    except Exception:
        solidity = fill

    # Orientation from the four corners (same idea as OpenCV minAreaRect +
    # boxPoints): the longest side gives a stable edge direction, and the four
    # side lengths tell whether the marker really is a square face.
    edge_angle = angle
    edges = []
    try:
        for i in range(4):
            xa, ya = corners[i]
            xb, yb = corners[(i + 1) % 4]
            edges.append(round(((xb - xa) ** 2 + (yb - ya) ** 2) ** 0.5, 1))
        k = max(range(4), key=lambda i: edges[i])
        xa, ya = corners[k]
        xb, yb = corners[(k + 1) % 4]
        a = math.degrees(math.atan2(yb - ya, xb - xa)) % 180.0
        if a > 90.0:
            a -= 180.0
        if a > 45.0:
            a -= 90.0
        edge_angle = round(a, 1)
    except Exception:
        edge_angle = angle

    border = 0
    if x0 <= 0:
        border += 1
    if y0 <= 0:
        border += 1
    if x1 >= width - 1:
        border += 1
    if y1 >= height - 1:
        border += 1

    result = {
        "found": True,
        "color": key,
        "area": area,
        "fill": round(fill, 3),
        "solidity": round(float(solidity), 3),
        "border": border,
        "bbox": [x0, y0, x1, y1],
        "center": [round(center_x / width, 3), round(center_y / height, 3)],
        "polygon": corners,
        "angle": angle,
        "edge_angle": edge_angle,
        "edges": edges,
        # 1.0 = perfect square face; below ~0.75 the blob is a partial face or a
        # sliver seen at an angle and is not safe to grasp by its edges.
        "squareness": round(min(edges) / max(edges), 3) if edges and max(edges) > 0 else 0.0,
        "size": [width, height],
    }
    if fill < min_fill or area > width * height * max_area_fraction:
        result["found"] = False
    return result


def analyze_package(frame: bytes) -> dict:
    image = Image.open(io.BytesIO(frame)).convert("RGB")
    pixels = np.asarray(image).astype(np.float32)
    red = pixels[:, :, 0]
    green = pixels[:, :, 1]
    blue = pixels[:, :, 2]
    maximum = pixels.max(axis=2)
    minimum = pixels.min(axis=2)
    saturation = (maximum - minimum) / np.maximum(maximum, 1.0)
    height, width = maximum.shape

    white = (minimum > WHITE_MIN) & (saturation < SAT_MAX)
    warm = (red > 60) & (red > green + 6) & (green > blue + 4) & (saturation > 0.10)
    # The parcel body is kraft brown.  White alone is not enough: a white wall
    # or curtain must never become a parcel with a perfect "label" ratio.
    package_area = int(warm.sum())
    if package_area < PACKAGE_MIN_AREA:
        return {
            "ok": False,
            "found": False,
            "orientation": "unknown",
            "labelRatio": 0.0,
            "packageArea": package_area,
            "whiteArea": 0,
            "bars": 0,
            "destination": "unknown",
            "message": "画面里没有找到足够大的牛皮纸包裹",
            "size": [width, height],
        }

    ys, xs = np.nonzero(warm)
    px0, px1 = int(xs.min()), int(xs.max())
    py0, py1 = int(ys.min()), int(ys.max())
    package_box = max(1, (px1 - px0 + 1) * (py1 - py0 + 1))
    package_fill = package_area / package_box
    if package_fill < 0.22:
        return {
            "ok": False,
            "found": False,
            "orientation": "unknown",
            "labelRatio": 0.0,
            "packageArea": package_area,
            "whiteArea": 0,
            "bars": 0,
            "destination": "unknown",
            "message": "牛皮纸区域太散，不是完整包裹",
            "size": [width, height],
        }

    white_inside = white[py0 : py1 + 1, px0 : px1 + 1]
    white_area = int(white_inside.sum())
    if white_area:
        wys, wxs = np.nonzero(white_inside)
        wx0, wx1 = int(wxs.min()) + px0, int(wxs.max()) + px0
        wy0, wy1 = int(wys.min()) + py0, int(wys.max()) + py0
    else:
        wx0, wx1, wy0, wy1 = px0, px1, py0, py1

    label_ratio = white_area / max(1, package_area)
    if label_ratio > 0.95:
        return {
            "ok": False,
            "found": False,
            "orientation": "unknown",
            "labelRatio": round(float(label_ratio), 3),
            "packageArea": package_area,
            "whiteArea": white_area,
            "bars": 0,
            "destination": "unknown",
            "message": "白色区域超过包裹范围，画面里没有完整包裹",
            "size": [width, height],
        }
    if label_ratio > 0.40:
        orientation = "front"
    elif label_ratio < 0.10:
        orientation = "back"
    else:
        orientation = "misaligned"

    # Count dark vertical bars inside the white label.  A one/two/three-bar
    # destination code is intentionally simple and robust for a demo.
    label_height = max(1, wy1 - wy0 + 1)
    label_width = max(1, wx1 - wx0 + 1)
    label_dark = ((maximum < 95) | ((red + green + blue) < 250))[wy0 : wy1 + 1, wx0 : wx1 + 1]
    column_coverage = label_dark.sum(axis=0) / label_height if label_dark.size else np.zeros(0)
    bars = _groups(column_coverage, 0.25) if label_width > 4 else 0
    if bars <= 1:
        destination = "ganzhou"
    elif bars == 2:
        destination = "nanchang"
    else:
        destination = "shenzhen"

    label_bbox = [wx0, wy0, wx1, wy1]
    package_bbox = [px0, py0, px1, py1]
    return {
        "ok": True,
        "found": True,
        "orientation": orientation,
        "labelRatio": round(float(label_ratio), 3),
        "packageArea": package_area,
        "whiteArea": white_area,
        "bars": int(bars),
        "destination": destination,
        "labelBBox": label_bbox,
        "packageBBox": package_bbox,
        "size": [width, height],
        "message": {
            "front": "面单朝上，正面，可直接分拣",
            "back": "面单朝下，反面，需要翻面",
            "misaligned": "面单比例处于中间，包裹摆放不正",
        }[orientation],
    }
