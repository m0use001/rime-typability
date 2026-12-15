# -*- coding: utf-8 -*-
"""Round-5 independent visual sampling: one pass, all pixels/geometry."""
from PIL import Image
import numpy as np
import colorsys, math, os

EV = r"D:\Uniability\Typability\.zcode\evidence"
DENS = 2.625

LIGHT = dict(cap=(255,255,255), bg=(238,237,244), func=(221,226,249), accent=(178,197,255),
             text=(26,28,30))
DARK  = dict(cap=(51,52,58), bg=(30,31,37), func=(69,70,79), accent=(173,199,255),
             text=(227,227,232))

def load(name):
    return Image.open(os.path.join(EV, name)).convert("RGB")

def near(px, c, tol=12):
    return abs(px[0]-c[0]) <= tol and abs(px[1]-c[1]) <= tol and abs(px[2]-c[2]) <= tol

def runs_from_mask(mask):
    out = []; s = None
    for i, v in enumerate(mask):
        if v and s is None: s = i
        elif not v and s is not None:
            out.append((s, i-1)); s = None
    if s is not None: out.append((s, len(mask)-1))
    return out

def sat(c):
    r,g,b = [x/255 for x in c]
    h,s,v = colorsys.rgb_to_hsv(r,g,b)
    return s, v

def lum(c):
    def f(x):
        x = x/255
        return x/12.92 if x <= 0.03928 else ((x+0.055)/1.055)**2.4
    return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2])

def contrast(a,b):
    la,lb = lum(a),lum(b)
    hi,lo = max(la,lb),min(la,lb)
    return (hi+0.05)/(lo+0.05)

def band_runs(arr, cap, thr=0.5):
    """columns whose cap-color count >= thr*bandheight"""
    h = arr.shape[0]
    colcnt = (np.abs(arr.astype(int)-np.array(cap)).max(axis=2) <= 12).sum(axis=0)
    mask = colcnt >= thr*h
    return runs_from_mask(mask.tolist()), colcnt

def find_bands(arr, cap, mincount=100):
    m = (np.abs(arr.astype(int)-np.array(cap)).max(axis=2) <= 12)
    cnt = m.sum(axis=1)
    bands = []
    y = 0; H = arr.shape[0]
    while y < H:
        if cnt[y] >= mincount:
            y0 = y
            while y < H and cnt[y] >= mincount: y += 1
            bands.append((y0, y-1))
        else:
            y += 1
    return bands

def circle_fit(pts):
    n = len(pts)
    if n < 5: return None
    sx=sy=sxx=syy=sxy=sz=szx=szy=0.0
    for x,y in pts:
        z = x*x+y*y
        sx+=x; sy+=y; sxx+=x*x; syy+=y*y; sxy+=x*y; sz+=z; szx+=z*x; szy+=z*y
    A = np.array([[sxx,sxy,sx],[sxy,syy,sy],[sx,sy,n]], float)
    b = np.array([szx,szy,sz], float)
    try:
        A2 = np.vstack([A[:2], A[2]])
        c,_,_,_ = np.linalg.lstsq(A2, b, rcond=None)
        cx, cy = c[0]/2, c[1]/2
        r = math.sqrt(c[2]+cx*cx+cy*cy)
        return cx, cy, r
    except Exception:
        return None

