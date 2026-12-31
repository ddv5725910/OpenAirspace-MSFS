import unittest, math, json, tempfile
from pathlib import Path
import numpy as np
from shapely.geometry import Polygon
import build_airspace as b

class FixedTerrain:
    def elevation(self,lon,lat):return 125.0

class GeometryTests(unittest.TestCase):
    def test_foot_conversion(self):
        self.assertEqual(b.altitude({"LOWER_CODE":"SFC","LOWER_VAL":0,"LOWER_UOM":"FT"},"LOWER"),(0.0,True,"SFC"))
        self.assertAlmostEqual(b.altitude({"UPPER_CODE":"MSL","UPPER_UOM":"FT","UPPER_VAL":2000},"UPPER")[0],609.6)
        self.assertAlmostEqual(b.altitude({"UPPER_CODE":"FL","UPPER_UOM":"FL","UPPER_VAL":180},"UPPER")[0],5486.4)
        with self.assertRaises(ValueError):b.altitude({"UPPER_CODE":"UNL"},"UPPER")
    def test_holes(self):
        p=Polygon([(0,0),(10,0),(10,10),(0,10)],holes=[[(3,3),(7,3),(7,7),(3,7)]])
        v,t=b.triangulate(p);area=sum(Polygon(v[i]).area for i in t)
        self.assertAlmostEqual(area,p.area,places=6)
    def test_dateline(self):
        p=b.normalize_geom({"type":"Polygon","coordinates":[[(179,50),(-179,50),(-179,51),(179,51),(179,50)]]})[0]
        self.assertAlmostEqual(p.bounds[2]-p.bounds[0],2)
    def test_local_orientation(self):
        f=b.local_frame(-121.82,37.33)
        p=f(-121.82,37.33,100);self.assertAlmostEqual(p[1],100,places=5)
        self.assertGreater(f(-121.819,37.33,0)[0],0);self.assertLess(f(-121.82,37.331,0)[2],0)
    def test_class_e_unlimited_floor(self):
        p=Polygon([(-121.83,37.33),(-121.82,37.33),(-121.82,37.34),(-121.83,37.34)])
        a={"LOWER_VAL":700,"LOWER_UOM":"FT","LOWER_CODE":"AGL","UPPER_CODE":"UNL"}
        lon,lat,f,e,lo,hi,labels=b.make_mesh(p,a,"E",FixedTerrain())
        self.assertFalse(f.vertices);self.assertTrue(e.vertices);self.assertFalse(labels)
        self.assertAlmostEqual(max(v[1] for v in e.vertices),125+700*.3048,delta=.3)
    def test_empty_layer(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"empty";b.generate(out,["P"],[{"features":[]}],FixedTerrain())
            self.assertEqual(json.loads((out/"report.json").read_text())[0]["models"],0)
            self.assertFalse(list((out/"PackageDefinitions").glob("*.xml")))
    def test_model(self):
        p=Polygon([(-121.83,37.33),(-121.82,37.33),(-121.82,37.34),(-121.83,37.34)])
        a={"LOWER_VAL":0,"LOWER_UOM":"FT","LOWER_CODE":"SFC","UPPER_VAL":2000,"UPPER_UOM":"FT","UPPER_CODE":"MSL"}
        lon,lat,f,e,lo,hi,labels=b.make_mesh(p,a,"D",FixedTerrain())
        self.assertTrue(labels);self.assertGreater(len(f.vertices),0);self.assertEqual(lo,"SFC")
        self.assertAlmostEqual(max(v[1] for v in f.vertices),609.6,delta=.3)
        self.assertAlmostEqual(min(v[1] for v in f.vertices),125,delta=.3)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"model";g=b.export_model(folder,"test",(f,e),"D",labels,"TEST D","SFC - 2000 FT MSL")
            doc=json.loads((folder/"test.gltf").read_text())
            self.assertEqual(len(doc["meshes"][0]["primitives"]),3)
            self.assertEqual(doc["buffers"][0]["byteLength"],(folder/"test.bin").stat().st_size)
            for view in doc["bufferViews"]:self.assertLessEqual(view["byteOffset"]+view["byteLength"],doc["buffers"][0]["byteLength"])
            self.assertTrue((folder.parent/"texture"/"test_label.png").is_file())
if __name__=="__main__":unittest.main()



