#!/usr/bin/env python3
"""Optional 2D staff arc-length preservation, composed with frozen vertical maps.

This measures projected image curves. It does not estimate the page's 3D shape
or recover hidden horizontal distances at a gutter. Input is the original-sized
source crop, optionally cleaned tonally; it is resampled exactly once.
"""
from __future__ import annotations

import hashlib
import json
import warnings

import cv2
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d, distance_transform_edt
from restore_geometry import build_inverse_maps, apply_geometry

ALGORITHM="source-staff-arc-length-v1"
DEFAULTS={"maximum_stretch":1.4,"minimum_supported_staffs":3,
          "curve_smoothing_pixels":12.0,"edge_taper_pixels":12.0}
REFERENCES=[
 "https://openstax.org/books/calculus-volume-2/pages/2-4-arc-length-of-a-curve-and-surface-area",
 "https://docs.opencv.org/4.13.0/da/d54/group__imgproc__transform.html",
]


def arc_length_controls(vertical,settings=None):
    """Return a monotone source-x -> target-x table from observed staff slopes."""
    unknown=set(settings or {})-set(DEFAULTS)
    if unknown:raise ValueError(f"Unknown horizontal settings: {sorted(unknown)}")
    options=DEFAULTS|(settings or {})
    cap=float(options["maximum_stretch"])
    if not 1<=cap<=1.4:raise ValueError("Maximum horizontal stretch must be between1 and1.4")
    if options["minimum_supported_staffs"]<2:raise ValueError("At least two independent staff curves required")
    if options["curve_smoothing_pixels"]<=0 or options["edge_taper_pixels"]<=0:
        raise ValueError("Smoothing and evidence taper must be positive")
    width=int(vertical["source_size"][0]);query=np.arange(width,dtype=float)
    slopes=[];source_evidence=[]
    for staff in vertical.get("staffs",[]):
        xs=np.asarray(staff["sample_x"],float)
        rules=np.asarray(staff["sample_rule_y"],float)
        if len(xs)<5 or rules.shape!=(len(xs),5) or not np.all(np.diff(xs)>0):
            raise ValueError("Invalid observed staff curve")
        center=np.median(rules,axis=1)
        smooth=gaussian_filter1d(np.interp(query,xs,center),options["curve_smoothing_pixels"],mode="nearest")
        slope=np.gradient(smooth)
        valid=(query>=xs[0])&(query<=xs[-1])
        support=np.asarray(staff.get("sample_support",np.ones_like(rules)),float)
        if support.shape!=rules.shape:raise ValueError("Staff support shape differs from curve observations")
        # At least four rules must provide observed dark-line support. Values
        # inferred under folded paper do not establish horizontal distances.
        reliable=(support>=.4).sum(axis=1)>=4
        valid &= np.interp(query,xs,reliable.astype(float))>=.99
        for partial in staff.get("partial_visibility",[]):
            valid &= ~((query>=partial["x"][0])&(query<=partial["x"][1]))
        slope[~valid]=np.nan;slopes.append(slope)
        source_evidence.append({"staff_order":staff.get("staff_order"),
            "observed_x":[float(xs[0]),float(xs[-1])],
            "supported_columns":int(valid.sum()),
            "center_samples":[[float(x),round(float(y),5)] for x,y in zip(xs,center)]})
    if len(slopes)<options["minimum_supported_staffs"]:
        raise ValueError("Too few independently supported staff curves")
    slopes=np.asarray(slopes);count=np.isfinite(slopes).sum(axis=0)
    valid=count>=options["minimum_supported_staffs"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",RuntimeWarning)
        # Median magnitude is a robust consensus of the measured arc metrics;
        # opposite staff slopes cannot cancel each other's projected length.
        median_slope=np.nanmedian(np.abs(slopes),axis=0)
    median_slope=np.nan_to_num(median_slope)
    measured=np.sqrt(1+median_slope**2)
    weight=np.minimum(distance_transform_edt(valid)/options["edge_taper_pixels"],1)
    stretch=1+(np.minimum(measured,cap)-1)*weight
    stretch[~valid]=1
    target=np.zeros(width,float)
    target[1:]=np.cumsum((stretch[1:]+stretch[:-1])/2)
    if not np.all(np.diff(target)>0):raise ValueError("Horizontal coordinates cross or fold")
    return {
        "algorithm":ALGORITHM,"settings":options,
        "source_x":query.tolist(),"target_x":target.round(8).tolist(),
        "forward_stretch":stretch.round(8).tolist(),"supported_staff_count":count.tolist(),
        "supported_column_count":int(valid.sum()),
        "maximum_forward_stretch":round(float(stretch.max()),8),
        "added_projected_length_pixels":round(float(target[-1]-(width-1)),8),
        "capped_column_count":int(np.sum((measured>cap)&valid)),
        "staff_evidence":source_evidence,
        "assumption":"A shared horizontal correction preserves a robust median of source-observed 2D staff arc lengths after vertical flattening.",
        "limitations":["This is projected curve-length preservation, not recovery of a 3D page surface or unknown distances concealed at the spine.",
            "One common x mapping is used for every row; local staff differences are not treated as separate horizontal distortions.",
            "Unsupported margins and partially occluded controls contribute no horizontal expansion; supported edges taper to identity.",
            "Expansion is capped at1.4. No new notation or letter shapes are generated."],
        "references":REFERENCES,
    }


def compose_maps(vertical,horizontal):
    """Compose inverse x with the recorded vertical inverse map, before RGB sampling."""
    width,height=map(int,vertical["source_size"])
    _,vertical_y,vertical_mesh=build_inverse_maps(width,height,vertical["controls"],vertical["settings"])
    source=np.asarray(horizontal["source_x"],float);target=np.asarray(horizontal["target_x"],float)
    if len(source)!=width or not np.array_equal(source,np.arange(width)) or not np.all(np.diff(target)>0):
        raise ValueError("Invalid horizontal inverse-map controls")
    output_x=np.arange(int(np.ceil(target[-1]))+1,dtype=float)
    inverse=np.interp(output_x,target,source)
    outside=output_x>target[-1]
    inverse[outside]=width-1+(output_x[outside]-target[-1])
    if not np.all(np.diff(inverse)>0):raise ValueError("Composed horizontal inverse map is not monotone")
    lo=np.clip(np.floor(inverse).astype(int),0,width-1);hi=np.minimum(lo+1,width-1)
    fraction=np.clip(inverse-lo,0,1)
    map_y=(vertical_y[:,lo]*(1-fraction)[None,:]+vertical_y[:,hi]*fraction[None,:]).astype(np.float32)
    map_x=np.broadcast_to(inverse,map_y.shape).astype(np.float32).copy()
    dx=np.diff(inverse)
    dy=np.diff(map_y.astype(float),axis=0)
    determinant=dy[:,:-1]*dx[None,:]
    if determinant.min()<=0 or not np.isfinite(determinant).all():
        raise ValueError("Composed map folds or has a nonpositive Jacobian")
    return map_x,map_y,{
        "output_size":[map_x.shape[1],map_x.shape[0]],
        "minimum_jacobian":round(float(determinant.min()),8),
        "maximum_jacobian":round(float(determinant.max()),8),
        "minimum_inverse_x_scale":round(float(dx.min()),8),
        "maximum_inverse_x_scale":round(float(dx.max()),8),
        "vertical_target_y_origin":vertical_mesh["target_y_origin"],
        "complete_source_rectangle_covered":bool(map_x[0,0]<=0 and map_x[0,-1]>=width-1 and np.all(map_y[0]<=0) and np.all(map_y[-1]>=height-1)),
        "rgb_resampling_count":1,
    }


def restore_horizontal(image:Image.Image,vertical_diagnostics:dict,settings=None):
    """Return a single-resampled expanded RGB image and optional horizontal recipe."""
    if list(image.size)!=vertical_diagnostics["source_size"]:
        raise ValueError("Input dimensions differ from the original source crop")
    horizontal=arc_length_controls(vertical_diagnostics,settings)
    mx,my,mesh=compose_maps(vertical_diagnostics,horizontal)
    output=cv2.remap(np.asarray(image.convert("RGB")),mx,my,cv2.INTER_CUBIC,
                     borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
    horizontal.update(schema_version=1,status="measured-geometry",mesh=mesh,
        source_size=list(image.size),vertical_diagnostics_sha256=hashlib.sha256(json.dumps(vertical_diagnostics,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
        pixel_policy="Composite inverse coordinates sample original-sized RGB input once; no second resampling of an already flattened page")
    return Image.fromarray(output),horizontal