def analyze_letters(name, P):
    im = load(name); arr = np.array(im)
    W,H = arr.shape[1], arr.shape[0]
    print("\n===== %s  (%dx%d) =====" % (name, W, H))
    bands = find_bands(arr, P['cap'], mincount=100)
    print("cap bands (y0,y1,h):", [(a,b,b-a+1) for a,b in bands])
    info = {}
    for (y0,y1) in bands:
        sub = arr[y0:y1+1]
        rr,_ = band_runs(sub, P['cap'])
        rr = [r for r in rr if r[1]-r[0] >= 5]
        print("  band y=%d..%d h=%d capruns=%d widths=%s" % (y0,y1,y1-y0+1,len(rr),[r[1]-r[0]+1 for r in rr]))
        info[(y0,y1)] = rr
    # row1 = band with 10 cap runs; row2 = 9 cap runs
    r1 = r2 = None
    for k, rr in info.items():
        if len(rr) == 10: r1 = (k, rr)
        if len(rr) == 9: r2 = (k, rr)
    if r1 and r2:
        (y1a,y1b), rr1 = r1
        (y2a,y2b), rr2 = r2
        L1, R1 = rr1[0][0], rr1[-1][1]
        L2, R2 = rr2[0][0], rr2[-1][1]
        w1 = [b-a+1 for a,b in rr1]; w2 = [b-a+1 for a,b in rr2]
        per1 = [rr1[i+1][0]-rr1[i][0] for i in range(len(rr1)-1)]
        per2 = [rr2[i+1][0]-rr2[i][0] for i in range(len(rr2)-1)]
        print("  ROW1 runs:", rr1)
        print("  ROW2 runs:", rr2)
        print("  ROW1 widths=%s periods=%s" % (w1, per1))
        print("  ROW2 widths=%s periods=%s" % (w2, per2))
        print("  C3 offset L2-L1 = %d px (%.3f dp)" % (L2-L1, (L2-L1)/DENS))
        print("  C3 row1 outer: L1=%d R1=%d ; row2 outer: L2=%d R2=%d" % (L1,R1,L2,R2))
        print("  C3 margin-left(img) = %d px ; margin-right(img) = %d px ; diff=%d" % (L2, W-1-R2, abs(L2-(W-1-R2))))
        print("  C3 inset-vs-row1: left inset=%d right inset=%d diff=%d" % (L2-L1, R1-R2, abs((L2-L1)-(R1-R2))))
        print("  C3 width mean r1=%.2f r2=%.2f diff=%.2f ; width range r1=%d..%d r2=%d..%d" %
              (np.mean(w1), np.mean(w2), np.mean(w1)-np.mean(w2), min(w1), max(w1), min(w2), max(w2)))
        print("  C2 key height r1=%d px (%.2f dp)" % (y1b-y1a+1, (y1b-y1a+1)/DENS))
        gap = y2a-(y1b+1)
        print("  C2 row gap = %d px (%.2f dp)" % (gap, gap/DENS))
        # corner radius: top-left of first row1 key
        sub = arr[y1a:y1b+1]
        colcnt = (np.abs(sub.astype(int)-np.array(P['cap'])).max(axis=2) <= 12).sum(axis=0)
        hband = sub.shape[0]
        pts = []
        for yy in range(0, min(40, hband)):
            thr = int(0.5*hband)
            xs = np.where(colcnt[:80] >= thr)[0]
            if len(xs) == 0: continue
            x = int(xs[0])
            if (x - L1) <= 32 and yy <= 32:
                pts.append((x, yy))
        fit = circle_fit(pts)
        if fit:
            print("  C2 corner radius (50%%-cov circle fit) = %.1f px = %.2f dp (n=%d)" % (fit[2], fit[2]/DENS, len(pts)))
        # hint digits in row1: top-right of each cap
        for i,(a,b) in enumerate(rr1):
            x0 = b-34; x1 = b-4; y0 = y1a+4; y1 = y1a+34
            if x0 < a: continue
            reg = arr[y0:y1+1, x0:x1+1].reshape(-1,3)
            d = np.abs(reg.astype(int)-np.array(P['cap'])).max(axis=1)
            ink = reg[d > 18]
            if len(ink):
                ymin = 0; 
                dark = ink[np.abs(ink.astype(int)-np.array(P['text'])).max(axis=1).argmin()]
                # ink bbox height
                regm = (np.abs(arr[y0:y1+1, x0:x1+1].astype(int)-np.array(P['cap'])).max(axis=2) > 18)
                rows = np.where(regm.any(axis=1))[0]
                hgt = (rows[-1]-rows[0]+1) if len(rows) else 0
                print("    hint key%d ink_px=%d darkest=%s ink_h=%dpx(%.2fdp)" % (i, len(ink), tuple(int(x) for x in dark), hgt, hgt/DENS))
            else:
                print("    hint key%d NO INK" % i)
    return im, arr, bands, info

