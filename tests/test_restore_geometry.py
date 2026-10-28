"""Geometry invariants and independent synthetic-raster measurements."""
import importlib.util
from pathlib import Path
import unittest

import cv2
import numpy as np
from PIL import Image

SPEC=importlib.util.spec_from_file_location('restore_geometry',Path(__file__).resolve().parents[1]/'scripts/restore_geometry.py')
g=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(g)


class RestoreGeometryTests(unittest.TestCase):
    def test_identity_does_not_move_or_recolor_pixels(self):
        controls=[{'target_y':20,'x':[0,79],'source_y':[20,20]},
                  {'target_y':70,'x':[0,79],'source_y':[70,70]}]
        mx,my,d=g.build_inverse_maps(80,100,controls,{'padding':0})
        source=np.random.default_rng(25).integers(0,256,(100,80,3),dtype=np.uint8)
        out=cv2.remap(source,mx,my,cv2.INTER_CUBIC)
        self.assertTrue(np.array_equal(source,out))
        self.assertEqual(d['minimum_jacobian'],1)
        self.assertEqual(d['output_size'],[80,100])

    def test_crossing_controls_rejected(self):
        controls=[{'target_y':20,'x':[0,79],'source_y':[20,80]},
                  {'target_y':70,'x':[0,79],'source_y':[70,60]}]
        with self.assertRaisesRegex(ValueError,'cross or fold'):
            g.build_inverse_maps(80,100,controls)

    def test_canvas_expands_to_keep_bottom_and_top_source_ink(self):
        controls=[{'target_y':40,'x':[0,99],'source_y':[15,45]},
                  {'target_y':170,'x':[0,99],'source_y':[145,190]}]
        mx,my,d=g.build_inverse_maps(100,200,controls)
        self.assertGreater(d['output_size'][1],200)
        self.assertTrue(np.all(np.diff(my,axis=0)>0))
        self.assertTrue(np.all(my[0]<=0))
        self.assertTrue(np.all(my[-1]>=199))
        source=np.full((200,100,3),255,np.uint8)
        colors=[(255,0,0),(0,255,0),(0,0,255),(0,0,0)]
        for (x,y),color in zip([(2,2),(88,2),(2,188),(88,188)],colors):
            source[y:y+10,x:x+10]=color
        out=cv2.remap(source,mx,my,cv2.INTER_CUBIC,borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
        for color in colors:
            self.assertGreater(np.all(out==color,axis=2).sum(),30)

    def test_all_fifty_rules_flatten_including_near_bottom_staff(self):
        width,height=700,1490
        a=np.full((height,width,3),245,np.uint8)
        xs=np.arange(25,width-25)
        bend=20*np.sin(np.pi*(xs-350)/650)-35*np.maximum((xs-520)/150,0)**2
        seeds=[]
        for staff in range(10):
            rows=[]
            for rule in range(5):
                y=70+staff*150+rule*11
                rows.append(float(y))
                points=np.column_stack([xs,np.rint(y+bend)]).astype(np.int32)
                cv2.polylines(a,[points],False,(25,25,25),2)
            seeds.append({'x':350,'rule_y':rows,'staff_order':staff+1})
        out,d=g.restore_geometry(Image.fromarray(a),staff_seeds=seeds)
        self.assertEqual(d['staff_count'],10)
        self.assertEqual(d['rule_count'],50)
        self.assertGreater(d['mesh']['minimum_jacobian'],0)
        gray=np.asarray(out)[:,:,0]
        origin=d['mesh']['target_y_origin']
        for control in d['controls']:
            target=round(control['target_y']-origin)
            # Measure raster ink centroids independently of the fitted controls.
            # Thick antialiased rules can have several equally dark minima.
            positions=[]
            for x in range(65,width-65,17):
                mass=np.maximum(0,200-gray[target-5:target+6,x].astype(float))
                self.assertGreater(mass.sum(),200)
                positions.append(float(np.sum(mass*np.arange(target-5,target+6))/mass.sum()))
            self.assertLessEqual(np.ptp(positions),3)

    def test_reapply_recorded_geometry_matches_output(self):
        image=Image.new('RGB',(100,200),'white')
        controls=[{'target_y':50,'x':[0,99],'source_y':[30,50]},
                  {'target_y':150,'x':[0,99],'source_y':[130,170]}]
        d={'source_size':[100,200],'controls':controls,'settings':{}}
        out=g.apply_geometry(image,d)
        self.assertGreater(out.height,image.height)
        self.assertTrue(np.all(np.asarray(out)==255))
        with self.assertRaisesRegex(ValueError,'dimensions'):
            g.apply_geometry(Image.new('RGB',(101,200)),d)

    def test_unsupported_horizontal_warp_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'reviewed printed bounds'):
            g.restore_geometry(Image.new('RGB',(300,500)),{'horizontal_rectification':True})

    def test_short_closing_staff_is_preserved_with_explicit_width_override(self):
        pixels=np.full((850,800,3),245,np.uint8);seeds=[]
        for staff,top in enumerate([90,270,470,660]):
            xs=np.arange(200,490) if staff==2 else np.arange(50,750)
            curve=12*np.sin((xs-350)/800*np.pi)
            for rule in range(5):
                points=np.column_stack((xs,np.rint(top+rule*12+curve))).astype(np.int32)
                cv2.polylines(pixels,[points],False,(25,25,25),2)
            seeds.append({'x':350,'rule_y':[top+12*i for i in range(5)]})
        image=Image.fromarray(pixels)
        with self.assertRaisesRegex(ValueError,'too little'):
            g.restore_geometry(image,staff_seeds=seeds)
        result,d=g.restore_geometry(image,{'minimum_staff_width':.30},staff_seeds=seeds)
        self.assertEqual(d['staff_count'],4)
        self.assertEqual(d['rule_count'],20)
        self.assertLess(d['staffs'][2]['observed_x'][1]-d['staffs'][2]['observed_x'][0],400)
        self.assertEqual(result.width,image.width)

if __name__=='__main__':unittest.main()
