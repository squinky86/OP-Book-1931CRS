#!/usr/bin/env python3
"""Auditable staff-rule rectification using original RGB pixels.

The analysis mask is never used as output. Fifty separate rule curves can be
mapped on a ten-staff page; an expanded canvas preserves the source rectangle.
Unreviewed automatic detections are explicitly marked as requiring review.
"""
from __future__ import annotations


import cv2
import numpy as np
from PIL import Image
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, median_filter
from scipy.signal import find_peaks

ALGORITHM = "source-staff-rules-expanded-v1"
DEFAULTS = {"column_step": 8, "window_radius": 4, "padding": 20,
            "minimum_rule_support": 0.40, "minimum_staff_width": 0.50,
            "minimum_jacobian": 0.35, "maximum_jacobian": 2.5,
            "horizontal_rectification": False, "analysis_polygon": None}


def _analysis_mask(image):
    gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                cv2.THRESH_BINARY_INV, 31, 12).astype(np.float32) / 255


def detect_staff_seeds(mask):
    """Detect staff-band candidates using a page-wide common rule spacing.

    A second pass prevents dense chords from masquerading as half-spaced staffs.
    Independent reference columns supplement bands hidden by notes at one x.
    All automatic results still require explicit source-overlay review.
    """
    height, width = mask.shape
    references=[round(width*f) for f in (0.28,0.40,0.53,0.64)]
    profiles=[maximum_filter1d(mask[:,x-6:x+7].mean(axis=1),size=3) for x in references]
    def candidates(spacings):
        alternatives=[]
        for x,p in zip(references,profiles):
            rows=np.arange(2,height-2);best=np.zeros(height);ds=np.zeros(height)
            for spacing in spacings:
                ys=np.rint(rows[:,None]+np.arange(-2,3)*spacing).astype(int)
                valid=(ys[:,0]>=0)&(ys[:,-1]<height)
                strength=p[np.clip(ys,0,height-1)]
                score=.60*strength.mean(axis=1)+.40*strength.min(axis=1)
                score[~valid]=0
                take=score>best[rows]
                best[rows[take]]=score[take];ds[rows[take]]=spacing
            peaks,_=find_peaks(best,height=.65,distance=25)
            chosen=[]
            for y in sorted(peaks,key=lambda v:-best[v]):
                d=ds[y]
                if all(abs(y-other[0])>4.7*max(d,other[1]) for other in chosen):
                    chosen.append((int(y),float(d),float(best[y])))
            alternatives.append([{"x":x,"rule_y":[float(y+k*d) for k in range(-2,3)],
                                  "status":"automatic-unreviewed","seed_support":score}
                                 for y,d,score in sorted(chosen)])
        return alternatives
    first=candidates(np.arange(7,27.1,.5))
    spaces=[np.median(np.diff(s["rule_y"])) for seeds in first for s in seeds]
    if not spaces:return []
    common=float(np.median(spaces))
    alternatives=candidates(np.arange(max(7,common*.82),min(27,common*1.18)+.01,.25))
    ranked=sorted(alternatives,key=lambda a:(len(a),sum(s["seed_support"] for s in a)),reverse=True)
    chosen=list(ranked[0])
    for seeds in ranked[1:]:
        for seed in seeds:
            if all(abs(seed["rule_y"][2]-old["rule_y"][2])>3.3*common for old in chosen):
                chosen.append(seed)
    return sorted(chosen,key=lambda s:s["rule_y"][2])