for name, P in (("gb_light_letters.png", LIGHT), ("ty_light_letters.png", LIGHT),
                ("gb_dark_letters.png", DARK), ("ty_dark_letters.png", DARK)):
    im, arr, bands, info = analyze_letters(name, P)
    W,H = arr.shape[1], arr.shape[0]
    # ---- color sampling on known spots
    # keyboard bottom row search circle: accent color pixels bbox
    acc = (np.abs(arr.astype(int)-np.array(P['accent'])).max(axis=2) <= 14)
    ys,xs = np.where(acc)
    print("  accent pixels: n=%d bbox x=%d..%d y=%d..%d" % (len(xs), xs.min(), xs.max(), ys.min(), ys.max()) if len(xs) else "  accent none")
    # candidate-bar region buttons
    top = bands[0][0] if bands else 0
    # right white button in light / right dark button in dark
    # find rows in [top-450, top-40] with accent/white blobs near right edge
    def blob_rows(mask, x0, x1, y0, y1, minpx=40):
        out=[]
        for y in range(max(0,y0), min(H,y1)):
            if mask[y, x0:x1].sum() >= minpx: out.append(y)
        if not out: return None
        return (out[0], out[-1])
    region = (top-500, top-20)
    right_acc = blob_rows(acc, 900, W-1, *region, minpx=30)
    print("  right accent button rows:", right_acc)
    if right_acc:
        ymid = (right_acc[0]+right_acc[1])//2
        print("  right accent color @ymid:", tuple(arr[ymid, 985]))
    white = (np.abs(arr.astype(int)-np.array(P['cap'])).max(axis=2) <= 6)
    right_w = blob_rows(white, 900, W-1, *region, minpx=30)
    print("  right white/dark-cap button rows:", right_w)
    if right_w:
        ymid = (right_w[0]+right_w[1])//2
        print("  right white button color:", tuple(arr[ymid, 1010]))
    left_acc = blob_rows(acc, 0, 200, *region, minpx=30)
    print("  left accent button rows:", left_acc)
    if left_acc:
        ymid = (left_acc[0]+left_acc[1])//2
        print("  left accent color:", tuple(arr[ymid, 62]))
        print("  left accent circle width:", (np.where(acc[ymid])[0].max() - np.where(acc[ymid])[0].min()) + 1)
    # candidate bar bg + ink in middle
    if left_acc:
        cb_y = (left_acc[0]+left_acc[1])//2
        print("  candidate bar bg @(500,%d): %s" % (cb_y, tuple(arr[cb_y, 500])))
        strip = arr[left_acc[0]:left_acc[1]+1, 105:975].astype(int)
        d = np.abs(strip - np.array(P['bg'])).max(axis=2)
        print("  candidate bar ink px (delta>20) x105..974:", int((d>20).sum()))
    # keyboard background sample in gap between rows 1 and 2
    if bands:
        y0,y1 = bands[0]
        print("  bg sample in row gap:", tuple(arr[(y1+2) if (y1+2)<H else y1, 540]))
    # dark/light functional key colors: use band with 7 cap runs (row3)
    for k, rr in info.items():
        if len(rr) == 7:
            y0,y1 = k
            ymid = (y0+y1)//2
            print("  row3 y=%d..%d; left of first cap sample %s ; right of last cap sample %s" %
                  (y0,y1, tuple(arr[ymid, max(0,rr[0][0]-45)]), tuple(arr[ymid, min(W-1, rr[-1][1]+45)])))
            break
    # contrast checks
    print("  contrast text/cap=%.2f text/bg=%.2f text/func=%.2f" % (
        contrast(P['text'],P['cap']), contrast(P['text'],P['bg']), contrast(P['text'],P['func'])))
    for k,v in (("bg",P['bg']),("cap",P['cap']),("func",P['func']),("accent",P['accent'])):
        s,vv = sat(v); print("    sat %s=%.3f val=%.3f" % (k,s,vv))
    # error-red pixels
    r,g,b = arr[...,0].astype(int), arr[...,1].astype(int), arr[...,2].astype(int)
    red = int(((r>140)&(r>1.6*g)&(r>1.6*b)).sum())
    print("  red-ish pixels:", red, "of", arr.shape[0]*arr.shape[1])

# ---- other pages: structure stats
for name in ("ty_light_symbols.png","ty_light_emoji.png","ty_light_clipboard.png"):
    im = load(name); arr = np.array(im); W,H = arr.shape[1], arr.shape[0]
    print("\n===== %s (%dx%d) =====" % (name, W, H))
    bands = find_bands(arr, LIGHT['cap'], mincount=100)
    print("  cap bands:", [(a,b,b-a+1) for a,b in bands])
    for (y0,y1) in bands:
        rr,_ = band_runs(arr[y0:y1+1], LIGHT['cap'])
        rr = [r for r in rr if r[1]-r[0] >= 5]
        print("    band y=%d..%d runs=%d widths=%s" % (y0,y1,len(rr),[b-a+1 for a,b in rr][:12]))
    r,g,b = arr[...,0].astype(int), arr[...,1].astype(int), arr[...,2].astype(int)
    colorful = int(((arr.max(axis=2).astype(int)-arr.min(axis=2).astype(int)) > 60).sum())
    print("  colorful px(>60 range):", colorful)
    dark = (arr.max(axis=2) < 120)
    rowcnt = dark.sum(axis=1)
    text_rows = [(y,int(c)) for y,c in enumerate(rowcnt) if c > 3]
    # compress into bands
    bands2=[]
    for y,c in text_rows:
        if bands2 and y == bands2[-1][1]+1: bands2[-1]=(bands2[-1][0],y,c)
        else: bands2.append((y,y,c))
    print("  dark-text row bands (top 20):", [(a,b,c) for a,b,c in bands2[:20]])
