from PIL import Image
import numpy as np
from pathlib import Path

img = Image.open(r"D:\机械臂操控系统\artifacts\red-false.jpg").convert("RGB")
a = np.asarray(img).astype(float)
r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
mx = a.max(axis=2)
mn = a.min(axis=2)
sat = (mx - mn) / np.maximum(mx, 1)
mask = (r > 55) & (r > g * 1.05) & (b > g * 0.9) & (b > r * 0.8) & (sat > 0.10)
# coarsen
mask = mask[::4, ::4]
h, w = mask.shape
seen = np.zeros_like(mask, dtype=bool)
comps = []
for y in range(h):
    for x in range(w):
        if not mask[y, x] or seen[y, x]:
            continue
        stack = [(y, x)]
        seen[y, x] = True
        pts = []
        while stack:
            cy, cx = stack.pop()
            pts.append((cy, cx))
            for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                ny, nx = cy+dy, cx+dx
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        if len(pts) < 30:
            continue
        ys = [p[0]*4 for p in pts]; xs = [p[1]*4 for p in pts]
        y0,y1,x0,x1=min(ys),max(ys)+3,min(xs),max(xs)+3
        crop = a[y0:y1+1, x0:x1+1]
        cm = mask[(np.array(ys)//4).min():, :]
        area=(y1-y0+1)*(x1-x0+1)
        comps.append((area, (x0,y0,x1,y1), len(pts)*16/area, crop.reshape(-1,3).mean(axis=0)))
comps.sort(reverse=True)
for c in comps[:10]:
    print("area",c[0],"bbox",c[1],"fill",round(c[2],3),"meanRGB",[round(v,1) for v in c[3]])
