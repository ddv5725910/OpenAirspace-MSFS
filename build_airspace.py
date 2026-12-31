"""OpenAirspace: FAA airspace to original MSFS scenery source.
Generated models are educational visualization; never use for navigation.
"""
from pathlib import Path
import argparse, collections, datetime as dt, io, json, math, struct, uuid, hashlib
import xml.etree.ElementTree as ET
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import shape, Polygon, MultiPolygon, box
from shapely.ops import transform
from shapely import make_valid
from pyproj import CRS, Transformer
import mapbox_earcut

HOST = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/ArcGIS/rest/services/"
SOURCE = {"B":"Class_Airspace","C":"Class_Airspace","D":"Class_Airspace","E":"Class_Airspace",
          "P":"Special_Use_Airspace","R":"Special_Use_Airspace","MOA":"Special_Use_Airspace","W":"Special_Use_Airspace","A":"Special_Use_Airspace"}
COLORS = {"B":"123fb5","C":"d21f8a","D":"2a6df0","E":"cf4fd0","P":"ff2323","R":"ff5a1f","MOA":"b45cff","W":"e0952a","A":"e6c81e","TFR":"ff283c"}
ALPHAS = {"B":.05,"C":.05,"D":.05,"E":.035,"P":.09,"R":.07,"MOA":.05,"W":.05,"A":.045,"TFR":.09}
NAMESPACE=uuid.UUID("0018b6ab-0a75-45ac-9af1-98bf98ae8308")
FT=.3048
SESSION=requests.Session()
SESSION.mount("https://",HTTPAdapter(max_retries=Retry(total=3,backoff_factor=.5,status_forcelist=[429,500,502,503,504])))
SESSION.headers["User-Agent"]="OpenAirspace-MSFS/0.1 (FAA public data)"
FIELDS="OBJECTID,GLOBAL_ID,NAME,LOWER_VAL,LOWER_UOM,LOWER_CODE,UPPER_VAL,UPPER_UOM,UPPER_CODE"
ECEF=Transformer.from_crs(4979,4978,always_xy=True)

def get_json(url, params):
    response=SESSION.get(url,params=params,timeout=60); response.raise_for_status()
    data=response.json()
    if "error" in data: raise RuntimeError(data["error"])
    return data

