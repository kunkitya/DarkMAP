# DarkMAP

**Satellite intelligence for global electrification.**

DarkMAP processes NASA VIIRS nighttime lights, Sentinel-2 multispectral imagery, and six additional satellite sources through a 10-agent machine learning committee to identify unelectrified settlements worldwide. Each confirmed village is tagged with GPS coordinates, population density, a USD electrification cost estimate, and a priority tier — the exact data NGOs need to write World Bank ESMAP, UNDP, or USAID Power Africa grant proposals without conducting fieldwork.

> The biggest barrier to SDG 3 isn't always a lack of doctors. It's the lack of electricity to keep vaccines cold.

---

## The Problem

Over one billion people lack reliable electricity. The consequences extend far beyond inconvenience. Rural clinics without power cannot refrigerate vaccines, cannot run diagnostic equipment, and cannot maintain reliable emergency communications. The WHO estimates 50% of vaccines are wasted globally each year — a significant proportion due to cold chain failures in off-grid communities.

This is not a medical supply problem. It is a data and infrastructure problem. Governments and NGOs consistently fail to deploy electrification resources efficiently because they lack precise, village-level data on:

- Which settlements are unelectrified and exactly where they are
- How many people live there
- What it costs to connect them to the grid
- Which villages should be prioritized for maximum impact per dollar

DarkMAP solves all four.

---

## Phase 1 — Validated

Phase 1 is complete. We processed NASA Earthdata VIIRS granules for **Kampong Speu Province, Cambodia** and produced a verified interactive map of dark settlements.

**Confirmed detection:**

| Field | Value |
|---|---|
| Coordinates | 11.39286°N, 104.50406°E |
| Status | UNELECTRIFIED — Committee Confirmed |
| Confidence | 55.7% |
| NTL Radiance | 0.365 |
| Population Density | 5 per 100m² |
| Electrification Cost | **$239,097** |
| Grid Distance | 29.3km |
| Priority Tier | Tier 2 |

This is a live system output, not a projection. The $239,097 figure is the exact input an NGO needs to write a grant proposal to fund this village's grid connection — enabling vaccine refrigeration at the local clinic.

---

## SDG 3 Logic Chain

```
No electricity → No cold chain → Vaccines spoil → Preventable mortality
```

DarkMAP identifies the first link and provides the cost data to break it. By targeting the highest-priority villages first — those with the highest population density closest to existing grid infrastructure — humanitarian organisations achieve measurable reductions in vaccine-preventable mortality with the same budget.

---

## How It Works

### Data Sources

| Source | Data Type | Resolution |
|---|---|---|
| NASA VIIRS (SVDNB) | Nighttime radiance | 500m |
| Sentinel-2 MSI | Multispectral imagery | 10m |
| WorldPop | Population density | 100m |
| Google Dynamic World v1 | Land cover classification | 10m |
| GHSL JRC P2023A | Built surface | 100m |
| ESA WorldCover | Land use | 10m |
| JRC Water Occurrence | Surface water | 30m |
| OSM Power Network | Grid infrastructure | Vector |

### 10-Agent ML Committee

Each candidate dark zone is evaluated independently by 10 agents before being flagged as an unelectrified settlement. Majority vote required.

1. **NTL Agent** — VIIRS nighttime radiance threshold + spatial clustering
2. **Population Agent** — WorldPop density cross-validation
3. **Built Surface Agent** — GHSL built area confirmation
4. **Land Cover Agent** — Dynamic World settlement class vote
5. **SAR Agent** — Sentinel-1 GRD backscatter analysis
6. **Thermal Agent** — Landsat 8/9 LST anthropogenic heat signature
7. **Terrain Agent** — SRTM 30m slope and accessibility scoring
8. **Water Agent** — JRC water occurrence exclusion
9. **Temporal Agent** — GHSL 2015→2020 delta for settlement dynamics
10. **Grid Agent** — OSM power node distance calculation

### ML Pipeline

```
VIIRS granules → radiometric correction → DBSCAN clustering → dark zone candidates
→ 10-agent feature extraction → XGBoost + LightGBM + RandomForest ensemble
→ EfficientNet-B0 patch classification → ResNet18 dual verification
→ committee vote → confirmed settlement → cost model → priority tier → output
```

### Cost Model

Electrification cost per village is calculated from:
- Distance to nearest OSM grid node (km)
- Terrain difficulty multiplier (SRTM slope)
- Estimated population (WorldPop)
- Regional infrastructure cost index

---

## Repository Structure

```
darkmap/
├── darkmap_pipeline.py     # Full ML pipeline — data ingestion to output
├── index.html              # Interactive demo — runs entirely in browser
├── DarkMap_Business_Plan.pdf
├── requirements.txt
├── .gitignore
└── README.md
```

---

## Demo

Open `index.html` in any browser. No server required, no dependencies.

**Access code:** `GNEC2026`

Select any country and province to run the pipeline simulation. The Kampong Speu case study loads the real validated output.

---

## Installation

```bash
git clone https://github.com/yourusername/darkmap
cd darkmap
pip install -r requirements.txt
python darkmap_pipeline.py
```

Requires a NASA Earthdata account for VIIRS data access: [urs.earthdata.nasa.gov](https://urs.earthdata.nasa.gov)

---

## Roadmap

| Milestone | Target |
|---|---|
| GNEC Hackathon 2026 | May 2026 ✓ |
| NASA Space Apps Challenge | October 2026 |
| EnergyLab Cambodia field validation | Q4 2026 |
| IJHSR peer-reviewed publication | Q1 2027 |
| Sub-Saharan Africa expansion | Q2 2027 |
| NGO pilot adoption | Q3 2027 |
| Impact investor engagement | 2028 |

---

## Team

| Name | Role |
|---|---|
| Khel Kunkitya | Lead — ML Strategy & Research |
| Alan Yurikh | Research & Scripting |
| Aaron Qin | Backend Engineering |

---

## Stack

Python · Google Colab · NASA Earthdata · VIIRS · Sentinel-2 · WorldPop · GHSL · Dynamic World · ESA WorldCover · EfficientNet-B0 · ResNet18 · XGBoost · LightGBM · RandomForest · NumPy · Pandas · scikit-learn · Rasterio · GeoPandas · H5py

---

## License

MIT License. See LICENSE for details.

---

*GNEC Hackathon 2026 — SDG 3 Track*