def _trace_staff(mask, seed, options):
    height,width=mask.shape
    reference_x=int(seed["x"])
    reference_rows=np.asarray(seed["rule_y"],dtype=float)
    if len(reference_rows)!=5 or not np.all(np.diff(reference_rows)>0):
        raise ValueError("Each staff seed must contain five ordered rule rows")
    spacing=float(np.median(np.diff(reference_rows)))
    columns=np.array(sorted(set(range(8,width-8,options["column_step"]))|{reference_x}))
    ref=int(np.where(columns==reference_x)[0][0])
    radius=options["window_radius"]
    raw=np.array([mask[:,max(0,x-radius):min(width,x+radius+1)].mean(axis=1) for x in columns])
    profiles=maximum_filter1d(raw,size=3,axis=1)
    center0=float(reference_rows[2])
    centers=np.full(len(columns),np.nan); spaces=np.full(len(columns),np.nan)
    supports=np.zeros((len(columns),5)); centers[ref]=center0;spaces[ref]=spacing
    supports[ref]=profiles[ref,np.rint(reference_rows).astype(int)]
    visible_rules=np.ones((len(columns),5),bool)
    for region in seed.get("partial_visibility",[]):
        selected=(columns>=region["x"][0])&(columns<=region["x"][1])
        visible_rules[selected]=False
        for rule in region["rules"]:visible_rules[selected,rule-1]=True
    for direction in (-1,1):
        previous=center0;previous_spacing=spacing;slope=0.0
        for i in range(ref+direction,len(columns) if direction>0 else -1,direction):
            dx=float(columns[i]-columns[i-direction])
            predicted=previous+slope*dx
            ys=np.arange(round(predicted)-8,round(predicted)+9,dtype=float)
            ds=np.arange(max(spacing-2.0,previous_spacing-.75),min(spacing+2.0,previous_spacing+.75)+.01,.25)
            yy=(ys[:,None,None]+ds[None,:,None]*np.arange(-2,3)).round().astype(int)
            valid=(yy[:,:,0]>=0)&(yy[:,:,-1]<height)
            vals=profiles[i,np.clip(yy,0,height-1)]
            # Four strong rules survive a notehead or a single broken print rule.
            observed=vals[:,:,visible_rules[i]]
            score=.65*observed.mean(axis=2)+.35*np.sort(observed,axis=2)[:,:,min(1,observed.shape[2]-1)]
            score-=.025*np.abs(ys[:,None]-predicted)+.08*np.abs(ds[None,:]-previous_spacing)
            score[~valid]=-1e6
            j,k=np.unravel_index(np.argmax(score),score.shape)
            center=float(ys[j]);dist=float(ds[k]);support=vals[j,k]
            centers[i]=center;spaces[i]=dist;supports[i]=support
            new_slope=(center-previous)/dx
            slope=.30*slope+.70*np.clip(new_slope,-1.1,1.1)
            previous=center;previous_spacing=dist
    # Reference seeds anchor phase; regularize only measured center and spacing.
    centers=gaussian_filter1d(median_filter(centers,size=3,mode="nearest"),.8,mode="nearest")
    spaces=gaussian_filter1d(median_filter(spaces,size=5,mode="nearest"),1.8,mode="nearest")
    robust_support=np.array([np.sort(v[keep])[min(1,keep.sum()-1)] for v,keep in zip(supports,visible_rules)])
    left_limit,right_limit=seed.get("visible_x",[0,width-1])
    good=(robust_support>=options["minimum_rule_support"])&(columns>=left_limit)&(columns<=right_limit)
    # Stop at a run of missing evidence instead of forcing a path through margins.
    left=ref;right=ref;misses=0
    for i in range(ref-1,-1,-1):
        misses=0 if good[i] else misses+1
        if misses>=4:break
        if good[i]:left=i
    misses=0
    for i in range(ref+1,len(columns)):
        misses=0 if good[i] else misses+1
        if misses>=4:break
        if good[i]:right=i
    if (columns[right]-columns[left])/width<options["minimum_staff_width"]:
        raise ValueError("Staff rule evidence spans too little of the page")
    use=np.arange(left,right+1); xs=columns[use].astype(float)
    central=centers[use];local_spacing=spaces[use]
    # For each of five rules, measure along a small segment tangent to the
    # observed curve. This works near the gutter where horizontal profiles blur.
    preliminary=central[:,None]+local_spacing[:,None]*np.arange(-2,3)
    refined=np.zeros_like(preliminary);evidence=np.zeros_like(preliminary)
    for line in range(5):
        curve=preliminary[:,line]
        slopes=np.gradient(curve,xs)
        offsets=np.arange(-3.0,3.01,.5)
        for j,(x,y,slope) in enumerate(zip(xs,curve,slopes)):
            xx=np.arange(max(0,int(x)-12),min(width,int(x)+13))
            yy=np.rint(y+slope*(xx-x)+offsets[:,None]).astype(int)
            vals=mask[np.clip(yy,0,height-1),xx[None,:]].mean(axis=1)
            score=vals-.025*np.abs(offsets)
            best=int(np.argmax(score))
            if visible_rules[use[j],line]:
                refined[j,line]=y+offsets[best]
                evidence[j,line]=vals[best]
            else:
                # Geometry inferred from the explicitly visible rules; no ink
                # is generated in an occluded source region.
                refined[j,line]=y
                evidence[j,line]=0
        refined[:,line]=gaussian_filter1d(median_filter(refined[:,line],size=3,mode="nearest"),.8,mode="nearest")
    if not np.all(np.diff(refined,axis=1)>spacing*.55):
        raise ValueError("Traced rules cross or lose their ordering")
    # Outside observed print, use constant displacement, not an invented rule.
    target_rows=np.interp(reference_x,xs,refined[:,0])+np.arange(5)*float(np.median(np.diff(refined,axis=1)))
    controls=[]
    for line in range(5):
        row=refined[:,line]
        controls.append({"target_y":float(target_rows[line]),
                         "x":[0.0,*xs.tolist(),float(width-1)],
                         "source_y":[float(row[0]),*row.tolist(),float(row[-1])],
                         "staff_order":seed.get("staff_order"),"rule":line+1,
                         "observed_x":[float(xs[0]),float(xs[-1])]})
    return controls,{
        "staff_order":seed.get("staff_order"),"seed":seed,
        "observed_x":[int(xs[0]),int(xs[-1])],"rule_count":5,
        "median_rule_support":[round(float(v),4) for v in np.median(evidence,axis=0)],
        "low_support_fraction":[round(float(v),4) for v in np.mean(evidence<.4,axis=0)],
        "sample_x":xs.tolist(),"sample_rule_y":refined.round(4).tolist(),
        "sample_support":evidence.round(4).tolist(),
        "partial_visibility":seed.get("partial_visibility",[]),
        "status":"traced-requires-native-visual-review"}


