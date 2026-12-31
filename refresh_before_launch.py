"""Refresh OpenAirspace once before launching MSFS 2024 (simulation only).

Requires an independently installed official SDK Package Tool to compile changes.
Nothing polls or modifies the simulator while it is running.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, os, shutil, subprocess, sys, uuid
from pathlib import Path, PurePosixPath
import startup_data as data

ROOT=Path(__file__).resolve().parent
CLASSES=("B","C","D","TFR")
def read(path,default=None):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default

def game_running():
    if os.name!="nt": return False
    result=subprocess.run(["tasklist","/FO","CSV","/NH"],capture_output=True,text=True,check=True)
    return any(x.split(",")[0].strip('"').lower() in ("flightsimulator2024.exe","flightsimulator.exe") for x in result.stdout.splitlines())

def name(cat):
    if cat not in CLASSES: raise ValueError("unsupported class")
    return "openairspace-us-"+cat.lower()

def confined(base,path):
    if not path.resolve().is_relative_to(base.resolve()) or path.is_symlink():
        raise ValueError("unsafe package path: "+str(path))
    return path

def validate(folder,cat):
    confined(folder.parent,folder)
    manifest=read(folder/"manifest.json")
    if not manifest or manifest.get("manufacturer")!="OpenAirspace" or manifest.get("title")!="OpenAirspace USA Class "+cat or manifest.get("content_type")!="SCENERY":
        raise ValueError("not an OpenAirspace package")
    layout=read(folder/"layout.json")
    if not layout or not layout.get("content"): raise ValueError("missing layout")
    h=hashlib.sha256(); files=set(); bgls=set()
    for item in sorted(layout["content"],key=lambda x:x["path"]):
        p=PurePosixPath(item["path"])
        if p.is_absolute() or ".." in p.parts or "\\" in item["path"] or ":" in item["path"]: raise ValueError("invalid layout path")
        file=confined(folder,folder.joinpath(*p.parts))
        if not file.is_file() or file.stat().st_size!=int(item["size"]) or item["path"] in files: raise ValueError("invalid layout file "+str(p))
        files.add(item["path"]); h.update(item["path"].encode())
        with file.open("rb") as f:
            h.update(hashlib.file_digest(f,"sha256").digest())
        if p.suffix.lower()==".bgl": bgls.add(p.name.lower())
    if not {"airspace.bgl","modellib.bgl"}<=bgls: raise ValueError("missing scenery/model BGL")
    return h.hexdigest()

def deploy(community,cat,source,backup,expected=None):
    """Validate staging first; move only the named add-on. Preserve rollback."""
    if game_running(): raise RuntimeError("MSFS is running; close it before refreshing scenery")
    target=confined(community,community/name(cat))
    if target.exists(): validate(target,cat)
    stage=None
    if source is not None:
        fingerprint=validate(source,cat)
        if expected is not None and fingerprint!=expected: raise ValueError("compiled data changed unexpectedly")
        # Stage outside the active Community folder so it cannot be mounted as a second package.
        stage=confined(community.parent,community.parent/(".openairspace-stage-"+uuid.uuid4().hex))
        shutil.copytree(source,stage)
        if validate(stage,cat)!=fingerprint: raise ValueError("staged package mismatch")
    old=None
    if target.exists():
        old=confined(backup,backup/(name(cat)+"-"+uuid.uuid4().hex)); backup.mkdir(parents=True,exist_ok=True)
    if game_running(): raise RuntimeError("MSFS started during refresh; nothing installed")
    try:
        if old: target.rename(old)
        if stage: stage.rename(target)
    except Exception:
        if old and old.exists() and not target.exists():old.rename(target)
        raise
    return fingerprint if source is not None else None

def compile_sources(source,compiler,log,steam):
    if not compiler.is_file() or compiler.name.lower()!="fspackagetool.exe": raise ValueError("Select official SDK fspackagetool.exe")
    if game_running(): raise RuntimeError("Close MSFS before compiling")
    args=[str(compiler),str(source/"OpenAirspace.xml"),"-rebuild","-nopause"]
    if steam:args.append("-forcesteam")
    with log.open("w",encoding="utf-8") as out:
        result=subprocess.run(args,cwd=source,stdout=out,stderr=subprocess.STDOUT,timeout=1200)
    if result.returncode:raise RuntimeError("Package Tool failed; see "+str(log))
    return source/"Packages"

def refresh(cache,community,compiler,steam=False,classes=CLASSES):
    if not community.is_dir():raise ValueError("Community directory does not exist")
    if game_running():raise RuntimeError("Close MSFS before refreshing; no files changed")
    cache.mkdir(parents=True,exist_ok=True)
    installed_path=cache/"installed-state.json"
    installed=read(installed_path,{})
    # Use the source snapshot once. The digest represents data, not successful compilation.
    verified={}
    for cat in classes:
        target=community/name(cat)
        if cat in installed and target.exists():
            try:
                if installed[cat]["fingerprint"]==validate(target,cat):verified[cat]=installed[cat]["digest"]
            except (ValueError,OSError):pass
    state=data.startup(cache,classes,build=True,satisfied=verified)
    # Backup on the same volume as Community to guarantee rename, not cross-volume copies.
    backup=community.parent/"OpenAirspace-backups"
    report={"checked_at":state["checked_at"],"layers":{}}
    compiled={}
    for cat in classes:
        info=state["layers"][cat]; target=community/name(cat)
        status={"data":info};report["layers"][cat]=status
        if info["status"] not in ("fresh","partial"):
            if cat=="TFR" and target.exists():
                deploy(community,cat,None,backup);installed.pop(cat,None)
                status["result"]="stale TFR removed from simulation"
            else:status["result"]="last installed snapshot retained (not current)"
            continue
        current=info["digest"]
        prepared=state.get("prepared",{}).get(cat,{})
        try:
            if info["features"]==0:
                if target.exists():deploy(community,cat,None,backup)
                installed.pop(cat,None);status["result"]="no current polygons";continue
            if installed.get(cat,{}).get("digest")==current and target.exists() and installed[cat]["fingerprint"]==validate(target,cat):
                status["result"]="unchanged; installed package verified";continue
            if prepared.get("digest")!=current:raise RuntimeError("source not prepared for current snapshot")
            source=confined(cache,cache/prepared["source"])
            row=next(x for x in read(source/"report.json",[]) if x["category"]==cat)
            if row["models"]<1:raise RuntimeError("all source geometries rejected")
            if compiler is None:raise RuntimeError("SDK compiler is not installed/configured; source prepared only")
            if source not in compiled:compiled[source]=compile_sources(source,compiler,source/"compiler.log",steam)
            candidate=compiled[source]/name(cat)
            fp=deploy(community,cat,candidate,backup)
            installed[cat]={"digest":current,"fingerprint":fp,"checked_at":state["checked_at"]}
            status["result"]="compiled, verified and installed";status["rejected_geometry"]=len(row["skipped"])
        except Exception as e:
            status["result"]="not updated";status["error"]=str(e)
            # Never present old TFR as current when today's digest cannot be installed.
            if cat=="TFR" and target.exists():
                deploy(community,cat,None,backup);installed.pop(cat,None)
        finally:data.atomic_json(installed_path,installed)
    data.atomic_json(cache/"launch-report.json",report)
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--community",type=Path,required=True)
    ap.add_argument("--compiler",type=Path)
    ap.add_argument("--cache",type=Path,default=ROOT/"startup-cache")
    ap.add_argument("--steam",action="store_true")
    ap.add_argument("--launch",action="store_true",help="launch Steam MSFS 2024 when refresh finished")
    args=ap.parse_args()
    if args.launch and not args.steam:ap.error("--launch currently supports Steam MSFS 2024; pass --steam")
    report=refresh(args.cache.resolve(),args.community.resolve(),args.compiler.resolve() if args.compiler else None,args.steam)
    print(json.dumps(report,indent=2,ensure_ascii=True))
    if args.launch:
        if any("error" in x for x in report["layers"].values()):
            print("One or more layers could not update; retained fixed-airspace snapshot where possible. No launch.",file=sys.stderr);return 1
        os.startfile("steam://rungameid/2537590")
    return 0
if __name__=="__main__":sys.exit(main())