def fetch(cat,bbox=None):
    url=HOST+SOURCE[cat]+"/FeatureServer/0/query"
    key="CLASS" if SOURCE[cat]=="Class_Airspace" else "TYPE_CODE"
    p={"where":f"{key}='{cat}'","f":"json","returnIdsOnly":"true"}
    if bbox:
        p.update(geometry=",".join(map(str,bbox)),geometryType="esriGeometryEnvelope",inSR=4326,spatialRel="esriSpatialRelIntersects")
    ids=get_json(url,p).get("objectIds") or []
    features=[]
    for i in range(0,len(ids),50):
        chunk=ids[i:i+50]
        g=get_json(url,{"objectIds":",".join(map(str,chunk)),"outFields":FIELDS+","+key,"outSR":4326,"returnGeometry":"true","f":"geojson"})
        f=g.get("features",[])
        if g.get("exceededTransferLimit") or len(f)!=len(chunk): raise RuntimeError("Incomplete FAA response")
        features+=f
    if len(features)!=len(ids) or len({f["properties"]["OBJECTID"] for f in features})!=len(ids): raise RuntimeError("FAA data count mismatch")
    return {"type":"FeatureCollection","features":features,"source":url,"category":cat,"retrieved_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"bbox":bbox}

def write_json(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")

class Terrain:
    """Mapzen/AWS Terrarium public terrain, approx 150m sample grid at zoom 10."""
    def __init__(self,cache,z=10):
        self.cache=cache; cache.mkdir(parents=True,exist_ok=True); self.z=z; self.tiles=collections.OrderedDict()
    def elevation(self,lon,lat):
        if not -85.05<=lat<=85.05: raise ValueError("terrain beyond mercator")
        n=2**self.z
        x=(lon+180)%360/360*n
        y=(1-math.asinh(math.tan(math.radians(lat)))/math.pi)*.5*n
        i,j=int(x),int(y); k=(i,j)
        if k not in self.tiles:
            fn=self.cache/f"{self.z}-{i}-{j}.png"
            if not fn.exists():
                r=SESSION.get(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{self.z}/{i}/{j}.png",timeout=40);r.raise_for_status()
                im=Image.open(io.BytesIO(r.content)); im.verify(); fn.write_bytes(r.content)
            tile=Image.open(fn).convert("RGB"); self.tiles[k]=np.array(tile,dtype=np.float64)
            if len(self.tiles)>128: self.tiles.popitem(last=False)
        a=self.tiles[k]; self.tiles.move_to_end(k)
        px=max(0,min(255.0,(x-i)*256-.5)); py=max(0,min(255.0,(y-j)*256-.5))
        ix,iy=int(px),int(py); ux,uy=px-ix,py-iy
        def h(ii,jj):
            r,g,b=a[min(255,jj),min(255,ii)];return r*256+g+b/256-32768
        return max(0,(1-uy)*((1-ux)*h(ix,iy)+ux*h(ix+1,iy))+uy*((1-ux)*h(ix,iy+1)+ux*h(ix+1,iy+1)))

def altitude(p,side):
    code=str(p.get(side+"_CODE") or "").upper()
    uom=str(p.get(side+"_UOM") or "").upper()
    val=p.get(side+"_VAL")
    if code in ("SFC","GND"): return (0.0,True,"SFC")
    if code in ("UNL","UNLIMITED") or uom=="UNL": raise ValueError("Unlimited altitude: excluded, no invented ceiling")
    if val is None: raise ValueError("No altitude")
    val=float(val)
    if not math.isfinite(val): raise ValueError("nonfinite altitude")
    if code=="FL" or uom=="FL": return (val*100*FT,False,f"FL{val:g}")
    if uom not in ("FT","M"): raise ValueError("unknown units "+uom)
    if code not in ("MSL","AGL","AMSL",""): raise ValueError("unknown altitude datum "+code)
    return (val*(FT if uom=="FT" else 1),code=="AGL",f"{val:g} {uom} "+(code or "MSL"))

def polys(g):
    if isinstance(g,Polygon): yield g
    elif hasattr(g,"geoms"):
        for part in g.geoms: yield from polys(part)

def unwrap(coords):
    result=[]
    for lon,lat,*_ in coords:
        if result:
            lon=result[-1][0]+(lon-result[-1][0]+180)%360-180
        result.append((lon,lat))
    return result

def normalize_geom(g):
    if g["type"]=="Polygon": ps=[g["coordinates"]]
    elif g["type"]=="MultiPolygon": ps=g["coordinates"]
    else: raise ValueError("nonpolygon")
    out=[]
    for rings in ps:
        r=unwrap(rings[0]); basis=r[0][0]
        holes=[]
        for hole in rings[1:]:
            h=unwrap(hole); shift=round((basis-h[0][0])/360)*360
            holes.append([(x+shift,y) for x,y in h])
        out += list(polys(make_valid(Polygon(r,holes))))
    return out

def triangulate(p):
    rings=[np.asarray(p.exterior.coords[:-1],dtype=np.float64)]+[np.asarray(r.coords[:-1],dtype=np.float64) for r in p.interiors]
    v=np.concatenate(rings); ends=np.cumsum([len(r) for r in rings],dtype=np.uint32)
    if len(v)<3:return v,np.empty((0,3),dtype=np.uint32)
    return v,mapbox_earcut.triangulate_float64(v,ends).reshape((-1,3))

def local_frame(lon,lat):
    L,P=map(math.radians,(lon,lat))
    center=np.array(ECEF.transform(lon,lat,0))
    rot=np.array([[-math.sin(L),math.cos(L),0],[math.cos(P)*math.cos(L),math.cos(P)*math.sin(L),math.sin(P)], [math.sin(P)*math.cos(L),math.sin(P)*math.sin(L),-math.cos(P)]])
    def local(lon,lat,h):
        return rot @ (np.array(ECEF.transform(lon,lat,h))-center)
    return local

class Mesh:
    def __init__(self):
        self.vertices=[];self.tris=[]
    def tri(self,a,b,c):
        if np.linalg.norm(np.cross(np.array(b)-a,np.array(c)-a))<1e-7:return
        n=len(self.vertices);self.vertices.extend([a,b,c]); self.tris.extend([n,n+1,n+2])
    def quad(self,a,b,c,d):self.tri(a,b,c);self.tri(a,c,d)

def make_mesh(poly,props,cat,terrain):
    c=poly.representative_point(); lon=(c.x+180)%360-180; lat=c.y
    fwd=Transformer.from_crs("EPSG:4326",CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m"),always_xy=True)
    inv=Transformer.from_crs(fwd.target_crs,"EPSG:4326",always_xy=True)
    p=transform(fwd.transform,poly).simplify(5,preserve_topology=True)
    low,la,ltext=altitude(props,"LOWER")
    if cat=="E":
        # The outline is defined by the floor alone, including areas with unlimited ceilings.
        high,ha,htext=low,la,"floor outline"
    else:
        high,ha,htext=altitude(props,"UPPER")
        if high<=low and ha==la:raise ValueError("invalid altitude interval")
    frame=local_frame(lon,lat); cached={}
    def points(x,y):
        k=(round(x,3),round(y,3))
        if k not in cached:
            lo,lt=inv.transform(x,y); ground=terrain.elevation(lo,lt) if la or ha else 0
            h0=low+(ground if la else 0); h1=high+(ground if ha else 0)
            # Terrain may intersect an MSL shelf; don't invert its walls.
            h0=min(h0,h1)
            cached[k]=frame(lo,lt,h0),frame(lo,lt,h1)
        return cached[k]
    fill,edge=Mesh(),Mesh()
    def rim(a,b):
        a0,a1=points(*a); b0,b1=points(*b)
        # Strong but slim coloured edge bands on the wall, not opaque volume.
        thick=6.0
        def inset(x,y):
            d=y-x; return x+d*min(.2,thick/max(1e-6,np.linalg.norm(d)))
        if cat=="E":
            # Class E ground/low floor only: narrow raised ribbon at its floor.
            v=np.array(b0)-a0; length=np.linalg.norm(v)
            if length>1e-5:
                side=np.cross(v,[0,1,0]); side=side/max(1e-9,np.linalg.norm(side))*3
                edge.quad(a0+side,b0+side,b0-side,a0-side)
            return
        fill.quad(a0,b0,b1,a1)
        edge.quad(a0,b0,inset(b0,b1),inset(a0,a1))
        edge.quad(a1,inset(a1,a0),inset(b1,b0),b1)
    for pp in polys(p):
        for ring in [pp.exterior,*pp.interiors]:
            seg=ring.segmentize(500)
            for a,b in zip(list(seg.coords)[:-1],list(seg.coords)[1:]): rim(a,b)
        if cat!="E":
            xmin,ymin,xmax,ymax=pp.bounds; cell=5000
            for x in range(math.floor(xmin/cell),math.ceil(xmax/cell)):
                for y in range(math.floor(ymin/cell),math.ceil(ymax/cell)):
                    for tile in polys(pp.intersection(box(x*cell,y*cell,(x+1)*cell,(y+1)*cell))):
                        v,tri=triangulate(tile)
                        if len(tri):
                            for i,j,k in tri:
                                a,b,c=[points(*v[t]) for t in (i,j,k)]
                                fill.tri(a[1],b[1],c[1])
                                # Floor at SFC is on terrain; omit occluding cap.
                                if not la:fill.tri(a[0],c[0],b[0])
    if not edge.vertices:raise ValueError("empty geometry")
    return lon,lat,fill,edge,ltext,htext,label_panels(p,points,cat)

def label_panels(p,points,cat):
    if cat=="E":return []
    candidates=[]
    for pp in polys(p):
        ring=list(pp.exterior.segmentize(500).coords)
        for a,b in zip(ring[:-1],ring[1:]):
            if math.dist(a,b)<50: continue
            a0,a1=points(*a);b0,b1=points(*b)
            mid0=(a0+b0)*.5;mid1=(a1+b1)*.5
            h=np.linalg.norm(mid1-mid0)
            if h<100:continue
            tangent=b0-a0;tangent=tangent/max(1e-6,np.linalg.norm(tangent))
            up=(mid1-mid0)/h; normal=np.cross(tangent,up);normal/=max(1e-6,np.linalg.norm(normal))
            center=mid0+(mid1-mid0)*.72
            height=min(95,max(30,h*.12)); width=height*5
            candidates.append((center,tangent,up,normal,width,height))
    if not candidates:return []
    chosen=[]
    for axis in (0,2):
        for sign in (1,-1):
            item=max(candidates,key=lambda c:sign*c[0][axis])
            if all(np.linalg.norm(item[0]-a[0])>max(item[4],a[4]) for a in chosen):chosen.append(item)
    return chosen

def material(cat,alpha):
    rgb=[int(COLORS[cat][i:i+2],16)/255 for i in (0,2,4)]
    # glTF color factors are linear. Convert sRGB chart colours first.
    rgb=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in rgb]
    return {"name":cat+" boundary","doubleSided":True,"alphaMode":"BLEND","pbrMetallicRoughness":{"baseColorFactor":rgb+[alpha],"metallicFactor":0,"roughnessFactor":1},"emissiveFactor":[x*.4 for x in rgb]}
def export_model(folder,name,meshes,cat,labels,label_name,label_range):
    folder.mkdir(parents=True,exist_ok=True); data=bytearray();views=[];access=[];prims=[]
    def buf(a,target,typ,component):
        a=np.ascontiguousarray(a); start=len(data);data.extend(a.tobytes()); data.extend(b"\0"*((-len(data))%4))
        v=len(views);views.append({"buffer":0,"byteOffset":start,"byteLength":a.nbytes,"target":target})
        acc={"bufferView":v,"componentType":component,"count":len(a),"type":typ}
        if typ=="VEC3": acc.update(min=a.min(0).tolist(),max=a.max(0).tolist())
        idx=len(access);access.append(acc);return idx
    for mi,mesh in enumerate(meshes):
        if not mesh.vertices:continue
        v=np.asarray(mesh.vertices,dtype="<f4"); idx=np.asarray(mesh.tris,dtype="<u4")
        n=np.cross(v[1::3]-v[::3],v[2::3]-v[::3])
        n/=np.maximum(1e-12,np.linalg.norm(n,axis=1))[:,None]
        normals=np.repeat(n,3,axis=0).astype("<f4")
        prims.append({"attributes":{"POSITION":buf(v,34962,"VEC3",5126),"NORMAL":buf(normals,34962,"VEC3",5126)},"indices":buf(idx,34963,"SCALAR",5125),"material":mi,"mode":4})
    mats=[material(cat,ALPHAS[cat]),material(cat,.82)]
    for i,m in enumerate(mats):m["name"]=name+"-"+str(i)
    imgs=[];textures=[]
    if labels:
        image=Image.new("RGBA",(512,128),(0,0,0,0));draw=ImageDraw.Draw(image)
        draw.rounded_rectangle((2,2,510,126),radius=12,fill=(12,22,40,205),outline=tuple(int(COLORS[cat][i:i+2],16) for i in (0,2,4))+(255,),width=5)
        for text,y,size in [(label_name[:70],32,30),(label_range,92,34)]:
            while size>13:
                font=ImageFont.load_default(size=size)
                if draw.textbbox((0,0),text,font=font)[2]<490:break
                size-=1
            draw.text((256,y),text,font=font,fill=(255,255,255,255),anchor="mm")
        imgname=name+"_label.png"; texdir=folder.parent/"texture";texdir.mkdir(exist_ok=True);image.save(texdir/imgname)
        bitmap=ET.Element("BitmapConfiguration");ET.SubElement(bitmap,"BitmapSlot").text="MTL_BITMAP_DECAL0";ET.SubElement(bitmap,"UserFlags",Type="_DEFAULT").text="+QUALITYHIGH+ALPHAPRESERVATION";write_xml(texdir/(imgname+".xml"),bitmap)
        label_v=[];label_uv=[];label_i=[]
        for center,tangent,up,normal,w,h in labels:
            for side in (1,-1):
                center2=center+normal*side*.5; right=tangent*side
                corners=[center2-right*w/2+up*h/2,center2+right*w/2+up*h/2,center2+right*w/2-up*h/2,center2-right*w/2-up*h/2]
                # Use correct UV on the two opposite faces.
                n0=len(label_v);label_v+=corners;label_uv += [(0,0),(1,0),(1,1),(0,1)]
                label_i += [n0,n0+2,n0+1,n0,n0+3,n0+2]
        lv=np.array(label_v,dtype="<f4");uv=np.array(label_uv,dtype="<f4");li=np.array(label_i,dtype="<u4")
        ln=np.zeros_like(lv)
        for k in range(0,len(lv),4):
            n=np.cross(lv[k+2]-lv[k],lv[k+1]-lv[k]);n/=max(1e-8,np.linalg.norm(n));ln[k:k+4]=n
        prims.append({"attributes":{"POSITION":buf(lv,34962,"VEC3",5126),"NORMAL":buf(ln,34962,"VEC3",5126),"TEXCOORD_0":buf(uv,34962,"VEC2",5126)},"indices":buf(li,34963,"SCALAR",5125),"material":2,"mode":4})
        imgs=[{"uri":"../texture/"+imgname}];textures=[{"source":0}]
        mats.append({"name":name+"-label","alphaMode":"BLEND","doubleSided":False,"pbrMetallicRoughness":{"baseColorTexture":{"index":0},"metallicFactor":0,"roughnessFactor":1}})
    file=folder/(name+".bin"); file.write_bytes(data)
    gltf={"asset":{"version":"2.0","generator":"OpenAirspace original generator"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0,"name":name}],"meshes":[{"primitives":prims}],"materials":mats,"buffers":[{"uri":file.name,"byteLength":len(data)}],"bufferViews":views,"accessors":access}
    if imgs:gltf.update(images=imgs,textures=textures)
    write_json(folder/(name+".gltf"),gltf)
    guid="{"+str(uuid.uuid5(NAMESPACE,name))+"}"
    root=ET.Element("ModelInfo",version="1.1",guid=guid); lods=ET.SubElement(root,"LODS");ET.SubElement(lods,"LOD",minSize="0",ModelFile=name+".gltf")
    ET.ElementTree(root).write(folder/(name+".xml"),encoding="utf-8",xml_declaration=True)
    return guid

def write_xml(p,root):p.parent.mkdir(parents=True,exist_ok=True);ET.indent(root);ET.ElementTree(root).write(p,encoding="utf-8",xml_declaration=True)
def generate(out,cats,collections,terrain,include_labels=True):
    if out.exists():raise FileExistsError("choose a new output directory")
    out.mkdir(parents=True); pdefs=out/"PackageDefinitions";pdefs.mkdir()
    proj=ET.Element("Project",Version="2",Name="OpenAirspace",FolderName="",MetadataFolderName="PackageMetadata")
    ET.SubElement(proj,"OutputDirectory").text="Packages"
    ET.SubElement(proj,"TemporaryOutputDirectory").text="_PackageInt"
    pkgs=ET.SubElement(proj,"Packages"); report=[]
    for cat,fc in zip(cats,collections):
        slug="openairspace-us-"+cat.lower()
        folder=out/"PackageSources"/slug/"modelLib";scene=out/"PackageSources"/slug/"scene"
        scene.mkdir(parents=True); placement=ET.Element("FSData",version="9.0")
        count=0;vertices=0; errors=[]
        for feat in fc["features"]:
            p=feat["properties"]; oid=p["OBJECTID"]
            try:
                for k,poly in enumerate(normalize_geom(feat["geometry"])):
                    name=f"{slug}-{oid}-{k}"
                    lon,lat,fill,edge,ltext,htext,labels=make_mesh(poly,p,cat,terrain)
                    guid=export_model(folder/name,name,(fill,edge),cat,labels if include_labels else [],str(p.get("NAME") or cat).upper(),f"{ltext} - {htext}")
                    o=ET.SubElement(placement,"SceneryObject",displayName=f"{p.get('NAME')} | {ltext} - {htext}",lat=f"{lat:.10f}",lon=f"{lon:.10f}",alt="0",pitch="0",bank="0",heading="0",altitudeIsAgl="FALSE",snapToGround="FALSE",snapToNormal="FALSE",imageComplexity="VERY_SPARSE",instanceId="{"+str(uuid.uuid5(NAMESPACE,name+"-instance"))+"}")
                    ET.SubElement(o,"NoShadow");ET.SubElement(o,"NoZWrite");ET.SubElement(o,"LibraryObject",name=guid,scale="1.0")
                    count+=1;vertices+=len(fill.vertices)+len(edge.vertices)
            except (ValueError,TypeError,KeyError) as e:errors.append({"id":oid,"name":p.get("NAME"),"error":str(e)})
        row={"category":cat,"source_features":len(fc["features"]),"models":count,"vertices":vertices,"skipped":errors,"retrieved_utc":fc.get("retrieved_utc")};report.append(row);print(row,flush=True)
        if not count:continue
        write_xml(scene/"airspace.xml",placement)
        package=ET.Element("AssetPackage",Version="0.1.0");ET.SubElement(package,"PackageOrderHint").text="CUSTOM_LOCAL_SCENERY"
        info=ET.SubElement(package,"ItemSettings");ET.SubElement(info,"ContentType").text="SCENERY";ET.SubElement(info,"Title").text=f"OpenAirspace USA Class {cat}";ET.SubElement(info,"Manufacturer").text="OpenAirspace";ET.SubElement(info,"Creator").text="OpenAirspace contributors";ET.SubElement(info,"Description").text="FAA airspace visualization for simulation only."
        flags=ET.SubElement(package,"Flags");ET.SubElement(flags,"VisibleInStore").text="false";ET.SubElement(flags,"CanBeReferenced").text="false"
        groups=ET.SubElement(package,"AssetGroups")
        for typ,dest in [("ModelLib","scenery/"+slug+"/"),("BGL","scenery/"+slug+"/")]:
            ag=ET.SubElement(groups,"AssetGroup",Name=slug+"-"+typ.lower());ET.SubElement(ag,"Type",Version="1" if typ=="ModelLib" else "0").text=typ
            ET.SubElement(ag,"AssetDir").text="PackageSources/"+slug+"/"+("modelLib/" if typ=="ModelLib" else "scene/")
            ET.SubElement(ag,"OutputDir").text=dest
        defn="PackageDefinitions/"+slug+".xml";write_xml(out/defn,package);ET.SubElement(pkgs,"Package").text=defn
    write_xml(out/"OpenAirspace.xml",proj);write_json(out/"report.json",report)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);ap.add_argument("--cache",type=Path,default=Path("cache"));ap.add_argument("--bbox",type=float,nargs=4);ap.add_argument("--classes",nargs="+",choices=SOURCE,default=["B","C","D"]);ap.add_argument("--refresh",action="store_true");ap.add_argument("--no-labels",action="store_true",help="Reproduce the initial label-free scenery preview");a=ap.parse_args()
    a.cache.mkdir(parents=True,exist_ok=True);fcs=[]
    for cat in a.classes:
        cache_key=hashlib.sha256(str(a.bbox).encode()).hexdigest()[:8];p=a.cache/f"faa-{cat}-{cache_key}.geojson"
        if a.refresh or not p.exists():write_json(p,fetch(cat,a.bbox))
        fcs.append(json.loads(p.read_text(encoding="utf-8")))
    generate(a.out,a.classes,fcs,Terrain(a.cache/"terrain"),include_labels=not a.no_labels)
if __name__=="__main__":main()

