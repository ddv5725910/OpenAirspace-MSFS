"""Split large generated scenery into independently buildable class packages.
The source is left untouched; output contains fresh project XML and hard links
(or copies if hard links are unavailable). Compile one batch at a time.
"""
import argparse, os, re, shutil
from pathlib import Path
import xml.etree.ElementTree as ET
from build_airspace import write_xml, write_json

def link_file(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    try: os.link(src,dst)
    except OSError: shutil.copy2(src,dst)

def partition(source,out,limit=75,byte_limit=40*1024*1024):
    if out.exists(): raise FileExistsError(out)
    out.mkdir(parents=True); report=[]
    for package in sorted((source/'PackageSources').iterdir()):
        if not (package/'scene'/'airspace.xml').exists():continue
        slug=package.name;model=package/'modelLib'
        defn=source/'PackageDefinitions'/(slug+'.xml')
        if not defn.exists():continue
        # Match model GUIDs to actual placements and keep every object exactly once.
        models={}
        for f in sorted(model.glob('*/*.xml')):
            guid=ET.parse(f).getroot().attrib.get('guid')
            if guid:models[guid.lower()]=f.parent
        scene=ET.parse(package/'scene'/'airspace.xml').getroot();entries=[]
        for o in scene.findall('SceneryObject'):
            lib=o.find('LibraryObject');guid=lib.attrib['name'].lower();d=models[guid]
            size=sum(f.stat().st_size for f in d.glob('*.bin'));entries.append((o,d,size))
        # Geographic locality and limited per-package build memory.
        entries.sort(key=lambda v:(int(float(v[0].attrib['lat'])//5),int(float(v[0].attrib['lon'])//5),float(v[0].attrib['lat']),float(v[0].attrib['lon'])))
        groups=[];cur=[];nbytes=0
        for entry in entries:
            if cur and (len(cur)>=limit or nbytes+entry[2]>byte_limit):groups.append(cur);cur=[];nbytes=0
            cur.append(entry);nbytes+=entry[2]
        if cur:groups.append(cur)
        for i,group in enumerate(groups,1):
            batch=f'{slug}-{i:02d}';base=out/batch;newmodel=base/'PackageSources'/batch/'modelLib';newscene=base/'PackageSources'/batch/'scene'/'airspace.xml';placement=ET.Element('FSData',version='9.0');
            for o,d,size in group:
                placement.append(o)
                for f in d.iterdir():
                    if f.is_file():link_file(f,newmodel/d.name/f.name)
                tex=model/'texture'
                for f in tex.glob(d.name+'_label.png*'):link_file(f,newmodel/'texture'/f.name)
            write_xml(newscene,placement)
            p=ET.parse(defn).getroot();p.find('ItemSettings/Title').text+=' '+str(i)
            for a in p.findall('AssetGroups/AssetGroup'):
                a.attrib['Name']=a.attrib['Name'].replace(slug,batch)
                for k in ('AssetDir','OutputDir'):a.find(k).text=a.find(k).text.replace(slug,batch)
            write_xml(base/'PackageDefinitions'/(batch+'.xml'),p)
            proj=ET.Element('Project',Version='2',Name='OpenAirspace-'+batch,FolderName='',MetadataFolderName='PackageMetadata');ET.SubElement(proj,'OutputDirectory').text='Packages';ET.SubElement(proj,'TemporaryOutputDirectory').text='_PackageInt';pkgs=ET.SubElement(proj,'Packages');ET.SubElement(pkgs,'Package').text='PackageDefinitions/'+batch+'.xml';write_xml(base/'OpenAirspace.xml',proj)
            report.append({'package':batch,'models':len(group),'mesh_bytes':sum(e[2] for e in group)})
    write_json(out/'partition-report.json',report);return report

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('source',type=Path);ap.add_argument('out',type=Path);ap.add_argument('--limit',type=int,default=75);ap.add_argument('--max-mib',type=int,default=40);args=ap.parse_args();assert args.limit>0 and args.max_mib>0;report=partition(args.source,args.out,args.limit,args.max_mib*1024*1024);print(f'{len(report)} packages; {sum(x["models"] for x in report)} models')