def build_inverse_maps(width,height,controls,settings=None):
    """Return inverse maps and diagnostics, extending canvas to preserve source.

    Unlike the historical mapper, source boundary rows are not fixed to their
    old target heights. Outside the observed rules the mapping has unit vertical
    scale. Every source column from y=0 through y=height-1 remains represented.
    """
    options=DEFAULTS|(settings or {})
    if len(controls)<2:raise ValueError("At least two staff-rule controls required")
    columns=np.arange(width,dtype=float)
    rows=[];targets=[]
    for c in controls:
        x=np.asarray(c["x"],float);y=np.asarray(c["source_y"],float)
        if (len(x)<2 or len(x)!=len(y) or x[0]!=0 or x[-1]!=width-1
            or not np.isfinite(x).all() or not np.isfinite(y).all()
            or not np.all(np.diff(x)>0) or not np.isfinite(c["target_y"])
            or y.min()<0 or y.max()>height-1):
            raise ValueError("Invalid control curve")
        rows.append(PchipInterpolator(x,y)(columns));targets.append(float(c["target_y"]))
    rows=np.array(rows);targets=np.array(targets)
    if not np.all(np.diff(targets)>0) or not np.all(np.diff(rows,axis=0)>0):
        raise ValueError("Staff-rule control curves cross or fold")
    top=targets[0]-rows[0]
    bottom=targets[-1]+(height-1-rows[-1])
    origin=int(np.floor(top.min()))-int(options["padding"])
    last=int(np.ceil(bottom.max()))+int(options["padding"])
    ys=np.arange(origin,last+1,dtype=float)
    # Piecewise linear interpolation between dense, independently measured rule
    # curves has positive Jacobian exactly when rows are strictly ordered. It
    # avoids PCHIP endpoint overshoot around tightly separated staff rules.
    indexes=np.clip(np.searchsorted(targets,ys,side="right")-1,0,len(targets)-2)
    fraction=(ys-targets[indexes])/(targets[indexes+1]-targets[indexes])
    map_y=rows[indexes]+fraction[:,None]*(rows[indexes+1]-rows[indexes])
    above=ys<targets[0];below=ys>targets[-1]
    map_y[above]=rows[0]+(ys[above]-targets[0])[:,None]
    map_y[below]=rows[-1]+(ys[below]-targets[-1])[:,None]
    jac=np.diff(map_y,axis=0)
    lo=float(jac.min());hi=float(jac.max())
    if lo<options["minimum_jacobian"] or hi>options["maximum_jacobian"]:
        raise ValueError(f"Mesh exceeds allowed local scale: {lo:.3f}..{hi:.3f}")
    if not np.all(map_y[0]<=0) or not np.all(map_y[-1]>=height-1):
        raise ValueError("Expanded canvas does not cover the complete source")
    map_x=np.broadcast_to(columns,map_y.shape).astype(np.float32).copy()
    return map_x,map_y.astype(np.float32),{
        "output_size":[width,len(ys)],"target_y_origin":origin,
        "source_top_in_output_y":(top-origin).round(4).tolist(),
        "source_bottom_in_output_y":(bottom-origin).round(4).tolist(),
        "minimum_jacobian":round(lo,6),"maximum_jacobian":round(hi,6),
        "complete_source_rectangle_covered":True,
        "horizontal_mapping":"identity; no unverified horizontal expansion"}


