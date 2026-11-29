"""Project painted court models into a camera image using visible lines."""

import numpy as np

# USA Pickleball Official Rulebook, section 3 and figure 3-1.
# https://usapickleball.org/docs/rules/USAP-Official-Rulebook.pdf
_PICKLEBALL_WIDTH = 20 * 0.3048
_PICKLEBALL_LENGTH = 44 * 0.3048
_NEAR_KITCHEN = (22 - 7) * 0.3048
_FAR_KITCHEN = (22 + 7) * 0.3048

COURTS = {  # width, length (m), x lines, y lines (court plane, y=0 near baseline), extra segments ((x0,y0),(x1,y1))
    "tennis": dict(W=10.97, L=23.77, xs=[0, 1.37, 9.60, 10.97], ys=[0, 5.485, 18.285, 23.77], seg=[((5.485, 5.485), (5.485, 18.285))]),
    "padel": dict(W=10.0, L=20.0, xs=[0, 10.0], ys=[0, 3.05, 16.95, 20.0], seg=[((5, 3.05), (5, 16.95))]),
    "pickleball": dict(
        W=_PICKLEBALL_WIDTH,
        L=_PICKLEBALL_LENGTH,
        xs=[0, _PICKLEBALL_WIDTH],
        ys=[0, _NEAR_KITCHEN, _FAR_KITCHEN, _PICKLEBALL_LENGTH],
        seg=[
            ((_PICKLEBALL_WIDTH / 2, 0), (_PICKLEBALL_WIDTH / 2, _NEAR_KITCHEN)),
            ((_PICKLEBALL_WIDTH / 2, _FAR_KITCHEN), (_PICKLEBALL_WIDTH / 2, _PICKLEBALL_LENGTH)),
        ],
        net_height_m=34 * 0.0254,
    ),
}


