"""Independent invariants for optional projected arc-length preservation."""
import importlib.util
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
SPEC=importlib.util.spec_from_file_location('restore_horizontal',SCRIPTS/'restore_horizontal.py')
h=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(h)


def fixture(slope=0.0):
    width,height=120,1000;xs=np.arange(0,width,4,dtype=float)
    if xs[-1]!=width-1:xs=np.append(xs,width-1)
    controls=[];staffs=[]
    for staff,top in enumerate([60,360,660],1):
        rules=np.array([top+rule*8+slope*xs for rule in range(5)]).T
        for rule in range(5):
            controls.append({'target_y':top+rule*8,'x':xs.tolist(),'source_y':rules[:,rule].tolist()})
        staffs.append({'staff_order':staff,'sample_x':xs.tolist(),'sample_rule_y':rules.tolist(),'sample_support':np.ones_like(rules).tolist()})
    return {'source_size':[width,height],'controls':controls,'staffs':staffs,'settings':{'padding':0}}


class HorizontalTests(unittest.TestCase):
    def test_flat_source_rules_preserve_every_pixel(self):
        d=fixture();pixels=np.random.default_rng(17).integers(0,256,(1000,120,3),dtype=np.uint8)
        result,recipe=h.restore_horizontal(Image.fromarray(pixels),d)
        self.assertTrue(np.array_equal(np.asarray(result),pixels))
        self.assertEqual(recipe['added_projected_length_pixels'],0)
        self.assertEqual(recipe['mesh']['rgb_resampling_count'],1)

    def test_measured_expansion_is_capped_and_monotone(self):
        d=fixture(2.0);arc=h.arc_length_controls(d)
        self.assertGreater(arc['capped_column_count'],0)
        self.assertLessEqual(max(arc['forward_stretch']),1.4)
        self.assertTrue(np.all(np.diff(arc['target_x'])>0))
        self.assertGreater(arc['added_projected_length_pixels'],20)
        with self.assertRaisesRegex(ValueError,'between1 and1.4'):
            h.arc_length_controls(d,{'maximum_stretch':1.5})

    def test_composed_mesh_retains_corner_marks_and_positive_jacobian(self):
        d=fixture(1.5);a=np.full((1000,120,3),255,np.uint8)
        colors=[(255,0,0),(0,255,0),(0,0,255),(0,0,0)]
        for (x,y),color in zip([(2,2),(108,2),(2,988),(108,988)],colors):a[y:y+9,x:x+9]=color
        result,recipe=h.restore_horizontal(Image.fromarray(a),d)
        self.assertGreater(recipe['mesh']['minimum_jacobian'],0)
        self.assertTrue(recipe['mesh']['complete_source_rectangle_covered'])
        out=np.asarray(result)
        for color in colors:self.assertGreater(np.all(out==color,axis=2).sum(),30)

    def test_unsupported_folded_evidence_does_not_expand_x(self):
        d=fixture(1.5)
        for staff in d['staffs']:staff['partial_visibility']=[{'x':[0,119],'rules':[1]}]
        arc=h.arc_length_controls(d)
        self.assertEqual(arc['supported_column_count'],0)
        self.assertEqual(arc['added_projected_length_pixels'],0)

    def test_rejects_mismatched_input_and_crossing_horizontal_controls(self):
        d=fixture()
        with self.assertRaisesRegex(ValueError,'dimensions'):
            h.restore_horizontal(Image.new('RGB',(121,1000)),d)
        arc=h.arc_length_controls(d);arc['target_x'][30]=arc['target_x'][29]
        with self.assertRaisesRegex(ValueError,'Invalid horizontal'):
            h.compose_maps(d,arc)

if __name__=='__main__':unittest.main()