def apply_geometry(image:Image.Image,diagnostics:dict):
    """Apply recorded geometry to a same-sized tonal/boundary-cleaned source."""
    if list(image.size)!=diagnostics["source_size"]:
        raise ValueError("Geometry input dimensions do not match the source crop")
    mx,my,mesh=build_inverse_maps(*image.size,diagnostics["controls"],diagnostics["settings"])
    result=cv2.remap(np.asarray(image.convert("RGB")),mx,my,cv2.INTER_CUBIC,
                     borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
    return Image.fromarray(result)


def restore_geometry(image:Image.Image,settings:dict|None=None,staff_seeds:list|None=None):
    """Return expanded RGB page and complete source-pixel geometry diagnostics.

    staff_seeds=[{x,rule_y:[five ordered rows],staff_order,visible_x?,status?}].
    Optional reviewed seeds fix rule phase on ambiguous ledger lines. The API
    raises on uncertain geometry instead of silently skipping individual staves.
    """
    unknown=set(settings or {})-set(DEFAULTS)
    if unknown:raise ValueError(f"Unknown geometry settings: {sorted(unknown)}")
    options=DEFAULTS|(settings or {})
    if options["horizontal_rectification"]:
        raise ValueError("Horizontal rectification requires separately reviewed printed bounds")
    rgb=image.convert("RGB");mask=_analysis_mask(rgb)
    if options["analysis_polygon"] is not None:
        polygon=np.asarray(options["analysis_polygon"],float)
        if polygon.ndim!=2 or polygon.shape[1]!=2 or len(polygon)<3 or not np.isfinite(polygon).all():
            raise ValueError("Invalid analysis polygon")
        allowed=np.zeros(mask.shape,np.uint8)
        cv2.fillPoly(allowed,[np.rint(polygon).astype(np.int32)],1)
        mask*=allowed
    seeds=staff_seeds if staff_seeds is not None else detect_staff_seeds(mask)
    if not seeds:raise ValueError("No staff seeds detected")
    controls=[];staffs=[];rejected=[]
    for order,raw_seed in enumerate(seeds,1):
        seed={"staff_order":order,**raw_seed}
        if staff_seeds is not None:
            c,d=_trace_staff(mask,seed,options)
        else:
            candidates=[];failures=[]
            spacing=float(np.median(np.diff(seed["rule_y"])))
            for phase in (0,-1,1):
                trial={**seed,"rule_y":[y+phase*spacing for y in seed["rule_y"]],"seed_phase_adjustment":phase}
                try:
                    c,d=_trace_staff(mask,trial,options)
                    quality=min(d["median_rule_support"])-max(d["low_support_fraction"])
                    if quality>=.62:candidates.append((quality,c,d))
                    else:failures.append(f"Phase {phase}: weak five-rule evidence {quality:.3f}")
                except ValueError as error:failures.append(f"Phase {phase}: {error}")
            if not candidates:
                rejected.append({"seed":seed,"reasons":failures});continue
            _,c,d=max(candidates,key=lambda item:item[0])
        controls.extend(c);staffs.append(d)
    if len(staffs)<2:raise ValueError("Too few supported staff bands")
    mx,my,mesh=build_inverse_maps(*rgb.size,controls,options)
    array=cv2.remap(np.asarray(rgb),mx,my,cv2.INTER_CUBIC,borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
    diagnostics={"algorithm":ALGORITHM,"status":"measured-geometry",
       "source_size":list(rgb.size),"settings":options,"staff_count":len(staffs),
       "rule_count":len(controls),"staffs":staffs,"controls":controls,"mesh":mesh,
       "seed_mode":"supplied" if staff_seeds is not None else "automatic-unreviewed",
       "rejected_candidate_bands":rejected,
       "pixel_policy":"Original RGB remapped once with cubic interpolation; no thresholded output, erasure, repair or synthesized notation",
       "limitation":"Rule tracing and margin extension require review; horizontal foreshortening and concealed print are not reconstructed"}
    return Image.fromarray(array),diagnostics
