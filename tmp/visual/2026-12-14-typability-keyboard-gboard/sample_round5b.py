# -*- coding: utf-8 -*-
"""Round-5 part 2: bottom row, buttons, dark completeness, page-tree evidence."""
from PIL import Image
import numpy as np
import os, colorsys

EV = r"D:\Uniability\Typability\.zcode\evidence"
DENS = 2.625

def load(n): return np.array(Image.open(os.path.join(EV,n)).convert("RGB"))

def bbox(mask):
    ys,xs = np.where(mask)
    if len(xs)==0: return None
    return (int(xs.min()),int(xs.max()),int(ys.min()),int(ys.max()),int(len(xs)))

def near_mask(arr,c,tol=14):
    return (np.abs(arr.astype(int)-np.array(c)).max(axis=2) <= tol)

def runs(mask):
    out=[];s=None
    for i,v in enumerate(mask):
        if v and s is None: s=i
        elif not v and s is not None: out.append((s,i-1)); s=None
    if s is not None: out.append((s,len(mask)-1))
    return out

def sat(c):
    r,g,b=[x/255 for x in c]; return colorsys.rgb_to_hsv(r,g,b)[1]

def report(name, P, capband, funcband, cand_rows):
    arr = load(name); H,W = arr.shape[0], arr.shape[1]
    print("\n===== %s =====" % name)
    y0,y1 = capband  # bottom band (row4)
    cap = near_mask(arr[y0:y1+1], P['cap'], 12)
    colcnt = cap.sum(axis=0)
    capcols = colcnt >= 0.5*cap.shape[0]
    print("  bottom cap runs:", [r for r in runs(capcols.tolist()) if r[1]-r[0]>=5])
    fn = near_mask(arr[y0:y1+1], P['func'], 12)
    fc = fn.sum(axis=0)
    fncols = fc >= 0.5*fn.shape[0]
    print("  bottom func runs:", [r for r in runs(fncols.tolist()) if r[1]-r[0]>=5])
    ac = near_mask(arr[y0:y1+1], P['accent'], 14)
    acols = ac.sum(axis=0)
    accruns = [r for r in runs((acols>=0.5*ac.shape[0]).tolist()) if r[1]-r[0]>=5]
    print("  bottom accent runs:", accruns)
    for (a,b) in accruns:
        sub = ac[:, a:b+1]
        ys,xs = np.where(sub)
        area = len(xs); bboxarea = (xs.max()-xs.min()+1)*(ys.max()-ys.min()+1)
        print("    accent blob x=%d..%d w=%d(%.2fdp) h=%d(%.2fdp) area/bbox=%.3f (circle 0.785)" % (
            a,b,b-a+1,(b-a+1)/DENS, ys.max()-ys.min()+1,(ys.max()-ys.min()+1)/DENS, area/bboxarea))
    # row3 functional widths
    y0,y1 = funcband
    fn = near_mask(arr[y0:y1+1], P['func'], 12)
    fc = fn.sum(axis=0)
    fr = [r for r in runs((fc>=0.5*fn.shape[0]).tolist()) if r[1]-r[0]>=5]
    print("  row3 func runs:", fr, "widths:", [b-a+1 for a,b in fr])
    # candidate bar
    if cand_rows:
        cy0,cy1 = cand_rows
        strip = arr[cy0:cy1+1]
        bg = P['bg']
        d = np.abs(strip.astype(int)-np.array(bg)).max(axis=2)
        print("  cand bar bg @(500,%d): %s" % ((cy0+cy1)//2, tuple(arr[(cy0+cy1)//2,500])))
        print("  cand bar ink px delta>20 total:", int((d>20).sum()), " in x105..974:", int((d[:,105:975]>20).sum()))
        # right button (white in light, dark-cap in dark)
        rc = near_mask(strip, P['cap'], 8)
        cc = rc.sum(axis=0)
        rr = [r for r in runs((cc>=0.5*rc.shape[0]).tolist()) if r[1]-r[0]>=20]
        print("  cand bar right-cap blob runs:", rr)
        ac = near_mask(strip, P['accent'], 14)
        acc = ac.sum(axis=0)
        ar = [r for r in runs((acc>=0.5*ac.shape[0]).tolist()) if r[1]-r[0]>=20]
        print("  cand bar accent runs:", ar)
        for (a,b) in ar:
            ys,xs = np.where(ac[:,a:b+1])
            area=len(xs); ba=(xs.max()-xs.min()+1)*(ys.max()-ys.min()+1)
            print("    accent btn x=%d..%d w=%d(%.2fdp) h=%d(%.2fdp) area/bbox=%.3f" % (a,b,b-a+1,(b-a+1)/DENS, ys.max()-ys.min()+1,(ys.max()-ys.min()+1)/DENS, area/ba))
        # ink color of right button icon
        if rr:
            a,b = rr[0]
            reg = arr[cy0:cy1+1, a:b+1].reshape(-1,3)
            dk = reg[reg.max(axis=1) < 120]
            print("    right button ink darkest:", tuple(dk.min(axis=0)) if len(dk) else None, "n=",len(dk))
        # left accent icon ink
        if ar:
            a,b = ar[0]
            reg = arr[cy0:cy1+1, a:b+1].reshape(-1,3)
            dk = reg[reg.max(axis=1) < 120]
            print("    left accent btn ink darkest:", tuple(dk.min(axis=0)) if len(dk) else None, "n=",len(dk))
        # candidate bar region ink x-ranges
        cols = np.where((d>20).any(axis=0))[0]
        if len(cols):
            print("    ink col groups:", [(int(g[0]),int(g[-1])) for g in np.split(cols, np.where(np.diff(cols)>5)[0]+1)][:12])
    # input-field region ink (above keyboard, y 1150..top-200) to see if text typed
    top = capband[0]
    reg = arr[1150:top-520]
    dk = (reg.max(axis=2) < 120)
    print("  upper region dark px (y1150..%d): %d ; rows with ink: %d" % (top-520, int(dk.sum()), int((dk.sum(axis=1)>2).sum())))
    # sat of every unique-ish color in bottom band
    sub = arr[capband[0]:capband[1]+1].reshape(-1,3)
    uniq, cnt = np.unique(sub, axis=0, return_counts=True)
    top5 = sorted(zip(cnt.tolist(), [tuple(int(x) for x in u) for u in uniq]), reverse=True)[:6]
    print("  bottom band top colors:", [(c,col,"sat=%.3f"%sat(col)) for c,col in top5])

LIGHT = dict(cap=(255,255,255), bg=(238,237,244), func=(221,226,249), accent=(178,197,255))
DARK  = dict(cap=(51,52,58), bg=(30,31,37), func=(69,70,79), accent=(173,199,255))

report("gb_light_letters.png", LIGHT, (2118,2242), (1963,2086), (1533,1615))
report("ty_light_letters.png", LIGHT, (2037,2157), (1884,2004), (1470,1547))
report("gb_dark_letters.png", DARK, (2118,2242), (1963,2086), None)
report("ty_dark_letters.png", DARK, (2037,2157), (1884,2004), None)

# dark candidate bar region: find rows above keyboard containing accent (left btn) and cap-color circle (right btn)
for name, P in (("gb_dark_letters.png", DARK), ("ty_dark_letters.png", DARK)):
    arr = load(name); H,W = arr.shape[0], arr.shape[1]
    ac = near_mask(arr, P['accent'], 14)
    rows = [y for y in range(1200,1600) if ac[y,0:200].sum()>=20]
    print("\n%s dark cand-bar accent rows left:" % name, (rows[0],rows[-1]) if rows else None)
    capm = near_mask(arr, P['cap'], 8)
    rows2 = [y for y in range(1200,1600) if capm[y,940:1075].sum()>=20]
    print("   right cap-circle rows:", (rows2[0],rows2[-1]) if rows2 else None)
    if rows2:
        ym=(rows2[0]+rows2[-1])//2
        print("   right circle color:", tuple(arr[ym,1010]), "accent search in bottom row:", tuple(arr[2118+40,995]) if name.startswith("gb") else tuple(arr[2037+40,995]))
    if rows:
        ym=(rows[0]+rows[-1])//2
        w = int(np.where(ac[ym])[0].max()-np.where(ac[ym])[0].min())+1
        print("   left accent color:", tuple(arr[ym,62]), " circle width:", w)

# search circle in bottom-right, light official & ty: exact accent bbox/area
for name in ("gb_light_letters.png","ty_light_letters.png","ty_dark_letters.png","gb_dark_letters.png"):
    arr = load(name); H,W = arr.shape[0], arr.shape[1]
    P = DARK if "dark" in name else LIGHT
    top = 2037 if name.startswith("ty") else 2118
    region = arr[top:top+121]
    ac = near_mask(region, P['accent'], 16)
    ys,xs = np.where(ac)
    if len(xs):
        area=len(xs); ba=(xs.max()-xs.min()+1)*(ys.max()-ys.min()+1)
        print("%s bottom search blob x=%d..%d w=%d(%.2fdp) h=%d(%.2fdp) area/bbox=%.3f color=%s" % (
            name, xs.min(),xs.max(), xs.max()-xs.min()+1,(xs.max()-xs.min()+1)/DENS, ys.max()-ys.min()+1,(ys.max()-ys.min()+1)/DENS, area/ba, tuple(region[ys[len(ys)//2],xs[len(xs)//2]])))
    else:
        print("%s bottom search blob NONE" % name)