def _fit_court(img, sport, *, require_pickleball=False, render_overlay=True):
    import cv2

    model = COURTS[sport]
    h, w = img.shape[:2]
    if img.ndim == 2:
        gray = img
        bright = gray > 110
    else:
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bright = (hsv[..., 1] < 130) & (hsv[..., 2] > 110)  # Clay lines are tinted (S~90).
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    mask = ((th > 20) & bright).astype(np.uint8) * 255
    mask[: int(h * 0.05)] = 0
    segs = cv2.HoughLinesP(mask, 1, np.pi / 360, 60, minLineLength=max(30, w // 25), maxLineGap=12)
    if segs is None or len(segs) < 4:
        return dict(detected=False, reason="too few line segments"), None
    L = []
    for x1, y1, x2, y2 in segs.reshape(-1, 4).astype(float):
        ang = np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180
        a, b = y1 - y2, x2 - x1
        n = np.hypot(a, b)
        a, b = a / n, b / n
        c = -(a * x1 + b * y1)
        L.append((ang, a, b, c, np.hypot(x2 - x1, y2 - y1), (x1 + x2) / 2, (y1 + y2) / 2))

    def cluster(lines, key):
        lines = sorted(lines, key=key)
        out = []
        for l in lines:
            if out and abs(key(l) - key(out[-1][-1])) < 10 and abs(((l[0] - out[-1][-1][0] + 90) % 180) - 90) < 4:
                out[-1].append(l)
            else:
                out.append([l])
        res = []
        for g in out:
            wts = np.array([x[4] for x in g])
            i = int(np.argmax(wts))
            res.append((g[i], float(wts.sum())))
        return [l for l, _ in sorted(res, key=lambda z: -z[1])]

    horiz = [l for l in L if min(l[0], 180 - l[0]) < 15]
    max_slant = 90 if require_pickleball else 89
    slant = [l for l in L if 15 <= min(l[0], 180 - l[0]) <= max_slant]
    H_ = cluster(horiz, key=lambda l: l[6])[:6]
    S_ = cluster(slant, key=lambda l: l[5] + (h - l[6]) * (np.cos(np.radians(l[0]))) / max(1e-3, abs(np.sin(np.radians(l[0])))))[:6]
    if len(H_) < 2 or len(S_) < 2:
        return dict(detected=False, reason=f"lines: {len(H_)} horizontal, {len(S_)} slanted"), None
    dist = cv2.distanceTransform(255 - mask, cv2.DIST_L2, 3)
    W_, Lm = model["W"], model["L"]
    mlines = [((x, 0), (x, Lm)) for x in model["xs"]] + [((0, y), (W_, y)) for y in model["ys"]] + model["seg"]
    samp = []
    for (x0, y0), (x1, y1) in mlines:
        for t in np.linspace(0, 1, 40):
            samp.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    samp = np.array(samp, np.float32)
    full = np.array([(0, 0), (W_, 0), (W_, Lm), (0, Lm)], np.float32)

    def inter(l1, l2):
        a1, b1, c1 = l1[1:4]
        a2, b2, c2 = l2[1:4]
        d = a1 * b2 - a2 * b1
        if abs(d) < 1e-6:
            return None
        return ((b1 * c2 - b2 * c1) / d, (a2 * c1 - a1 * c2) / d)

    best = None
    ypairs = [(model["ys"][i], model["ys"][j]) for i in range(len(model["ys"])) for j in range(i + 1, len(model["ys"]))]
    xpairs = [(model["xs"][i], model["xs"][j]) for i in range(len(model["xs"])) for j in range(i + 1, len(model["xs"]))]
    if sport != "tennis":
        xpairs = [(0, W_)]
    if require_pickleball:
        # Test the common full-baseline fit first. Kitchen lines also provide
        # anchors when the ends of a baseline extend beyond the image.
        ypairs.remove((0, Lm))
        ypairs.insert(0, (0, Lm))
        centre = W_ / 2
        kitchen_depth = _FAR_KITCHEN - _NEAR_KITCHEN
        # Skip the middle around the net and the two kitchen-line junctions.
        gap_y = _NEAR_KITCHEN + kitchen_depth * np.r_[np.linspace(0.15, 0.35, 12), np.linspace(0.65, 0.85, 12)]
        gap = np.column_stack((np.full_like(gap_y, centre), gap_y)).astype(np.float32)
    for i in range(len(H_)):
        for j in range(len(H_)):
            if i == j or H_[i][6] <= H_[j][6]:
                continue  # i = lower in image = nearer
            for k in range(len(S_)):
                for m in range(len(S_)):
                    if k == m:
                        continue
                    pts = [inter(H_[i], S_[k]), inter(H_[i], S_[m]), inter(H_[j], S_[m]), inter(H_[j], S_[k])]
                    if any(p is None for p in pts):
                        continue
                    pts = np.array(pts, np.float32)
                    if pts[0, 0] >= pts[1, 0] or pts[3, 0] >= pts[2, 0]:
                        continue
                    if np.abs(pts).max() > 4 * max(w, h):
                        continue
                    for ya, yb in ypairs:
                        for xa, xb in xpairs:
                            dst = np.array([(xa, ya), (xb, ya), (xb, yb), (xa, yb)], np.float32)
                            try:
                                Hc2i = cv2.getPerspectiveTransform(dst, pts)
                            except cv2.error:
                                continue
                            cc = cv2.perspectiveTransform(full[None], Hc2i)[0]
                            if cv2.contourArea(cc) < 0.05 * w * h or not cv2.isContourConvex(cc.astype(np.float32)):
                                continue
                            if (cc[1, 0] - cc[0, 0]) < 0.9 * (cc[2, 0] - cc[3, 0]) or max(cc[2, 1], cc[3, 1]) > min(cc[0, 1], cc[1, 1]) - 0.05 * h:
                                continue
                            pr = cv2.perspectiveTransform(samp[None], Hc2i)[0]
                            ok = (pr[:, 0] >= 0) & (pr[:, 0] < w) & (pr[:, 1] >= 0) & (pr[:, 1] < h)
                            if ok.mean() < 0.6:
                                continue
                            d = np.full(len(pr), 20.0)
                            d[ok] = dist[pr[ok, 1].astype(int), pr[ok, 0].astype(int)]
                            good = (d < 3).reshape(-1, 40)
                            if require_pickleball:
                                # Score only observable paint, but require support on
                                # every line. Entirely hidden baselines still abstain.
                                visible = ok.reshape(-1, 40).sum(axis=1)
                                if (visible < 16).any() or (good.sum(axis=1) < 0.65 * visible).any():
                                    continue
                                gap_px = cv2.perspectiveTransform(gap[None], Hc2i)[0]
                                gx, gy = np.floor(gap_px).astype(int).T
                                if ((gx >= 0) & (gx < w) & (gy >= 0) & (gy < h)).all():
                                    # The raised net tape may cross one of the two intervals in projection.
                                    gap_support = (dist[gy, gx] < 3).reshape(2, -1).mean(axis=1)
                                    if gap_support.min() < 0.25:
                                        return dict(detected=True), None
                                continue
                            P = pr.reshape(-1, 40, 2)
                            step = np.hypot(*np.diff(P, axis=1).transpose(2, 0, 1))
                            expl = float((step * (good[:, 1:] & good[:, :-1])).sum())  # image px of model lines on detected lines
                            sup = float(np.mean(d[ok] < 3))
                            err = float(np.median(np.minimum(d[ok], 20)))
                            if best is None or expl > best[3]:
                                best = (sup, err, Hc2i, expl)
    if best is None:
        return dict(detected=False, reason="no valid court hypothesis"), None
    sup, err, Hc2i, expl = best
    corners = cv2.perspectiveTransform(np.array([[(0, 0), (W_, 0), (W_, Lm), (0, Lm)]], np.float32), Hc2i)[0]
    Hi2c = np.linalg.inv(Hc2i)
    Hi2c /= Hi2c[2, 2]
    vis = None
    if render_overlay:
        vis = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img.copy()
        pr = cv2.perspectiveTransform(samp[None], Hc2i)[0]
        for px, py in pr:
            if 0 <= px < w and 0 <= py < h:
                cv2.circle(vis, (int(px), int(py)), 2, (0, 0, 255), -1)
    return dict(
        detected=bool(sup >= 0.65),
        weak=bool(0.5 <= sup < 0.65),
        line_support=round(sup, 3),
        reproj_err_px_median=round(err, 2),
        corners_px=corners.round(1).tolist(),
        H_img2court=Hi2c.tolist(),
        court_m=[W_, Lm],
        note="corners: near-left, near-right, far-right, far-left; line_support = share of in-image model-line samples within 3 px of a detected line; hypothesis chosen by explained line length",
    ), vis


def fit_court(frames, sport, *, render_overlay=True):
    """Fit grayscale or BGR frames and optionally return a BGR diagnostic overlay."""
    image = frames[0] if len(frames) == 1 else np.median(np.stack(frames), axis=0).astype(np.uint8)
    return _fit_court(image, sport, render_overlay=render_overlay)


def detect_pickleball(frame):
    """Require projected baselines, sidelines, kitchen lines and split service centres."""
    fit, _ = _fit_court(frame, "pickleball", require_pickleball=True)
    return fit["detected"]
