# OpenAirspace for MSFS 2024

Free, independently generated 3D visualization of FAA airspace in Microsoft Flight Simulator 2024. This is **simulation-only**, not a flight navigation or regulatory compliance tool. Do not use the overlay to make decisions in real aircraft.

## Status
**Beta 2 — nationwide FAA B/C/D snapshot, December 31, 2026 UTC.** The simulator's own package builder completed 4,426 operations with zero failures (3 skipped, 2m23s); all 2,950 layout entries and 1,469 KTX2 label textures were verified. The snapshot produced 1,471 models: 422 B, 402 C, 647 D. Seven records identified as Canadian airspace had unresolved altitude intervals and are listed in the report rather than fabricated. The Bay Area was rendered in MSFS; national packages were compiled and installed for further testing. Visual checks at JFK and Republic Airport did not yet conclusively establish correct rendering; national in-flight coverage, readable labels, VR performance, and live layer switches remain experimental. No proprietary simulator assets or SDK binaries are included.

## Install the beta
Download the nationwide ZIP from [Releases](https://github.com/ddv5725910/OpenAirspace-MSFS/releases). With the simulator closed, extract the three `openairspace-us-b`, `openairspace-us-c`, and `openairspace-us-d` folders directly into the MSFS 2024 Community folder. If you installed the Bay Area beta, move those same three old folders to a backup outside Community first; do not keep duplicate versions. Restart MSFS. To turn off a class, move its corresponding folder outside Community while the sim is closed; this is not an in-flight control. Report issues with the airport, altitude and screenshots. The included `report.json` records the data source counts and skipped records.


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

## Experimental pre-launch update (source preview)

The updater makes one FAA check per invocation, not while flying. B/C/D use the official layer edit revision and cache unchanged data. TFR uses the FAA geometry/list/detail feeds and evaluates supported effective periods at the real UTC startup time (not simulator time). This is a best-effort **partial** TFR snapshot: notices without mapped polygons, unrecognized vertical limits or ambiguous schedules are excluded and reported. It is not an official briefing.

The scenery package compiler is part of MSFS 2024. Install the official SDK separately and accept its license yourself; the repository contains no SDK binaries. Close MSFS before refreshing. In a PowerShell terminal from the repository:

    .\.venv\Scripts\python.exe refresh_before_launch.py --community "C:\path\to\Community" --compiler "D:\MSFS2024SDK\Tools\bin\fspackagetool.exe" --steam

Add --launch for the Steam version to launch MSFS only after the updater reports no package-update errors. Starting the game directly does not run this script. The tool does not modify game settings, other add-ons, or run in the background. Without --compiler it can download and prepare source, but cannot install changed scenery. A previous B/C/D snapshot is retained if retrieval fails; an existing managed TFR package is retired on failed or expired data instead of silently displaying it as current. Changes are staged and layout/file hashes checked before installing; the replaced package is kept in an OpenAirspace-backups folder adjacent to Community. Inspect startup-cache/launch-report.json and per-source compiler.log. Initial downloads may take time; subsequent unchanged fixed layers only need a metadata check. Partial TFR status means coverage is incomplete even when the package builds.

The official Package Tool CLI is documented at https://docs.flightsimulator.com/msfs2024/retail/sdk-tools/package-tool/package-tool/. Verified December 31, 2026 UTC: official SDK 1.8.3 CLI compiled 26 supported active TFR polygons with zero source geometry rejections; package manifests, layout sizes and file fingerprints were verified before installation. 23 listed or geometry records could not be represented and are reported separately. The next check reused all four installed packages without recompiling. A fresh MSFS 2024 session at Concord Buchanan Field (KCCR) showed blue fixed-airspace outlines and a separate translucent red TFR volume from cockpit and overhead views. Nationwide visual coverage, distant label readability and VR performance remain unverified.

## Current scope
The default three packages use FAA B/C/D colours, transparent volume walls and caps, and outlines. Separate E and special use (P/R/MOA/W/A) paths are experimental. E is drawn as a floor outline rather than an opaque full column. AGL and SFC are approximated using public terrain elevation tiles, not necessarily identical to MSFS terrain. Flight levels use nominal standard-pressure altitude in an MSL frame; no barometric correction. Unrecognized or unresolved altitude bounds must be reported, not silently fabricated. FAA datasets may change; verify current effective dates before relying on any data. TFR and PJA dynamic updating, airspace alerts, live layer switches, Fresnel rim and distance fades are not completed. The nationwide beta includes static 3D label textures; readability and visibility still require validation.

## Sources
- FAA Aeronautical Information Services Class Airspace / Special Use Airspace FeatureServer: https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/ArcGIS/rest/services/
- FAA NASR: https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/
- Public AWS terrain tiles (Mapzen Terrarium): https://registry.opendata.aws/terrain-tiles/ (source terrain attribution and terms; tiles retrieved at build time, not included)
- Official MSFS 2024 SDK docs: https://docs.flightsimulator.com/msfs2024/retail/msfs-2024-sdk-introduction/
- SDK license: https://docs.flightsimulator.com/msfs2024/flighting/introduction/sdk-eula/

Original source code MIT licensed. FAA and terrain data retain their own status and terms. Microsoft Flight Simulator is a trademark of Microsoft; this project is independent and not endorsed by Microsoft or FAA.

