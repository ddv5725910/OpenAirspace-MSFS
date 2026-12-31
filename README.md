# OpenAirspace for MSFS 2024

Free, independently generated 3D visualization of FAA airspace in Microsoft Flight Simulator 2024. This is **simulation-only**, not a flight navigation or regulatory compliance tool. Do not use the overlay to make decisions in real aircraft.

## Status
Early developer preview. The first Bay Area B/C/D build compiled in MSFS 2024 v1.9.37.0 (36 models, 0 package build failures), and its translucent boundaries were visible at KRHV in the actual simulator. The nationwide generator, labels and optional layers are under validation. Do not interpret this as validated nationwide coverage or verified VR performance. The current static scenery approach supports separate installable class packages, not live in-flight toggling. No proprietary simulator assets or SDK binaries are included.

## Build from source
1. Install Python 3.11 or newer on Windows and the free official MSFS 2024 SDK if using the CLI, or enable Developer Mode in MSFS 2024.
2. Create a fresh virtual environment and install the requirements.
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe build_airspace.py --out build-bay --bbox -122.8 36.9 -121.4 38.2 --classes B C D
```
For US-wide controlled airspaces, omit `--bbox` and choose a new output directory (`--out build-usa`). The generator caches FAA data and terrain locally. Use `--refresh` with a new build directory to retrieve a fresh snapshot. Read `report.json` for counts, rejected features and source retrieval timestamps. In MSFS Developer Mode, open the generated `OpenAirspace.xml` with File → Open project and select Build All. The original content compiler creates Community packages. Observe actual render before copying the compiled `openairspace-us-*` directories (containing manifest.json and layout.json) into the simulator's Community folder with the simulator closed. To disable any class, move its package out while MSFS is closed. Do not install different versions of the same class simultaneously.

## Current scope
The default three packages use FAA B/C/D colours, transparent volume walls and caps, and outlines. Separate E and special use (P/R/MOA/W/A) paths are experimental. E is drawn as a floor outline rather than an opaque full column. AGL and SFC are approximated using public terrain elevation tiles, not necessarily identical to MSFS terrain. Flight levels use nominal standard-pressure altitude in an MSL frame; no barometric correction. Unrecognized or unresolved altitude bounds must be reported, not silently fabricated. FAA datasets may change; verify current effective dates before relying on any data. TFR and PJA dynamic updating, airspace alerts, live layer switches, Fresnel rim and distance fades are not completed. The source includes an original static 3D label experiment.

## Sources
- FAA Aeronautical Information Services Class Airspace / Special Use Airspace FeatureServer: https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/ArcGIS/rest/services/
- FAA NASR: https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/
- Public AWS terrain tiles (Mapzen Terrarium): https://registry.opendata.aws/terrain-tiles/ (source terrain attribution and terms; tiles retrieved at build time, not included)
- Official MSFS 2024 SDK docs: https://docs.flightsimulator.com/msfs2024/retail/msfs-2024-sdk-introduction/
- SDK license: https://docs.flightsimulator.com/msfs2024/flighting/introduction/sdk-eula/

Original source code MIT licensed. FAA and terrain data retain their own status and terms. Microsoft Flight Simulator is a trademark of Microsoft; this project is independent and not endorsed by Microsoft or FAA.

