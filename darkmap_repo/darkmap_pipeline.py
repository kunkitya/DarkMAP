import os, shutil, json, ee
from google.colab import userdata, drive
from datetime import datetime, timezone

if not os.path.exists('/content/drive/MyDrive'):
    drive.mount('/content/drive')

DRIVE_BASE   = '/content/drive/MyDrive/DarkMap'
LOCAL_CONFIG = os.path.expanduser('~/.config/earthengine')
LOCAL_CREDS  = os.path.join(LOCAL_CONFIG, 'credentials')
DRIVE_CREDS  = os.path.join(DRIVE_BASE, 'gee_credentials.json')

for d in [DRIVE_BASE,
          os.path.join(DRIVE_BASE, 'models'),
          os.path.join(DRIVE_BASE, 'data', 'viirs'),
          LOCAL_CONFIG]:
    os.makedirs(d, exist_ok=True)

if os.path.exists(DRIVE_CREDS) and not os.path.exists(LOCAL_CREDS):
    shutil.copy(DRIVE_CREDS, LOCAL_CREDS)
    print("Restored GEE credentials from Drive.")

try:
    ee.Initialize(project='ml-mapping-494607')
    print('GEE initialized successfully.')
except Exception:
    print('Manual authentication required...')
    ee.Authenticate(force=True)
    ee.Initialize(project='ml-mapping-494607')
    if os.path.exists(LOCAL_CREDS):
        shutil.copy(LOCAL_CREDS, DRIVE_CREDS)
        print('GEE credentials backed up to Drive.')

try:
    nasa_user = userdata.get('EARTHDATA_LOGIN')
    nasa_pass = userdata.get('EARTHDATA_PASSWORD')
    netrc_path = os.path.expanduser('~/.netrc')
    with open(netrc_path, 'w') as f:
        f.write(f'machine urs.earthdata.nasa.gov\nlogin {nasa_user}\npassword {nasa_pass}\n')
    os.chmod(netrc_path, 0o600)
    shutil.copy(netrc_path, os.path.join(DRIVE_BASE, '.netrc'))
    print('NASA .netrc written and backed up.')
except Exception as e:
    print(f'NASA Auth Warning: {e}')

META_PATH = os.path.join(DRIVE_BASE, 'darkmap_meta.json')
meta = {}
if os.path.exists(META_PATH):
    with open(META_PATH, 'r') as f:
        meta = json.load(f)
meta.update({'last_cell1_run': datetime.now(timezone.utc).isoformat(), 'status': 'Authenticated'})
meta.setdefault('viirs_year_end', '2023')
meta.setdefault('s2_year_end',    '2023')
meta.setdefault('last_trained',   None)
meta.setdefault('n_clusters',     0)
meta.setdefault('model_accuracy', 0)
with open(META_PATH, 'w') as f:
    json.dump(meta, f, indent=2)

print('Cell 1 complete — session ready.')

import requests
import ipywidgets as widgets
from IPython.display import display, clear_output

print("Loading province database...")
try:
    _r = requests.get(
        "https://raw.githubusercontent.com/dr5hn/countries-states-cities-database/master/json/states.json",
        timeout=20, headers={"User-Agent": "DarkMAP/1.0"}
    )
    ALL_STATES = _r.json()
    print(f"✅ Loaded {len(ALL_STATES)} provinces across all countries")
except Exception as e:
    ALL_STATES = []
    print(f"⚠️  Database load failed: {e}")

def get_provinces_for_country(country_name):
    country_lower = country_name.strip().lower()
    matches, seen = [], set()
    for entry in ALL_STATES:
        cn = entry.get("country_name", "")
        if country_lower in cn.lower() or cn.lower() in country_lower:
            name = entry.get("name", "").strip()
            if name and name not in seen:
                seen.add(name)
                matches.append(name)
    return sorted(matches)

def get_all_country_names():
    seen, names = set(), []
    for entry in ALL_STATES:
        cn = entry.get("country_name", "").strip()
        if cn and cn not in seen:
            seen.add(cn)
            names.append(cn)
    return sorted(names)

def get_bbox(country_name, province_name):
    
    try:
        r = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": f"{province_name}, {country_name}", "format": "json",
                    "limit": 1, "accept-language": "en"},
            headers={"User-Agent": "DarkMAP/1.0"},
            timeout=12
        )
        data = r.json()
        if not data:
            raise ValueError("Empty Nominatim response")
        bb = data[0].get("boundingbox")
        if not bb or len(bb) < 4:
            raise ValueError("No boundingbox in response")
        return {
            "lat_min": float(bb[0]), "lat_max": float(bb[1]),
            "lon_min": float(bb[2]), "lon_max": float(bb[3])
        }
    except Exception as e:
        print(f"⚠️  Bbox lookup failed: {e}")
        return None

country_input     = widgets.Text(
    placeholder="type country name e.g. Cambodia",
    layout=widgets.Layout(width="420px"))
search_btn        = widgets.Button(description="Search →", button_style="primary",
                                   layout=widgets.Layout(width="120px"))
province_dropdown = widgets.Dropdown(
    options=["— search a country first —"],
    value="— search a country first —",
    layout=widgets.Layout(width="420px"), disabled=True)
confirm_btn       = widgets.Button(description="Set Location ✓", button_style="success",
                                   layout=widgets.Layout(width="150px"), disabled=True)
search_out        = widgets.Output()
confirm_out       = widgets.Output()
_state            = {"country": None}

def on_search(b):
    with search_out:
        clear_output()
        raw = country_input.value.strip()
        if not raw:
            print("⚠️  Type a country name first.")
            return
        if not ALL_STATES:
            print("❌ Province database not loaded.")
            return
        provinces = get_provinces_for_country(raw)
        if not provinces:
            all_c = get_all_country_names()
            close = [c for c in all_c if raw.lower()[:4] in c.lower()][:5]
            print(f"❌ No provinces found for '{raw.title()}'.")
            if close:
                print("Did you mean:")
                for c in close: print(f"   • {c}")
            return
        _state["country"] = raw.title()
        print(f"✅ {len(provinces)} provinces found for {_state['country']}")
        province_dropdown.options  = ["— select a province —"] + provinces
        province_dropdown.value    = "— select a province —"
        province_dropdown.disabled = False
        confirm_btn.disabled       = False

def on_confirm(b):
    with confirm_out:
        clear_output()
        province = province_dropdown.value
        country  = _state.get("country") or country_input.value.title()
        if not province or province == "— select a province —":
            print("⚠️  Select a province first.")
            return
        print(f"📍 Fetching coordinates: {province}, {country}...")
        bbox = get_bbox(country, province)
        if bbox is None:
            print("❌ Could not get coordinates. Try adjacent province or check spelling.")
            return

        global LAT_MIN, LAT_MAX, LON_MIN, LON_MAX, REGION_SLUG
        global TILE_LAT_MIN, TILE_LAT_MAX, TILE_LON_MIN, TILE_LON_MAX
        global TARGET_COUNTRY, TARGET_PROVINCE, ROI, BASE, VIIRS

        TARGET_COUNTRY  = country
        TARGET_PROVINCE = province
        LAT_MIN = min(float(bbox["lat_min"]), float(bbox["lat_max"]))
        LAT_MAX = max(float(bbox["lat_min"]), float(bbox["lat_max"]))
        LON_MIN = min(float(bbox["lon_min"]), float(bbox["lon_max"]))
        LON_MAX = max(float(bbox["lon_min"]), float(bbox["lon_max"]))

        REGION_SLUG = (
            f"{province.lower().replace(' ','_').replace('/','_')}"
            f"_{country.lower().replace(' ','_')}"
        )

        vt_lat       = int(LAT_MIN // 10) * 10
        vt_lon       = int(LON_MIN // 10) * 10
        TILE_LAT_MIN = float(vt_lat)
        TILE_LAT_MAX = float(vt_lat + 10)
        TILE_LON_MIN = float(vt_lon)
        TILE_LON_MAX = float(vt_lon + 10)

        ROI   = ee.Geometry.Rectangle([LON_MIN, LAT_MIN, LON_MAX, LAT_MAX])
        BASE  = '/content/drive/MyDrive/DarkMap'
        VIIRS = f'{BASE}/data/viirs'
        os.makedirs(VIIRS, exist_ok=True)

        print(f"\n✅ Location locked:")
        print(f"    Country:    {TARGET_COUNTRY}")
        print(f"    Province:   {TARGET_PROVINCE}")
        print(f"    LAT:        {LAT_MIN:.4f} → {LAT_MAX:.4f}")
        print(f"    LON:        {LON_MIN:.4f} → {LON_MAX:.4f}")
        print(f"    VIIRS tile: {TILE_LAT_MIN}–{TILE_LAT_MAX} / {TILE_LON_MIN}–{TILE_LON_MAX}")
        print(f"    Slug:       {REGION_SLUG}")
        print(f"    VIIRS dir:  {VIIRS}")
        print(f"\n→ Run Cell 4 (VIIRS download) now ✓")

search_btn.on_click(on_search)
confirm_btn.on_click(on_confirm)

display(widgets.VBox([
    widgets.HTML("<b>Step 1 — Country name (English):</b>"),
    widgets.HBox([country_input, search_btn]),
    search_out,
    widgets.HTML("<br><b>Step 2 — Select province / state:</b>"),
    province_dropdown,
    confirm_btn,
    confirm_out
]))

import os, glob

print(f"Current ROI: {TARGET_PROVINCE}, {TARGET_COUNTRY}")
print(f"LAT: {LAT_MIN:.4f} → {LAT_MAX:.4f}")
print(f"LON: {LON_MIN:.4f} → {LON_MAX:.4f}")

for pattern in [f'{VIIRS}/*.csv', f'{VIIRS}/*.tif', f'{VIIRS}/*.html']:
    for f in glob.glob(pattern):
        os.remove(f)
        print(f"Deleted: {f}")

h5s = glob.glob(f'{VIIRS}/*.h5')
print(f"\nH5 files on Drive: {len(h5s)}")
if h5s:
    sample = os.path.basename(h5s[0])
    print(f"Sample H5 name: {sample}")
    print("Kampong Speu tiles: h27v06, h28v06")
    print("South Sudan tiles:  h21v07, h22v07")
    print("If the tile in your H5 name doesn't match current province → delete them too")

print(f"\n→ After this, run in order:")
print(f"  Cell 4   — download correct H5s + cluster")
print(f"  Cell 4a  — rebuild master_image (already done if ROI is correct)")
print(f"  Cell 4a-2 — sample GEE")
print(f"  Cell 8   — ML classification")
print(f"  Cell 12  — fact check")
print(f"  Cell 13  — final map")

s2 = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
      .filterBounds(ROI)
      .filterDate('2023-01-01', '2023-12-31')
      .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 15))
      .select(['B2','B3','B4','B8','B11','B12'])
      .median()
      .clip(ROI))
print('Sentinel-2 annual composite ready')

tile_url = s2.getMapId({'bands': ['B4','B3','B2'], 'min': 0, 'max': 3000})['tile_fetcher'].url_format
print(f'Tile URL ready: {tile_url[:60]}...')

s2_dry = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
          .filterBounds(ROI)
          .filterDate('2023-11-01', '2024-04-30')
          .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 10))
          .select(['B2','B3','B4','B8','B11','B12'])
          .median()
          .clip(ROI))
print('Sentinel-2 dry season composite ready')

ndvi  = s2.normalizedDifference(['B8','B4']).rename('NDVI')
ndwi  = s2.normalizedDifference(['B3','B8']).rename('NDWI')
ndbi  = s2.normalizedDifference(['B11','B8']).rename('NDBI')
mndwi = s2.normalizedDifference(['B3','B11']).rename('MNDWI')
evi   = s2.expression(
    '2.5 * ((NIR - RED) / (NIR + 6*RED - 7.5*BLUE + 1))',
    {'NIR': s2.select('B8'), 'RED': s2.select('B4'), 'BLUE': s2.select('B2')}
).rename('EVI')
savi  = s2.expression(
    '1.5 * (NIR - RED) / (NIR + RED + 0.5)',
    {'NIR': s2.select('B8'), 'RED': s2.select('B4')}
).rename('SAVI')
bsi   = s2.expression(
    '((SWIR + RED) - (NIR + BLUE)) / ((SWIR + RED) + (NIR + BLUE))',
    {'SWIR': s2.select('B11'), 'RED': s2.select('B4'),
     'NIR':  s2.select('B8'),  'BLUE': s2.select('B2')}
).rename('BSI')
print('Spectral indices ready (NDVI, NDWI, NDBI, MNDWI, EVI, SAVI, BSI)')
viirs_ntl = (ee.ImageCollection('NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG')
             .filterBounds(ROI)
             .filterDate('2022-01-01', '2023-12-31')
             .select('avg_rad')
             .median()
             .rename('ntl_radiance')
             .clip(ROI))
ntl_log     = viirs_ntl.add(1).log().rename('ntl_log')
bright_flag = viirs_ntl.gt(2.0).rename('bright_flag')
dark_flag   = viirs_ntl.gt(0.05).And(viirs_ntl.lt(2.0)).rename('dark_flag')
print('VIIRS NTL ready (radiance + log + flags)')

population = (ee.ImageCollection('WorldPop/GP/100m/pop')
              .filterBounds(ROI)
              .filterDate('2020-01-01', '2020-12-31')
              .first()
              .rename('population')
              .clip(ROI))
pop_log = population.add(1).log().rename('pop_log')
print('WorldPop population ready')

dw = (ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1')
      .filterBounds(ROI)
      .filterDate('2023-01-01', '2023-12-31')
      .mean()
      .clip(ROI))
dw_built_prob = dw.select('built').rename('dw_built_prob')
dw_trees_prob = dw.select('trees').rename('dw_trees_prob')
dw_crops_prob = dw.select('crops').rename('dw_crops_prob')
dw_water_prob = dw.select('water').rename('dw_water_prob')
dw_grass_prob = dw.select('grass').rename('dw_grass_prob')
dw_label      = (ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1')
                 .filterBounds(ROI)
                 .filterDate('2023-01-01', '2023-12-31')
                 .select('label').mode().clip(ROI))
dw_built_label = dw_label.eq(6).rename('dw_built_label')
print('Dynamic World land cover ready')

ghsl = (ee.ImageCollection('JRC/GHSL/P2023A/GHS_BUILT_S')
        .filterBounds(ROI)
        .first()
        .select('built_surface')
        .rename('ghsl_built')
        .clip(ROI))
print('GHSL built surface ready')

wc        = ee.ImageCollection('ESA/WorldCover/v200').first().clip(ROI)
wc_built  = wc.eq(50).rename('wc_built')
wc_trees  = wc.eq(10).rename('wc_trees')
wc_crops  = wc.eq(40).rename('wc_crops')
wc_water  = wc.eq(80).rename('wc_water')
print('ESA WorldCover ready')
water_flag = viirs_ntl.lt(2.0).And(mndwi.gt(0.1)).rename('water_flag')
veg_score  = (ndvi.multiply(0.5)
              .add(dw_trees_prob.multiply(0.3))
              .add(dw_crops_prob.multiply(0.2))
              .rename('veg_score'))
built_consensus = (dw_built_label
                   .add(ghsl.gt(0))
                   .add(wc_built)
                   .add(bright_flag)
                   .rename('built_consensus'))
urban_score = (ndbi.add(1).multiply(0.4)
               .add(bsi.add(1).multiply(0.3))
               .add(ntl_log.multiply(0.3))
               .rename('urban_score'))
print('Derived composite features ready')

master_image = (s2
    .addBands(ndvi).addBands(ndwi).addBands(ndbi).addBands(mndwi)
    .addBands(evi).addBands(savi).addBands(bsi)
    .addBands(viirs_ntl).addBands(ntl_log)
    .addBands(bright_flag).addBands(dark_flag)
    .addBands(population).addBands(pop_log)
    .addBands(dw_built_prob).addBands(dw_trees_prob)
    .addBands(dw_crops_prob).addBands(dw_water_prob).addBands(dw_grass_prob)
    .addBands(dw_built_label).addBands(ghsl)
    .addBands(wc_built).addBands(wc_trees).addBands(wc_crops).addBands(wc_water)
    .addBands(water_flag).addBands(veg_score)
    .addBands(built_consensus).addBands(urban_score)
)

band_list = master_image.bandNames().getInfo()
print(f'\nmaster_image ready — {len(band_list)} bands: {band_list}')
print('\n→ Run Cell 4a-2 (sampling) ✓')

import pandas as pd, os

csv_path = f'{VIIRS}/dark_zones.csv'

needs_regen = True
if os.path.exists(csv_path):
    _check = pd.read_csv(csv_path)
    _in_roi = _check[
        (_check['lat'] >= LAT_MIN) & (_check['lat'] <= LAT_MAX) &
        (_check['lon'] >= LON_MIN) & (_check['lon'] <= LON_MAX)
    ]
    if len(_in_roi) > 0:
        dark_zones_df = _check
        needs_regen = False
        print(f"✅ dark_zones.csv matches current ROI ({len(_in_roi)}/{len(_check)} points inside)")
    else:
        print(f"⚠️  dark_zones.csv exists but 0/{len(_check)} points fall inside current ROI")
        print(f"    CSV coords:  LAT {_check['lat'].min():.4f}-{_check['lat'].max():.4f}, LON {_check['lon'].min():.4f}-{_check['lon'].max():.4f}")
        print(f"    Current ROI: LAT {LAT_MIN:.4f}-{LAT_MAX:.4f}, LON {LON_MIN:.4f}-{LON_MAX:.4f}")
        print(f"    Deleting stale CSV and re-running Cell 4 clustering now...")
        os.remove(csv_path)

if needs_regen:
    import numpy as np, rasterio, glob
    from sklearn.cluster import DBSCAN

    tif_path = f'{VIIRS}/{REGION_SLUG}_ntl.tif'
    var_path  = f'{VIIRS}/{REGION_SLUG}_ntl_variance.tif'

    tif_needs_regen = True
    if os.path.exists(tif_path):
        with rasterio.open(tif_path) as src:
            b = src.bounds
        if abs(b.left - LON_MIN) < 0.5 and abs(b.bottom - LAT_MIN) < 0.5:
            tif_needs_regen = False
            print(f"✅ TIF matches ROI, skipping re-composite")
        else:
            print(f"⚠️  TIF bounds ({b.left:.2f},{b.bottom:.2f}) don't match ROI — deleting")
            os.remove(tif_path)
            if os.path.exists(var_path): os.remove(var_path)

    if tif_needs_regen:
        import h5py
        from rasterio.transform import from_bounds

        h5_files = sorted(glob.glob(f'{VIIRS}/*.h5'))
        if not h5_files:
            raise RuntimeError(
                "❌ No H5 files found AND dark_zones.csv is stale.\n"
                "   Your H5 files are from a different province.\n"
                "   Delete all .h5 files in your VIIRS folder and re-run Cell 4 to download fresh ones.\n"
                f"   VIIRS folder: {VIIRS}"
            )

        GRID_SIZE = 2400
        row_min = int(np.clip((TILE_LAT_MAX - LAT_MAX) / 10.0 * GRID_SIZE, 0, GRID_SIZE))
        row_max = int(np.clip((TILE_LAT_MAX - LAT_MIN) / 10.0 * GRID_SIZE, 0, GRID_SIZE))
        col_min = int(np.clip((LON_MIN - TILE_LON_MIN) / 10.0 * GRID_SIZE, 0, GRID_SIZE))
        col_max = int(np.clip((LON_MAX - TILE_LON_MIN) / 10.0 * GRID_SIZE, 0, GRID_SIZE))

        ntl_stack = []
        for hf in h5_files:
            try:
                with h5py.File(hf, 'r') as f:
                    ds = 'HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/Gap_Filled_DNB_BRDF-Corrected_NTL'
                    ntl = f[ds][:].astype(float)
                    ntl[(ntl == -999.9) | (ntl == 65535) | (ntl < 0)] = np.nan
                    ntl = ntl * 0.1
                    slc = ntl[row_min:row_max, col_min:col_max]
                    if np.nanmax(slc) > 0:
                        ntl_stack.append(slc)
            except Exception as e:
                print(f"  Skipped {os.path.basename(hf)}: {e}")

        if not ntl_stack:
            raise RuntimeError(
                "❌ H5 files exist but slicing returned no data.\n"
                "   This means the H5 files are from a DIFFERENT VIIRS tile than your current ROI.\n"
                "   Fix: delete all .h5 files and re-run Cell 4 to download the correct tile.\n"
                f"   Current ROI tile: LAT {TILE_LAT_MIN}-{TILE_LAT_MAX}, LON {TILE_LON_MIN}-{TILE_LON_MAX}"
            )

        ntl_median   = np.nanmedian(np.array(ntl_stack), axis=0)
        ntl_variance = np.nanvar(np.array(ntl_stack),    axis=0)
        h, w         = ntl_median.shape
        tf           = from_bounds(LON_MIN, LAT_MIN, LON_MAX, LAT_MAX, w, h)

        def save_tif(path, data):
            with rasterio.open(path, 'w', driver='GTiff', height=data.shape[0],
                               width=data.shape[1], count=1, dtype='float32',
                               crs='EPSG:4326', transform=tf) as dst:
                dst.write(np.nan_to_num(data, nan=-999.9).astype('float32'), 1)
        save_tif(tif_path, ntl_median)
        save_tif(var_path,  ntl_variance)
        print(f"✅ Re-composited TIF from {len(ntl_stack)} H5 files")

    with rasterio.open(tif_path) as src:
        ntl_data = src.read(1).astype(float)
        rast_tf  = src.transform
    with rasterio.open(var_path) as src:
        ntl_var = src.read(1).astype(float)

    ntl_data    = np.where(ntl_data == -999.9, np.nan, ntl_data)
    stable_mask = (ntl_var * 0.01) < 2.0
    dark_mask   = (ntl_data > 0.05) & (ntl_data < 2.0) & stable_mask
    bright_mask = (ntl_data >= 2.0) & stable_mask

    def cluster_type(mask, label_prefix, id_offset=0):
        rows, cols = np.where(mask)
        if len(rows) < 10: return []
        xs, ys = rasterio.transform.xy(rast_tf, rows, cols)
        coords = np.column_stack([ys, xs])
        db     = DBSCAN(eps=0.008, min_samples=6).fit(coords)
        out    = []
        for cid in set(db.labels_):
            if cid == -1: continue
            m = db.labels_ == cid
            out.append({
                'lat': round(coords[m,0].mean(), 6),
                'lon': round(coords[m,1].mean(), 6),
                'cluster_id':  int(cid + id_offset),
                'pixel_count': int(m.sum()),
                'ntl_mean':    round(float(np.nanmean(ntl_data[rows[m], cols[m]])), 4),
                'ntl_max':     round(float(np.nanmax(ntl_data[rows[m],  cols[m]])), 4),
                'ntl_std':     round(float(np.nanstd(ntl_data[rows[m],  cols[m]])), 4),
                'source':      label_prefix,
                'google_maps': f'https://www.google.com/maps?q={coords[m,0].mean():.6f},{coords[m,1].mean():.6f}'
            })
        return out

    dark_zones   = cluster_type(dark_mask,   'NTL_dark',   id_offset=0)
    bright_zones = cluster_type(bright_mask, 'NTL_bright', id_offset=10000)
    dark_zones_df = pd.DataFrame(dark_zones + bright_zones)

    if dark_zones_df.empty:
        raise RuntimeError("❌ Clustering produced zero zones. H5 files likely cover wrong region.")

    dark_zones_df.to_csv(csv_path, index=False)
    print(f"✅ Regenerated dark_zones.csv: {len(dark_zones_df)} zones")

print(f'\nLoaded {len(dark_zones_df)} dark zone centroids.')
print(f'Sampling {len(master_image.bandNames().getInfo())} bands at {len(dark_zones_df)} points...')

pts = [
    ee.Feature(ee.Geometry.Point([float(r['lon']), float(r['lat'])]),
               {'cluster_id': int(r['cluster_id']), 'ntl_mean': float(r['ntl_mean'])})
    for _, r in dark_zones_df.iterrows()
]
fc = ee.FeatureCollection(pts)

available_bands = master_image.bandNames().getInfo()
sampled = master_image.select(available_bands).unmask(0).sampleRegions(
    collection=fc, scale=500, geometries=True, tileScale=4
)

results = sampled.getInfo().get('features', [])
if len(results) == 0:
    print("❌ Still zero after regeneration.")
    print("   Most likely cause: H5 files in your VIIRS folder are from a different province.")
    print(f"   Delete all .h5 files in {VIIRS} and re-run Cell 4 to download correct ones.")
else:
    print(f"✅ Sampled {len(results)} points.")
    rows = []
    for feat in results:
        props = feat['properties']
        cid   = props['cluster_id']
        match = dark_zones_df[dark_zones_df['cluster_id'] == cid]
        if not match.empty:
            base = match.iloc[0].to_dict()
            base.update(props)
            rows.append(base)
    features_df = pd.DataFrame(rows)
    if 'google_maps' not in features_df.columns:
        features_df['google_maps'] = features_df.apply(
            lambda r: f"https://www.google.com/maps?q={r['lat']},{r['lon']}", axis=1)
    features_df.fillna(0, inplace=True)
    features_df.to_csv(f'{VIIRS}/features.csv', index=False)
    print(f"Saved features.csv — {features_df.shape[0]} rows × {features_df.shape[1]} cols")
    print(features_df[['lat','lon','ntl_mean','ntl_radiance','dw_built_prob','ghsl_built']].head(6).to_string())

import os, shutil, io
import torch, torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from torchvision import models, transforms
import numpy as np, requests
from PIL import Image

if 'BASE' not in globals():
    BASE  = '/content/drive/MyDrive/DarkMap'
    VIIRS = f'{BASE}/data/viirs'

if 'ROI' not in globals() or ROI is None:
    raise RuntimeError("❌ ROI not set. Run Cell 1.5 and click 'Set Location ✓' first.")

if 's2' not in globals():
    print(f"Re-building Sentinel-2 composite for {TARGET_PROVINCE}...")
    s2 = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
          .filterBounds(ROI)
          .filterDate('2023-01-01', '2023-12-31')
          .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 15))
          .select(['B2','B3','B4','B8','B11','B12'])
          .median().clip(ROI))

model_path   = f'{BASE}/models/darkmap_best.pth'
patch_dir    = f'{VIIRS}/patches'
device       = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(f"Device: {device}")

for d in ['village', 'non_village', 'forest', 'cropland', 'water']:
    os.makedirs(f'{patch_dir}/{d}', exist_ok=True)

def get_patch_url(lon, lat, image, bands, size=96, scale=10):
    pt     = ee.Geometry.Point([lon, lat])
    region = pt.buffer(size * scale / 2).bounds()
    return image.getThumbURL({
        'region': region, 'dimensions': f'{size}x{size}',
        'format': 'png', 'bands': bands, 'min': 0, 'max': 3000
    })

def fetch_arr(url, size=96):
    try:
        r   = requests.get(url, timeout=30)
        img = Image.open(io.BytesIO(r.content)).convert('RGB').resize((size, size))
        return np.array(img).astype(np.float32) / 255.0
    except Exception:
        return None

def fetch_patch_rgb(lon, lat, size=96):
    return fetch_arr(get_patch_url(lon, lat, s2, ['B4','B3','B2'], size), size)

class PatchDataset(Dataset):
    
    LABEL_MAP = {'village': 1, 'non_village': 0, 'forest': 0, 'cropland': 0, 'water': 0}

    def __init__(self, root, transform=None):
        self.items, self.transform = [], transform
        for cls, lbl in self.LABEL_MAP.items():
            folder = os.path.join(root, cls)
            if not os.path.exists(folder):
                continue
            for fname in os.listdir(folder):
                if fname.endswith('.npy'):
                    self.items.append((os.path.join(folder, fname), lbl))

    def __len__(self):
        return len(self.items)

    def __getitem__(self, idx):
        path, label = self.items[idx]
        try:
            img   = np.load(path)
            img_t = torch.from_numpy(img).permute(2, 0, 1)
            if self.transform:
                img_t = self.transform(img_t)
        except Exception:
            img_t = torch.zeros((3, 224, 224))
        tab = torch.zeros(12, dtype=torch.float32)
        return img_t, tab, torch.tensor(label).long()

class DarkMapCNN(nn.Module):
    
    def __init__(self, num_classes=2, tab_dim=12):
        super().__init__()
        self.backbone = models.efficientnet_b0(weights='IMAGENET1K_V1')
        in_f = self.backbone.classifier[1].in_features
        self.backbone.classifier = nn.Identity()
        self.tab_layer = nn.Sequential(
            nn.Linear(tab_dim, 32), nn.ReLU(), nn.BatchNorm1d(32))
        self.classifier = nn.Sequential(
            nn.Linear(in_f + 32, 256), nn.ReLU(), nn.Dropout(0.3),
            nn.Linear(256, num_classes))

    def forward(self, img, tab):
        x_img = self.backbone(img)
        x_tab = self.tab_layer(tab)
        return self.classifier(torch.cat((x_img, x_tab), dim=1))

def train_model(model, tr_ld, va_ld, save_path, epochs=15):
    if not tr_ld:
        return 0.0
    criterion = nn.CrossEntropyLoss(label_smoothing=0.1)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-4)
    best_acc  = 0.0
    for epoch in range(epochs):
        model.train()
        for imgs, tabs, lbls in tr_ld:
            imgs, tabs, lbls = imgs.to(device), tabs.to(device), lbls.to(device)
            optimizer.zero_grad()
            loss = criterion(model(imgs, tabs), lbls)
            loss.backward()
            optimizer.step()
        model.eval()
        correct = total = 0
        with torch.no_grad():
            for imgs, tabs, lbls in va_ld:
                imgs, tabs, lbls = imgs.to(device), tabs.to(device), lbls.to(device)
                _, pred = model(imgs, tabs).max(1)
                correct += pred.eq(lbls).sum().item()
                total   += lbls.size(0)
        acc = (correct / total * 100) if total > 0 else 0.0
        if acc >= best_acc:
            best_acc = acc
            torch.save(model.state_dict(), save_path)
        if epoch % 5 == 0:
            print(f'  Epoch {epoch:02d} | Val Acc: {acc:.1f}%')
    return best_acc
n_village_patches = len([f for f in os.listdir(f'{patch_dir}/village')
                          if f.endswith('.npy')])
if n_village_patches < 100:
    print(f'Sampling training patches from GEE ({TARGET_PROVINCE})...')
    dw_mode  = (ee.ImageCollection('GOOGLE/DYNAMICWORLD/V1')
                .filterBounds(ROI).filterDate('2023-01-01', '2023-12-31')
                .select('label').mode())
    wc_img   = ee.ImageCollection('ESA/WorldCover/v200').first().clip(ROI)

    built_dw   = dw_mode.updateMask(dw_mode.eq(6)).sample(region=ROI, scale=100, numPixels=1000, seed=42, geometries=True)
    built_wc   = wc_img.updateMask(wc_img.eq(50)).sample(region=ROI, scale=100, numPixels=400,  seed=99, geometries=True)
    forest_pts = dw_mode.updateMask(dw_mode.eq(1)).sample(region=ROI, scale=100, numPixels=350,  seed=7,  geometries=True)
    crop_pts   = dw_mode.updateMask(dw_mode.eq(4)).sample(region=ROI, scale=100, numPixels=350,  seed=13, geometries=True)
    water_pts  = dw_mode.updateMask(dw_mode.eq(0)).sample(region=ROI, scale=100, numPixels=200,  seed=21, geometries=True)

    built_info  = built_dw.merge(built_wc).getInfo()['features']
    forest_info = forest_pts.getInfo()['features']
    crop_info   = crop_pts.getInfo()['features']
    water_info  = water_pts.getInfo()['features']

    def batch_download(feats, folder, label):
        saved = 0
        for i, feat in enumerate(feats):
            c   = feat['geometry']['coordinates']
            arr = fetch_patch_rgb(c[0], c[1])
            if arr is not None:
                np.save(f'{patch_dir}/{folder}/patch_{i}.npy', arr)
                saved += 1
            if i % 100 == 0:
                print(f'  {label}: {i}/{len(feats)} saved={saved}')
        return saved

    batch_download(built_info,  'village',  'Village')
    batch_download(forest_info, 'forest',   'Forest')
    batch_download(crop_info,   'cropland', 'Cropland')
    batch_download(water_info,  'water',    'Water')
    for src in ['forest', 'cropland', 'water']:
        for fname in os.listdir(f'{patch_dir}/{src}'):
            if fname.endswith('.npy'):
                shutil.copy(f'{patch_dir}/{src}/{fname}',
                            f'{patch_dir}/non_village/{src}_{fname}')
else:
    print(f'✅ Patches already on Drive — village count: {n_village_patches}')

aug = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.RandomHorizontalFlip(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
])
full_ds = PatchDataset(patch_dir, transform=aug)
if len(full_ds) > 0:
    idx   = np.arange(len(full_ds))
    np.random.shuffle(idx)
    split = max(2, int(0.8 * len(idx)))
    tr_ld = DataLoader(torch.utils.data.Subset(full_ds, idx[:split]),
                       batch_size=8, shuffle=True, drop_last=True)
    va_ld = DataLoader(torch.utils.data.Subset(full_ds, idx[split:]),
                       batch_size=8, drop_last=False)
    model_cnn = DarkMapCNN().to(device)
    if os.path.exists(model_path):
        print(f"Loading existing weights (strict=False)...")
        model_cnn.load_state_dict(torch.load(model_path, map_location=device), strict=False)
    print(f"Training CNN on {len(full_ds)} patches ({TARGET_PROVINCE})...")
    best = train_model(model_cnn, tr_ld, va_ld, model_path)
    print(f"✅ CNN training complete. Best val acc: {best:.1f}%")
else:
    print("❌ No patches found. Skipping CNN training — using dummy model.")
    model_cnn = DarkMapCNN().to(device)

def predict_tta(model, arr, n_aug=4):
    
    model.eval()
    probs = []
    with torch.no_grad():
        for k in range(n_aug):
            a = arr if k % 2 == 0 else arr[:, ::-1, :]
            t = torch.from_numpy(a.copy()).permute(2, 0, 1).unsqueeze(0).to(device)
            t = transforms.Resize((224, 224))(t)
            t = transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])(t)
            tab = torch.zeros(1, 12).to(device)
            out = torch.softmax(model(t, tab), dim=1)
            probs.append(out[0, 1].item())
    return float(np.mean(probs))

print('\n✅ Cell 5 complete.')

import xgboost as xgb
import lightgbm as lgb
import joblib
import numpy as np
import pandas as pd
import os, json
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier

if 'VIIRS' not in globals():
    BASE  = '/content/drive/MyDrive/DarkMap'
    VIIRS = f'{BASE}/data/viirs'
    print(f"⚠️  Paths recovered: VIIRS={VIIRS}")

features_path = f'{VIIRS}/features.csv'
if os.path.exists(features_path):
    features_df = pd.read_csv(features_path)
    features_df.fillna(0, inplace=True)
    print(f"Loaded features.csv: {features_df.shape}")
else:
    print(f"❌ features.csv not found at {features_path}. Run Cell 4a-2 first.")
    raise FileNotFoundError(f"Missing: {features_path}")

CORE_CANDIDATES = [
    'B2','B3','B4','B8','B11','B12','NDVI','NDWI','NDBI','MNDWI','EVI','SAVI','BSI',
    'population','pop_log','dw_built_prob','dw_trees_prob','dw_crops_prob',
    'dw_water_prob','dw_grass_prob','dw_built_label','ghsl_built','wc_built',
    'wc_crops','wc_trees','wc_water','ntl_radiance','ntl_log','ntl_mean',
    'ntl_max','ntl_std','pixel_count','built_consensus','veg_score',
    'urban_score','water_flag','bright_flag','dark_flag'
]
EXISTING_COLS = [c for c in CORE_CANDIDATES if c in features_df.columns]

def add_interact(df, c1, c2, name):
    if c1 in df.columns and c2 in df.columns:
        df[name] = df[c1] * df[c2]
        return name
    return None

inter_names = [
    add_interact(features_df, 'ntl_radiance', 'population', 'ntl_x_pop'),
    add_interact(features_df, 'NDBI',         'population', 'ndbi_x_pop'),
    add_interact(features_df, 'dw_built_prob','ghsl_built', 'dw_x_ghsl'),
    add_interact(features_df, 'ntl_radiance', 'NDBI',       'ntl_x_ndbi')
]
ALL_FEAT = EXISTING_COLS + [n for n in inter_names if n is not None]
print(f'Active features: {len(ALL_FEAT)}')

def rule_label(row):
    ntl   = float(row.get('ntl_radiance',  0))
    dwb   = float(row.get('dw_built_prob', 0))
    pop   = float(row.get('population',    0))
    bcons = int(row.get('built_consensus', 0))
    if row.get('water_flag', 0) == 1:
        return 0
    if bcons >= 1 or dwb > 0.1 or pop > 0.5 or ntl > 0.05:
        return 2 if ntl > 1.0 else 1
    return 0

features_df['rule_label'] = features_df.apply(rule_label, axis=1)
y             = features_df['rule_label'].values
unique_classes = np.unique(y)
n_cls          = len(unique_classes)
print(f'Classes found: {unique_classes} (n={n_cls})')

X        = features_df[ALL_FEAT].values.astype(np.float32)
scaler   = StandardScaler().fit(X)
X_sc     = scaler.transform(X)
joblib.dump(scaler, f'{BASE}/models/scaler.pkl')

xgb_m = lgb_m = rf_m = None
if n_cls > 1:
    print("Training XGBoost + LightGBM + RandomForest ensemble...")

    unique_sorted = np.sort(unique_classes)
    label_map     = {orig: new for new, orig in enumerate(unique_sorted)}
    y_mapped      = np.array([label_map[v] for v in y])
    n_mapped      = len(unique_sorted)
    print(f"Label remapped: {label_map}  →  training on {n_mapped} classes")

    obj = 'multi:softprob' if n_mapped > 2 else 'binary:logistic'
    xgb_m = xgb.XGBClassifier(n_estimators=150, learning_rate=0.08,
                                max_depth=6, objective=obj,
                                eval_metric='mlogloss' if n_mapped > 2 else 'logloss')
    xgb_m.fit(X_sc, y_mapped)
    lgb_m = lgb.LGBMClassifier(n_estimators=150, verbose=-1)
    lgb_m.fit(X_sc, y_mapped)
    rf_m  = RandomForestClassifier(n_estimators=150, n_jobs=-1)
    rf_m.fit(X_sc, y_mapped)
    print("✅ Ensemble trained.")
else:
    y_mapped = y
    print("⚠️  Single class detected — heuristic-only mode.")
def get_safe_prob(m, i):
    
    if m is None:
        return 0.0
    try:
        p = m.predict_proba(X_sc[i:i+1])[0]
        if len(p) == 3: return float(p[1] + p[2])
        if len(p) == 2: return float(p[1])
    except Exception:
        pass
    return 0.0

results = []
for i, (_, row) in enumerate(features_df.iterrows()):
    cnn_score = 0.5
    if 'predict_tta' in globals() and 'model_cnn' in globals():
        try:
            arr = fetch_patch_rgb(float(row['lon']), float(row['lat']))
            if arr is not None:
                cnn_score = predict_tta(model_cnn, arr)
        except Exception:
            pass

    tab_score = (get_safe_prob(xgb_m, i) * 0.50 +
                 get_safe_prob(lgb_m, i) * 0.30 +
                 get_safe_prob(rf_m,  i) * 0.20)

    dw_score = float(row.get('dw_built_prob', 0))
    ensemble = (0.35 * cnn_score) + (0.35 * tab_score) + (0.30 * dw_score)

    ntl = float(row.get('ntl_radiance', 0))
    if ensemble > 0.4 or ntl > 1.0:
        lab  = 'electrified_village' if ntl >= 2.0 else 'unelectrified_village'
        conf = max(ensemble, 0.50)
    else:
        lab  = 'non_village'
        conf = 1.0 - ensemble

    results.append({
        'cluster_id':    int(row.get('cluster_id', i)),
        'lat':           float(row['lat']),
        'lon':           float(row['lon']),
        'ntl_radiance':  ntl,
        'predicted_class': lab,
        'confidence':    round(float(conf), 3),
        'cnn_score':     round(float(cnn_score), 3),
        'tab_score':     round(float(tab_score), 3),
        'ensemble_score':round(float(ensemble),  3),
        'google_maps':   str(row.get('google_maps', f'https://www.google.com/maps?q={row["lat"]},{row["lon"]}'))
    })

output_df = pd.DataFrame(results)
output_df.to_csv(f'{VIIRS}/darkmap_ml_classified.csv', index=False)

print(f'\n=== CELL 8 COMPLETE ===')
print(output_df['predicted_class'].value_counts().to_string())
print(f'Mean confidence: {output_df["confidence"].mean():.3f}')

from folium.plugins import HeatMap, MiniMap, Fullscreen
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from io import BytesIO
import base64, folium
import pandas as pd, numpy as np

output_df   = pd.read_csv(f'{VIIRS}/darkmap_ml_classified.csv')
features_df = pd.read_csv(f'{VIIRS}/features.csv')
features_df.fillna(0, inplace=True)

for df_fix in [output_df, features_df]:
    if 'cluster_id' not in df_fix.columns:
        df_fix.reset_index(inplace=True)
        if 'index' in df_fix.columns:
            df_fix.rename(columns={'index': 'cluster_id'}, inplace=True)

FEAT_COLS = [c for c in ['ntl_radiance','population','NDVI','NDBI',
                          'dw_built_prob','ghsl_built','built_consensus',
                          'wc_built','google_maps']
             if c in features_df.columns]
output_df = output_df.merge(
    features_df[['cluster_id'] + FEAT_COLS],
    on='cluster_id', how='left', suffixes=('', '_feat'))
dup_cols = [c for c in output_df.columns if c.endswith('_feat')]
output_df.drop(columns=dup_cols, inplace=True, errors='ignore')
output_df.fillna(0, inplace=True)

if 'google_maps' not in output_df.columns or output_df['google_maps'].eq(0).all():
    output_df['google_maps'] = output_df.apply(
        lambda r: f"https://www.google.com/maps?q={r['lat']},{r['lon']}", axis=1)

for col in ['cnn_score', 'tab_score', 'ensemble_score']:
    if col not in output_df.columns:
        output_df[col] = 0.5

n_unelec  = (output_df['predicted_class'] == 'unelectrified_village').sum()
n_elec    = (output_df['predicted_class'] == 'electrified_village').sum()
n_non     = (output_df['predicted_class'] == 'non_village').sum()
n_total   = len(output_df)
mean_conf = output_df['confidence'].mean()

COLOR = {
    'unelectrified_village': '#FF3B3B',
    'electrified_village':   '#3BFF8A',
    'non_village':           '#3B8AFF'
}

map_lat = (LAT_MIN + LAT_MAX) / 2
map_lon = (LON_MIN + LON_MAX) / 2

m = folium.Map(location=[map_lat, map_lon], zoom_start=10, tiles=None, prefer_canvas=True)
folium.TileLayer(tiles=tile_url, attr='GEE/Sentinel-2',
                 name='Sentinel-2 Satellite', overlay=False, control=True).add_to(m)
folium.TileLayer('CartoDB dark_matter', name='Dark Map', overlay=False, control=True).add_to(m)
folium.TileLayer('OpenStreetMap', name='Street Map', overlay=False, control=True).add_to(m)

heat_ntl = [[float(r['lat']), float(r['lon']),
             min(float(r.get('ntl_radiance', 0)) / 4.0, 1.0)]
            for _, r in output_df.iterrows()
            if float(r.get('ntl_radiance', 0)) > 0.005]
if heat_ntl:
    HeatMap(heat_ntl, name='NTL Radiance Heatmap', min_opacity=0.25,
            radius=20, blur=14,
            gradient={0.0:'#000033', 0.2:'#000099', 0.5:'#FF6600',
                      0.8:'#FFCC00', 1.0:'#FFFFFF'}).add_to(m)

unelec_grp = folium.FeatureGroup(name='Unelectrified Villages', show=True)
elec_grp   = folium.FeatureGroup(name='Electrified Villages',   show=True)
non_grp    = folium.FeatureGroup(name='Non-Villages',           show=True)
GRPMAP = {'unelectrified_village': unelec_grp,
           'electrified_village':   elec_grp,
           'non_village':           non_grp}

for _, row in output_df.iterrows():
    pred    = str(row['predicted_class'])
    color   = COLOR.get(pred, '#FFFFFF')
    label_t = pred.replace('_', ' ').title()
    conf    = float(row['confidence'])
    bcons   = int(row.get('built_consensus', 0))
    radius  = max(6, min(20, 6 + bcons * 3))
    cc      = '#3BFF8A' if conf > 0.85 else '#FFAA33' if conf > 0.65 else '#FF3B3B'
    popup_html = f

    folium.CircleMarker(
        location=[float(row['lat']), float(row['lon'])],
        radius=radius, color=color, fill=True,
        fill_color=color, fill_opacity=max(0.5, conf), weight=1.5,
        popup=folium.Popup(popup_html, max_width=280),
        tooltip=f"{label_t} | {conf*100:.0f}%"
    ).add_to(GRPMAP.get(pred, non_grp))

for g in [unelec_grp, elec_grp, non_grp]:
    g.add_to(m)

fig = plt.figure(figsize=(14, 3.5), facecolor='#0a0a0a')
gs  = gridspec.GridSpec(1, 3, figure=fig, wspace=0.4)

def dax(ax):
    ax.set_facecolor('#0f0f0f')
    for s in ax.spines.values(): s.set_edgecolor('#2a2a2a')
    ax.tick_params(colors='#555', labelsize=7)
    return ax

ax1 = dax(fig.add_subplot(gs[0]))
sizes = [max(0, n_unelec), max(0, n_elec), max(0, n_non)]
if sum(sizes) > 0:
    ax1.pie(sizes, colors=['#FF3B3B','#3BFF8A','#3B8AFF'],
            labels=['Unelec.','Elec.','Non-V.'],
            autopct='%1.0f%%', startangle=90,
            textprops={'color':'#999','fontsize':7},
            wedgeprops={'width':0.5})
ax1.set_title('Distribution', color='#888', fontsize=9)

ax2 = dax(fig.add_subplot(gs[1]))
ax2.hist(output_df['confidence'], bins=20, color='#FFAA33', alpha=0.85)
ax2.set_title('Confidence Distribution', color='#888', fontsize=9)
ax2.set_xlabel('Confidence', color='#666', fontsize=7)

ax3 = dax(fig.add_subplot(gs[2]))
for cls, clr in COLOR.items():
    sub = output_df[output_df['predicted_class'] == cls]['confidence']
    if len(sub) > 0:
        ax3.scatter([cls.split('_')[0]]*len(sub), sub, c=clr, alpha=0.6, s=20)
ax3.set_title('Confidence by Class', color='#888', fontsize=9)

buf = BytesIO()
plt.savefig(buf, format='png', dpi=110, bbox_inches='tight', facecolor='#0a0a0a')
plt.close(fig)
buf.seek(0)
chart_b64 = base64.b64encode(buf.read()).decode()

stats_html = (f'<div style="position:fixed;bottom:20px;right:20px;z-index:1000;'
              f'background:rgba(10,10,10,0.95);padding:10px;border-radius:12px;'
              f'border:1px solid #222;">'
              f'<img src="data:image/png;base64,{chart_b64}" '
              f'style="width:480px;border-radius:6px;display:block"></div>')
m.get_root().html.add_child(folium.Element(stats_html))

MiniMap(toggle_display=True, tile_layer='CartoDB dark_matter', position='bottomleft').add_to(m)
Fullscreen(position='topleft').add_to(m)
folium.LayerControl(collapsed=False, position='bottomright').add_to(m)

m.save(f'{VIIRS}/darkmap_ml_final.html')
print(f'\n✅ Initial map saved: {VIIRS}/darkmap_ml_final.html')
print(f'   Unelectrified: {n_unelec} | Electrified: {n_elec} | Non-village: {n_non}')
m

import glob, os
import h5py, rasterio
from rasterio.transform import from_bounds
import numpy as np, pandas as pd, folium
from sklearn.cluster import DBSCAN
from folium.plugins import MiniMap, Fullscreen

def temporal_cluster(lats, lons, eps=0.008, min_s=2):
    
    if len(lats) == 0:
        return []
    coords = np.column_stack([lats, lons])
    db     = DBSCAN(eps=eps, min_samples=min_s).fit(coords)
    out    = []
    for cid in set(db.labels_):
        if cid == -1: continue
        m = db.labels_ == cid
        out.append({
            'lat':         round(float(coords[m, 0].mean()), 6),
            'lon':         round(float(coords[m, 1].mean()), 6),
            'pixel_count': int(m.sum()),
            'google_maps': f"https://www.google.com/maps?q={coords[m,0].mean():.6f},{coords[m,1].mean():.6f}"
        })
    return out

GRID_SIZE     = 2400
VIIRS_TILE_LAT = int(LAT_MIN // 10) * 10
VIIRS_TILE_LON = int(LON_MIN // 10) * 10
T_LAT_MAX      = float(VIIRS_TILE_LAT + 10)
T_LON_MIN      = float(VIIRS_TILE_LON)

row_min = int(np.clip((T_LAT_MAX - LAT_MAX) / 10.0 * GRID_SIZE, 0, GRID_SIZE))
row_max = int(np.clip((T_LAT_MAX - LAT_MIN) / 10.0 * GRID_SIZE, 0, GRID_SIZE))
col_min = int(np.clip((LON_MIN - T_LON_MIN) / 10.0 * GRID_SIZE, 0, GRID_SIZE))
col_max = int(np.clip((LON_MAX - T_LON_MIN) / 10.0 * GRID_SIZE, 0, GRID_SIZE))

width, height  = (col_max - col_min), (row_max - row_min)
new_transform  = from_bounds(LON_MIN, LAT_MIN, LON_MAX, LAT_MAX, width, height)

h5_files  = sorted(glob.glob(f'{VIIRS}/*.h5'))
ntl_stack = []
print(f'Loading {len(h5_files)} VIIRS granules...')
for hf in h5_files:
    try:
        with h5py.File(hf, 'r') as f:
            ds = 'HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields/Gap_Filled_DNB_BRDF-Corrected_NTL'
            ntl = f[ds][row_min:row_max, col_min:col_max].astype(float)
            ntl[(ntl <= -1.0) | (ntl == 65535)] = np.nan
            ntl = ntl * 0.1
            if np.nanmax(ntl) > 0:
                ntl_stack.append(ntl)
    except Exception as e:
        print(f'  Skipped {os.path.basename(hf)}: {e}')

if not ntl_stack:
    print("❌ No valid NTL data for temporal analysis.")
else:
    ntl_arr   = np.array(ntl_stack)
    mid       = len(ntl_arr) // 2
    ntl_early = np.nan_to_num(np.nanmedian(ntl_arr[:mid], axis=0))
    ntl_late  = np.nan_to_num(np.nanmedian(ntl_arr[mid:], axis=0))
    ntl_delta = ntl_late - ntl_early

    ghost_mask   = (ntl_early > 0.45) & (ntl_late < 0.20)
    emerged_mask = (ntl_early < 0.12) & (ntl_late > 0.45)

    def px_to_latlon(r, c):
        xs, ys = rasterio.transform.xy(new_transform, r, c)
        return np.array(ys), np.array(xs)

    g_lats, g_lons = px_to_latlon(*np.where(ghost_mask))
    e_lats, e_lons = px_to_latlon(*np.where(emerged_mask))

    ghost_zones   = temporal_cluster(g_lats, g_lons)
    emerged_zones = temporal_cluster(e_lats, e_lons)

    meta = {'driver': 'GTiff', 'dtype': 'float32', 'nodata': 0,
            'width': width, 'height': height, 'count': 1,
            'crs': 'EPSG:4326', 'transform': new_transform}
    with rasterio.open(f'{VIIRS}/ntl_trend.tif', 'w', **meta) as dst:
        dst.write(ntl_delta.astype('float32'), 1)

    classified_df = pd.read_csv(f'{VIIRS}/darkmap_ml_classified.csv')
    unelec_df     = classified_df[classified_df['predicted_class'] == 'unelectrified_village'].copy()
    unelec_df['type'] = 'unelectrified_village'

    ngo_parts = [unelec_df[['lat', 'lon', 'type']]]
    if ghost_zones:
        ngo_parts.append(pd.DataFrame(ghost_zones).assign(type='ghost_village'))
    if emerged_zones:
        ngo_parts.append(pd.DataFrame(emerged_zones).assign(type='emerged_settlement'))
    ngo_df = pd.concat(ngo_parts, ignore_index=True)
    ngo_df.to_csv(f'{VIIRS}/darkmap_ngo_targets.csv', index=False)

    m2 = folium.Map(location=[(LAT_MIN+LAT_MAX)/2, (LON_MIN+LON_MAX)/2],
                    zoom_start=11, tiles='CartoDB dark_matter')
    COLORS = {'unelectrified_village': '#FF3B3B',
              'ghost_village':         '#FF9500',
              'emerged_settlement':    '#00CFFF'}

    for _, r in ngo_df.iterrows():
        color = COLORS.get(r['type'], '#FFF')
        gm    = r.get('google_maps', f"https://www.google.com/maps?q={r['lat']},{r['lon']}")
        folium.CircleMarker(
            location=[float(r['lat']), float(r['lon'])],
            radius=7, color=color, fill=True, fill_opacity=0.75,
            popup=f"<b style='color:{color}'>{r['type'].upper()}</b><br>"
                  f"Pixels: {r.get('pixel_count','N/A')}<br>"
                  f"<a href='{gm}' target='_blank'>📍 Maps</a>"
        ).add_to(m2)

    MiniMap(toggle_display=True).add_to(m2)
    Fullscreen(position='topleft').add_to(m2)
    m2.save(f'{VIIRS}/darkmap_ngo_targets.html')
    print(f'\n✅ Temporal analysis complete:')
    print(f'   Ghost villages:      {len(ghost_zones)}')
    print(f'   Emerged settlements: {len(emerged_zones)}')
    print(f'   NGO CSV saved:       {VIIRS}/darkmap_ngo_targets.csv')
    m2

import pandas as pd, numpy as np, requests

features_df = pd.read_csv(f'{VIIRS}/features.csv')
features_df.fillna(0, inplace=True)

if 'cluster_id' not in features_df.columns:
    features_df.reset_index(inplace=True)
    features_df.rename(columns={'index': 'cluster_id'}, inplace=True)

def get_grid_nodes(lat_min, lat_max, lon_min, lon_max):
    
    centre = ((lat_min + lat_max) / 2, (lon_min + lon_max) / 2)
    try:
        q = f
        r  = requests.post("https://overpass-api.de/api/interpreter",
                           data={"data": q},
                           headers={"User-Agent": "DarkMAP/1.0"},
                           timeout=30)
        els = r.json().get("elements", [])
        nodes = []
        for el in els:
            lat = el.get("lat") or el.get("center", {}).get("lat")
            lon = el.get("lon") or el.get("center", {}).get("lon")
            if lat and lon:
                nodes.append((float(lat), float(lon)))
        if nodes:
            print(f"✅ {len(nodes)} real OSM power nodes found.")
            return nodes
        print("⚠️  No OSM power nodes — using centroid fallback.")
        return [centre]
    except Exception as e:
        print(f"⚠️  Overpass failed ({e}) — centroid fallback.")
        return [centre]

GRID_NODES = get_grid_nodes(LAT_MIN, LAT_MAX, LON_MIN, LON_MAX)

def haversine(lat1, lon1, lat2, lon2):
    R    = 6371.0
    dlat = np.radians(lat2 - lat1)
    dlon = np.radians(lon2 - lon1)
    a    = (np.sin(dlat/2)**2 +
            np.cos(np.radians(lat1)) * np.cos(np.radians(lat2)) * np.sin(dlon/2)**2)
    return R * 2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a))

def min_grid_dist(lat, lon):
    return min(haversine(lat, lon, gn[0], gn[1]) for gn in GRID_NODES)

features_df['dist_grid_km']        = features_df.apply(
    lambda r: min_grid_dist(float(r['lat']), float(r['lon'])), axis=1)
features_df['grid_proximity_score'] = 1.0 / (1.0 + features_df['dist_grid_km'] / 10.0)
features_df['grid_close']           = (features_df['dist_grid_km'] <  5).astype(int)
features_df['grid_medium']          = (features_df['dist_grid_km'] < 20).astype(int)
features_df['grid_remote']          = (features_df['dist_grid_km'] > 30).astype(int)
print(f'Grid dist — min: {features_df["dist_grid_km"].min():.1f}km  '
      f'max: {features_df["dist_grid_km"].max():.1f}km  '
      f'mean: {features_df["dist_grid_km"].mean():.1f}km')
if 'slope' in features_df.columns:
    srtm_ee = ee.Image('USGS/SRTMGL1_003')
    tri_ee  = srtm_ee.reduceNeighborhood(
        reducer=ee.Reducer.stdDev(),
        kernel=ee.Kernel.square(1)
    ).rename('TRI')
    fc_tri  = ee.FeatureCollection([
        ee.Feature(ee.Geometry.Point([float(r['lon']), float(r['lat'])]),
                   {'cluster_id': int(r['cluster_id'])})
        for _, r in features_df.iterrows()
    ])
    tri_sampled = tri_ee.sampleRegions(collection=fc_tri, scale=30, geometries=True)
    tri_map     = {f['properties']['cluster_id']: (f['properties'].get('TRI') or 0)
                   for f in tri_sampled.getInfo()['features']}
    features_df['TRI'] = features_df['cluster_id'].map(lambda c: tri_map.get(c, 0))
else:
    features_df['TRI'] = 0

features_df['tri_flat']   = (features_df['TRI'] < 10).astype(int)
features_df['tri_rugged'] = (features_df['TRI'] > 30).astype(int)

ndvi_v  = features_df.get('NDVI',         pd.Series([0.0]*len(features_df)))
ntl_v   = features_df.get('ntl_radiance', pd.Series([0.0]*len(features_df)))
trees_v = features_df.get('dw_trees_prob',pd.Series([0.0]*len(features_df)))
features_df['canopy_flag']    = ((ndvi_v > 0.6) & (trees_v > 0.4) & (ntl_v < 0.5)).astype(int)
features_df['canopy_penalty'] = (ndvi_v * trees_v * (1.0 - ntl_v.clip(0,2)/2.0)).clip(0,1)
features_df['ntl_canopy_adj'] = (ntl_v + features_df['canopy_penalty'] * 0.3).clip(0, 5)
print(f'Canopy-flagged zones: {features_df["canopy_flag"].sum()}')

ghsl_v = features_df.get('ghsl_built',     pd.Series([0.0]*len(features_df)))
bldg_v = features_df.get('building_count', pd.Series([0.0]*len(features_df)))
bldg_c = features_df.get('building_conf',  pd.Series([0.0]*len(features_df)))
features_df['ghsl_norm']          = (ghsl_v / (ghsl_v.max() + 1)).clip(0, 1)
features_df['bldg_log']           = np.log1p(bldg_v)
features_df['bldg_norm']          = (features_df['bldg_log'] / (features_df['bldg_log'].max() + 1)).clip(0, 1)
features_df['built_surface_sync'] = features_df['ghsl_norm'] * 0.5 + features_df['bldg_norm'] * 0.5
features_df['ghsl_bldg_agree']    = ((ghsl_v > 0) & (bldg_v > 0)).astype(int)
features_df['ghsl_bldg_conflict'] = (((ghsl_v > 100) & (bldg_v == 0)) |
                                      ((ghsl_v == 0)  & (bldg_v > 5))).astype(int)
features_df['built_signal_final'] = np.where(
    features_df['ghsl_bldg_agree'] == 1,
    (features_df['built_surface_sync'] * 1.2).clip(0, 1),
    np.where(ghsl_v > 0, features_df['ghsl_norm'], features_df['bldg_norm'])
)

C_k_low, C_k_high = 8_000, 15_000
C_p_low, C_p_high = 150, 300
PEOPLE_PER_UNIT   = 4.5

def calc_cost(row):
    D          = float(row.get('dist_grid_km', 10.0))
    pop        = float(row.get('population',    0.0))
    tri        = float(row.get('TRI',           0.0))
    slope_v    = float(row.get('slope',         0.0))
    tf         = min(1.0 + (tri/50.0) + (slope_v/20.0), 3.0)
    ck_adj     = C_k_low + (C_k_high - C_k_low) * min(tf - 1.0, 1.0)
    cp_adj     = C_p_low + (C_p_high - C_p_low) * min(tf - 1.0, 1.0)
    area       = max(1.0, float(row.get('pixel_count', 1)) * 0.25)
    est_pop    = np.clip(pop * area * PEOPLE_PER_UNIT, 10, 5000)
    cable_cost = D * ck_adj * tf
    dist_cost  = est_pop * cp_adj
    total      = cable_cost + dist_cost
    cpc        = total / max(1, est_pop)
    if   total <  50_000: tier = 'TIER_1_HIGH_ROI'
    elif total < 150_000: tier = 'TIER_2_MEDIUM_ROI'
    elif total < 500_000: tier = 'TIER_3_LOW_ROI'
    else:                 tier = 'TIER_4_VERY_REMOTE'
    return pd.Series({
        'est_population':  round(est_pop),
        'cable_cost_usd':  round(cable_cost),
        'total_cost_usd':  round(total),
        'cost_per_capita': round(cpc, 1),
        'terrain_factor':  round(tf, 2),
        'priority_tier':   tier
    })

print('Calculating electrification costs...')
cost_df = features_df.apply(calc_cost, axis=1)
features_df = pd.concat([features_df, cost_df], axis=1)
print(f'Total estimated cost (all zones): ${features_df["total_cost_usd"].sum():,.0f}')

features_df.fillna(0, inplace=True)
features_df.to_csv(f'{VIIRS}/features.csv', index=False)
print(f'✅ Cell 10 complete — features shape: {features_df.shape}')

import pandas as pd, numpy as np, rasterio

features_df = pd.read_csv(f'{VIIRS}/features.csv')
features_df.fillna(0, inplace=True)
if 'cluster_id' not in features_df.columns:
    features_df.reset_index(inplace=True)
    features_df.rename(columns={'index':'cluster_id'}, inplace=True)

sar_vv   = features_df.get('SAR_VV',         pd.Series([-20.0]*len(features_df)))
bldg_cnt = features_df.get('building_count',  pd.Series([0.0]*len(features_df)))
ghsl_b   = features_df.get('ghsl_built',      pd.Series([0.0]*len(features_df)))

sar_norm  = ((sar_vv + 25) / 25).clip(0, 1)
bldg_norm = (np.log1p(bldg_cnt) / 5.0).clip(0, 1)
ghsl_norm = (np.log1p(ghsl_b)   / 8.0).clip(0, 1)
features_df['asset_score'] = sar_norm*0.4 + bldg_norm*0.3 + ghsl_norm*0.3

def wealth_tier(row):
    sar  = float(row.get('SAR_VV',        -20))
    bldg = float(row.get('building_count',  0))
    ghsl = float(row.get('ghsl_built',      0))
    pop  = float(row.get('population',      0))
    if bldg == 0 and ghsl == 0:      return 'UNDETECTED'
    if sar > -10 and bldg > 3:       return 'TIER_A_INDUSTRIAL'
    if sar > -15 and (ghsl>50 or bldg>2): return 'TIER_B_CONCRETE'
    if bldg > 0  and sar < -18:      return 'TIER_C_BIOMASS'
    if ghsl > 0  and pop > 5:        return 'TIER_D_SUBSISTENCE'
    return 'TIER_E_MARGINAL'

features_df['wealth_tier'] = features_df.apply(wealth_tier, axis=1)
print('Wealth tiers:\n' + features_df['wealth_tier'].value_counts().to_string())

try:
    g15 = (ee.ImageCollection('JRC/GHSL/P2023A/GHS_BUILT_S')
           .filterDate('2015-01-01','2016-01-01').first()
           .select('built_surface').rename('ghsl_2015').clip(ROI))
    g20 = (ee.ImageCollection('JRC/GHSL/P2023A/GHS_BUILT_S')
           .filterDate('2020-01-01','2021-01-01').first()
           .select('built_surface').rename('ghsl_2020').clip(ROI))
    gdelta = g20.subtract(g15).rename('ghsl_delta')

    fc_g = ee.FeatureCollection([
        ee.Feature(ee.Geometry.Point([float(r['lon']), float(r['lat'])]),
                   {'cluster_id': int(r['cluster_id'])})
        for _, r in features_df.iterrows()
    ])
    sampled = gdelta.addBands(g15).addBands(g20).sampleRegions(
        collection=fc_g, scale=30, geometries=True)
    delta_map = {
        f['properties']['cluster_id']: {
            'ghsl_2015':  f['properties'].get('ghsl_2015',  0) or 0,
            'ghsl_2020':  f['properties'].get('ghsl_2020',  0) or 0,
            'ghsl_delta': f['properties'].get('ghsl_delta', 0) or 0,
        }
        for f in sampled.getInfo()['features']
    }
    features_df['ghsl_2015']  = features_df['cluster_id'].map(lambda c: delta_map.get(c, {}).get('ghsl_2015', 0))
    features_df['ghsl_2020']  = features_df['cluster_id'].map(lambda c: delta_map.get(c, {}).get('ghsl_2020', 0))
    features_df['ghsl_delta'] = features_df['cluster_id'].map(lambda c: delta_map.get(c, {}).get('ghsl_delta', 0))
    features_df['growth_rate_pct'] = np.where(
        features_df['ghsl_2015'] > 0,
        (features_df['ghsl_delta'] / (features_df['ghsl_2015'] + 1)) * 100 / 5.0,
        0.0)
    ntl_col = features_df.get('ntl_radiance', pd.Series([0]*len(features_df)))
    features_df['infra_emergency'] = (
        (features_df['growth_rate_pct'] > 15) & (ntl_col < 0.5)
    ).astype(int)
    print(f'Infrastructure emergencies (fast-growing + dark): {features_df["infra_emergency"].sum()}')
except Exception as e:
    features_df['ghsl_2015'] = features_df['ghsl_2020'] = features_df['ghsl_delta'] = 0
    features_df['growth_rate_pct'] = 0.0
    features_df['infra_emergency'] = 0
    print(f'GHSL delta skipped ({e}) — set to 0')

ntl_tif = f'{VIIRS}/{REGION_SLUG}_ntl.tif'
if os.path.exists(ntl_tif):
    with rasterio.open(ntl_tif) as src:
        ntl_arr = src.read(1).astype(float)
        ntl_tf  = src.transform
    ntl_arr = np.where((ntl_arr == -999.9) | (ntl_arr < 0), np.nan, ntl_arr)

    def buffer_radiance(lat, lon, buf_km=2.5):
        deg   = buf_km / 111.0
        vals  = []
        for dlat in np.linspace(-deg, deg, 12):
            for dlon in np.linspace(-deg, deg, 12):
                dist = np.sqrt(dlat**2 + dlon**2) * 111
                if 0.5 < dist < buf_km:
                    try:
                        py, px = rasterio.transform.rowcol(ntl_tf, lon+dlon, lat+dlat)
                        v = ntl_arr[py, px]
                        if not np.isnan(v): vals.append(v)
                    except Exception:
                        pass
        return float(np.nanmean(vals)) if vals else 0.0
    print('Calculating halo/shadow-electrified analysis...')
    features_df['buffer_ntl_mean'] = features_df.apply(
        lambda r: buffer_radiance(float(r['lat']), float(r['lon'])), axis=1)
    ntl_center = features_df.get('ntl_radiance', pd.Series([0.0]*len(features_df)))
    features_df['halo_ratio']         = features_df['buffer_ntl_mean'] / (ntl_center + 0.01)
    features_df['shadow_electrified'] = (
        (ntl_center < 0.5) &
        (features_df['buffer_ntl_mean'] > 1.0) &
        (features_df['halo_ratio'] > 3.0)
    ).astype(int)
    print(f'Shadow-electrified zones: {features_df["shadow_electrified"].sum()}')
else:
    print(f'⚠️  NTL TIF not found at {ntl_tif} — shadow analysis skipped')
    features_df['buffer_ntl_mean']    = 0.0
    features_df['halo_ratio']         = 0.0
    features_df['shadow_electrified'] = 0

features_df.fillna(0, inplace=True)
features_df.to_csv(f'{VIIRS}/features.csv', index=False)
print(f'✅ Cell 11 complete — features shape: {features_df.shape}')

import pandas as pd, numpy as npl

output_df   = pd.read_csv(f'{VIIRS}/darkmap_ml_classified.csv')
features_df = pd.read_csv(f'{VIIRS}/features.csv')
features_df.fillna(0, inplace=True)

for df_fix in [output_df, features_df]:
    if 'cluster_id' not in df_fix.columns:
        df_fix.reset_index(inplace=True)
        df_fix.rename(columns={'index':'cluster_id'}, inplace=True)

output_df   = output_df.loc[:, ~output_df.columns.duplicated()]
features_df = features_df.loc[:, ~features_df.columns.duplicated()]

MERGE_COLS = [c for c in [
    'ntl_radiance','population','NDVI','NDBI','ghsl_built','dw_built_prob',
    'wc_built','built_consensus','consensus_v2','terrain_village_ok',
    'water_risk','bldg_log','sar_village_flag','lst_warm_flag',
    'SAR_ratio','LST_celsius','slope','dist_grid_km','TRI',
    'growth_rate_pct','infra_emergency','shadow_electrified',
    'priority_tier','wealth_tier','total_cost_usd','cost_per_capita',
    'google_maps'
] if c in features_df.columns]

output_df = output_df.merge(
    features_df[['cluster_id'] + MERGE_COLS],
    on='cluster_id', how='left', suffixes=('', '_feat'))
dup = [c for c in output_df.columns if c.endswith('_feat')]
output_df.drop(columns=dup, inplace=True, errors='ignore')
output_df = output_df.loc[:, ~output_df.columns.duplicated()]
output_df.fillna(0, inplace=True)

if 'google_maps' not in output_df.columns or output_df['google_maps'].eq(0).all():
    output_df['google_maps'] = output_df.apply(
        lambda r: f"https://www.google.com/maps?q={r['lat']},{r['lon']}", axis=1)

def fact_check(row):
    
    pred    = str(row['predicted_class'])
    conf    = float(row.get('confidence',      0.5))
    ntl     = float(row.get('ntl_radiance',    0))
    pop     = float(row.get('population',      0))
    ghsl    = float(row.get('ghsl_built',      0))
    dw_prob = float(row.get('dw_built_prob',   0))
    wc      = int(row.get('wc_built',          0))
    water_r = int(row.get('water_risk',        0))
    terrain = int(row.get('terrain_village_ok',1))
    bldg    = float(row.get('bldg_log',        0))
    sar_f   = int(row.get('sar_village_flag',  0))
    lst_w   = int(row.get('lst_warm_flag',     0))
    cv2     = int(row.get('consensus_v2',      0))
    ndvi    = float(row.get('NDVI',            0))
    ndbi    = float(row.get('NDBI',            0))

    vv, vnv, evidence, warnings = 0, 0, [], []

    if 0.05 < ntl < 2.0:  vv  += 2; evidence.append(f'NTL dim {ntl:.3f}')
    elif ntl >= 2.0:       vv  += 1; evidence.append(f'NTL bright {ntl:.3f}')
    else:                  vnv += 1

    if pop > 10:   vv  += 2; evidence.append(f'Pop {pop:.0f}')
    elif pop > 3:  vv  += 1; evidence.append(f'Pop low {pop:.1f}')
    else:          vnv += 1

    if ghsl > 100: vv  += 3; evidence.append(f'GHSL {ghsl:.0f}')
    elif ghsl > 0: vv  += 2; evidence.append(f'GHSL low {ghsl:.0f}')
    else:          vnv += 1

    if bldg > 1.0: vv  += 3; evidence.append('Buildings detected')
    elif bldg > 0: vv  += 1

    if dw_prob > 0.4:  vv += 2; evidence.append(f'DW built {dw_prob:.2f}')
    elif dw_prob > 0.15: vv += 1

    if wc == 1:    vv  += 2; evidence.append('WorldCover built')
    if sar_f == 1: vv  += 1; evidence.append('SAR urban signal')
    if lst_w == 1: vv  += 1; evidence.append('Thermal warm')
    if terrain == 0:    vnv += 3; warnings.append('Steep/high terrain')
    if water_r >= 2:    vnv += 3; warnings.append(f'Water risk {water_r}/3')
    if ndvi > 0.75 and dw_prob < 0.05:    vnv += 3; warnings.append('Dense forest')
    if ndbi < -0.2 and ghsl == 0 and bldg == 0: vnv += 2; warnings.append('No built spectral sig')

    total   = vv + vnv
    v_ratio = vv / max(1, total)

    if cv2 >= 5:
        verdict, verified = 'CONFIRMED', pred
        fc = min(0.99, conf + 0.05)
    elif cv2 >= 3 and vv > vnv:
        verdict, verified = 'CONFIRMED', pred
        fc = conf
    elif warnings and vnv > vv:
        verdict, verified = 'REJECTED', 'non_village'
        fc = min(0.99, 0.5 + (vnv - vv) * 0.05)
    elif vv > vnv * 1.5:
        verdict, verified = 'LIKELY', pred
        fc = min(0.95, v_ratio * 0.9)
    elif vv > vnv:
        verdict, verified = 'UNCERTAIN', pred
        fc = min(0.75, v_ratio * 0.8)
    else:
        verdict, verified = 'UNCERTAIN', pred
        fc = min(0.65, conf * 0.85)

    if pred in ['unelectrified_village','electrified_village'] and verdict == 'REJECTED':
        verified = 'non_village'
    if pred == 'non_village' and cv2 >= 4 and vv > 8:
        verdict  = 'UPGRADED'
        verified = 'unelectrified_village' if ntl < 2.0 else 'electrified_village'
        fc       = min(0.90, v_ratio * 0.9)

    return pd.Series({
        'fact_verdict':      verdict,
        'verified_label':    verified,
        'verified_conf':     round(fc, 3),
        'votes_village':     vv,
        'votes_non_village': vnv,
        'evidence_str':      ' | '.join(evidence[:4]),
        'warning_str':       ' | '.join(warnings[:3]),
        'vote_ratio':        round(v_ratio, 3)
    })

print('Running multi-source fact-check...')
fact_df = output_df.apply(fact_check, axis=1)
output_df = pd.concat([output_df, fact_df], axis=1)

output_df['final_label'] = output_df['verified_label']
output_df['final_conf']  = output_df['verified_conf']

verdict_counts = output_df['fact_verdict'].value_counts()
label_changes  = (output_df['predicted_class'] != output_df['verified_label']).sum()

print('\n=== FACT-CHECK RESULTS ===')
print(verdict_counts.to_string())
print(f'Label changes: {label_changes}')
print(f'CONFIRMED: {(output_df["fact_verdict"]=="CONFIRMED").sum()}')
print(f'LIKELY:    {(output_df["fact_verdict"]=="LIKELY").sum()}')
print(f'REJECTED:  {(output_df["fact_verdict"]=="REJECTED").sum()}')
print(f'UPGRADED:  {(output_df["fact_verdict"]=="UPGRADED").sum()}')

output_df.to_csv(f'{VIIRS}/darkmap_verified.csv', index=False)
output_df.to_json(f'{VIIRS}/dark_zones_verified.json', orient='records', indent=2)
print(f'✅ Verified CSV + JSON saved.')

from folium.plugins import HeatMap, MiniMap, Fullscreen
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt, matplotlib.gridspec as gridspec
from io import BytesIO
import base64, folium
import pandas as pd, numpy as np

output_df   = pd.read_csv(f'{VIIRS}/darkmap_verified.csv')
features_df = pd.read_csv(f'{VIIRS}/features.csv')
features_df.fillna(0, inplace=True)
output_df.fillna(0, inplace=True)

for df_fix in [output_df, features_df]:
    if 'cluster_id' not in df_fix.columns:
        df_fix.reset_index(inplace=True)
        df_fix.rename(columns={'index':'cluster_id'}, inplace=True)
output_df   = output_df.loc[:, ~output_df.columns.duplicated()]
features_df = features_df.loc[:, ~features_df.columns.duplicated()]

EXTRA = [c for c in [
    'dist_grid_km','TRI','canopy_flag','ntl_canopy_adj','built_signal_final',
    'est_population','total_cost_usd','cost_per_capita','terrain_factor',
    'priority_tier','wealth_tier','growth_rate_pct','infra_emergency',
    'shadow_electrified','SAR_ratio','LST_celsius','slope','water_risk',
    'consensus_v2','bldg_log','sar_village_flag','lst_warm_flag','google_maps'
] if c in features_df.columns]

output_df = output_df.merge(
    features_df[['cluster_id'] + EXTRA], on='cluster_id', how='left', suffixes=('','_f'))
dup = [c for c in output_df.columns if c.endswith('_f')]
output_df.drop(columns=dup, inplace=True, errors='ignore')
output_df = output_df.loc[:, ~output_df.columns.duplicated()]
output_df.fillna(0, inplace=True)

if 'google_maps' not in output_df.columns or output_df['google_maps'].eq(0).all():
    output_df['google_maps'] = output_df.apply(
        lambda r: f"https://www.google.com/maps?q={r['lat']},{r['lon']}", axis=1)

def _get(row, key, default=0):
    v = row.get(key, default)
    if hasattr(v, 'iloc'): return v.iloc[0]
    return v
def sf(row, k, d=0.0):
    try: return float(_get(row, k, d))
    except: return float(d)
def si(row, k, d=0):
    try: return int(_get(row, k, d))
    except: return int(d)
def ss(row, k, d=''):
    try: return str(_get(row, k, d))
    except: return str(d)

def agent_ntl(r):
    a = sf(r,'ntl_canopy_adj', sf(r,'ntl_radiance'))
    if a > 2.0:  return  1, 0.85, f'NTL bright {a:.3f}'
    if a > 0.05: return  1, 0.75 - (0.1 if si(r,'canopy_flag') else 0), f'NTL dim {a:.3f}'
    return (-1, 0.70, f'NTL absent') if sf(r,'ntl_radiance') < 0.02 else (0, 0.50, 'NTL ambiguous')

def agent_population(r):
    p = sf(r,'population'); e = sf(r,'est_population')
    if p > 20 or e > 50: return  1, 0.90, f'Pop {p:.0f}'
    return (-1, 0.65, 'Pop absent') if p < 1 else (0, 0.50, 'Pop low')

def agent_built(r):
    if si(r,'ghsl_bldg_agree') == 1 and sf(r,'built_signal_final') > 0.3: return 1, 0.95, 'GHSL/Bldg agree'
    if sf(r,'ghsl_built') == 0 and sf(r,'bldg_log') == 0: return -1, 0.72, 'No built surface'
    return 0, 0.50, 'Weak built signal'

def agent_dynworld(r):
    db = sf(r,'dw_built_prob'); dt = sf(r,'dw_trees_prob')
    if db > 0.4:  return  1, 0.88, f'DW built {db:.2f}'
    if dt > 0.6:  return -1, 0.80, f'DW forest {dt:.2f}'
    return 0, 0.50, 'DW ambiguous'

def agent_sar(r):
    sr = sf(r,'SAR_ratio')
    if si(r,'sar_village_flag') == 1 and sr > -8: return 1, 0.82, 'SAR urban'
    return (-1, 0.70, 'SAR low') if sr < -20 else (0, 0.50, 'SAR neutral')

def agent_thermal(r):
    lst = sf(r,'LST_celsius', 25); z = sf(r,'lst_zscore')
    if si(r,'lst_warm_flag') == 1 and z > 0.5: return 1, 0.75, f'LST warm {lst:.1f}°C'
    return (-1, 0.65, 'LST cool') if lst < 24 else (0, 0.50, 'LST neutral')

def agent_terrain(r):
    s = sf(r,'slope'); t = sf(r,'TRI')
    if si(r,'terrain_village_ok', 1) == 1 and s < 3 and t < 15: return 1, 0.78, 'Flat'
    return (-1, 0.85, 'Hostile terrain') if (s > 15 or t > 40) else (0, 0.55, 'Moderate')

def agent_water(r):
    risk = si(r,'water_risk'); occ = sf(r,'jrc_water_occ')
    if risk >= 2 or occ > 40: return -1, 0.88, 'Water risk'
    return (1, 0.60, 'Water-safe') if risk == 0 else (0, 0.55, 'Moderate')
def agent_temporal(r):
    gr = sf(r,'growth_rate_pct'); ie = si(r,'infra_emergency')
    if ie == 1: return 1, 0.88, f'EMERGENCY {gr:.1f}%'
    return (1, 0.72, 'Growth') if gr > 10 else (0, 0.50, 'Stable')

def agent_grid(r):
    d = sf(r,'dist_grid_km', 10)
    if d < 5:  return  1, 0.80, 'Grid near'
    if d > 40: return -1, 0.60, 'Remote'
    return 0, 0.55, 'Medium dist'

AGENTS = [
    ('NTL', agent_ntl), ('Population', agent_population), ('Built', agent_built),
    ('DynWorld', agent_dynworld), ('SAR', agent_sar), ('Thermal', agent_thermal),
    ('Terrain', agent_terrain), ('Water', agent_water), ('Temporal', agent_temporal),
    ('Grid', agent_grid)
]

def committee_decision(row):
    vf = va = tc = 0.0
    reports, veto, veto_r = [], False, ''
    for name, fn in AGENTS:
        try: vote, conf, reason = fn(row)
        except: vote, conf, reason = 0, 0.5, 'Error'
        reports.append(f'{name}:{vote:+d}({conf:.2f})')
        if vote == +1: vf += conf
        elif vote == -1:
            va += conf
            if name in ('Terrain', 'Water') and conf > 0.80:
                veto, veto_r = True, f'{name} VETO ({reason})'
        tc += conf

    mc   = tc / len(AGENTS)
    tv   = vf + va
    vr   = vf / max(0.01, tv)
    ntl  = sf(row, 'ntl_radiance')

    if veto and vf < va * 3:
        lab, ver, cc = 'non_village', 'VETO_REJECTED', min(0.95, 0.5 + va * 0.04)
    elif vr >= 0.70 and vf >= 3.0:
        lab = 'electrified_village' if ntl >= 2.0 else 'unelectrified_village'
        ver, cc = 'COMMITTEE_CONFIRMED', min(0.97, vr * mc * 1.1)
    elif vr >= 0.55 and vf >= 2.0:
        lab = 'electrified_village' if ntl >= 2.0 else 'unelectrified_village'
        ver, cc = 'COMMITTEE_LIKELY', min(0.85, vr * mc)
    elif vr <= 0.35:
        lab, ver, cc = 'non_village', 'COMMITTEE_REJECTED', min(0.90, (1-vr) * mc)
    else:
        lab = ss(row, 'final_label', 'non_village')
        ver, cc = 'COMMITTEE_UNCERTAIN', min(0.70, mc * 0.85)

    return pd.Series({
        'committee_label':   lab,    'committee_conf': round(cc, 3),
        'committee_verdict': ver,    'votes_for': round(vf, 2),
        'votes_against':     round(va, 2), 'vote_ratio': round(vr, 3),
        'veto_fired':        int(veto), 'veto_reason': veto_r,
        'agent_reports':     ' | '.join(reports)
    })

print('Running 10-Agent Committee...')
comm_df   = output_df.apply(committee_decision, axis=1)
output_df = pd.concat([output_df, comm_df], axis=1)

output_df['plot_label'] = np.where(
    output_df['committee_verdict'].isin(['COMMITTEE_CONFIRMED','COMMITTEE_LIKELY']),
    output_df['committee_label'],
    output_df['final_label']
)
output_df['plot_conf'] = np.where(
    output_df['committee_verdict'].isin(['COMMITTEE_CONFIRMED','COMMITTEE_LIKELY']),
    output_df['committee_conf'],
    output_df['final_conf']
)

n_unelec = (output_df['plot_label'] == 'unelectrified_village').sum()
n_elec   = (output_df['plot_label'] == 'electrified_village').sum()
n_non    = (output_df['plot_label'] == 'non_village').sum()
n_conf   = (output_df['fact_verdict'] == 'CONFIRMED').sum()
n_rej    = (output_df['fact_verdict'] == 'REJECTED').sum()
n_total  = len(output_df)
mean_c   = output_df['plot_conf'].mean()

COLOR = {
    'unelectrified_village': '#FF3B3B',
    'electrified_village':   '#3BFF8A',
    'non_village':           '#3B8AFF'
}
VRING = {
    'CONFIRMED': '#FFD700', 'LIKELY': '#AAAAAA', 'UNCERTAIN': '#FF6600',
    'REJECTED':  '#440000', 'UPGRADED': '#00FFFF',
    'COMMITTEE_CONFIRMED': '#FFD700', 'COMMITTEE_LIKELY': '#AAAAAA',
    'COMMITTEE_UNCERTAIN': '#FF6600', 'VETO_REJECTED': '#FF00FF'
}

map_lat = (LAT_MIN + LAT_MAX) / 2
map_lon = (LON_MIN + LON_MAX) / 2

m = folium.Map(location=[map_lat, map_lon], zoom_start=10, tiles=None, prefer_canvas=True)
folium.TileLayer(tiles=tile_url, attr='GEE/Sentinel-2',
                 name='Sentinel-2 Satellite', overlay=False, control=True).add_to(m)
folium.TileLayer('CartoDB dark_matter', name='Dark Map',   overlay=False, control=True).add_to(m)
folium.TileLayer('OpenStreetMap',       name='Street Map', overlay=False, control=True).add_to(m)

heat_data = [[float(r['lat']), float(r['lon']),
              min(sf(r, 'ntl_radiance') / 4.0, 1.0)]
             for _, r in output_df.iterrows() if sf(r,'ntl_radiance') > 0.005]
if heat_data:
    HeatMap(heat_data, name='NTL Heatmap', show=False, min_opacity=0.25,
            radius=20, blur=14,
            gradient={0.0:'#000033',0.3:'#0000FF',0.6:'#FF6600',1.0:'#FFFF00'}).add_to(m)

conf_grp  = folium.FeatureGroup(name='CONFIRMED',  show=True)
like_grp  = folium.FeatureGroup(name='LIKELY',     show=True)
unc_grp   = folium.FeatureGroup(name='UNCERTAIN',  show=False)
rej_grp   = folium.FeatureGroup(name='REJECTED',   show=False)
up_grp    = folium.FeatureGroup(name='UPGRADED',   show=True)
unelec_g  = folium.FeatureGroup(name='Unelectrified', show=True)
elec_g    = folium.FeatureGroup(name='Electrified',   show=True)
non_g     = folium.FeatureGroup(name='Non-Village',   show=True)
emerg_g   = folium.FeatureGroup(name='Infra Emergency', show=True)
shadow_g  = folium.FeatureGroup(name='Shadow-Electrified', show=True)

VGRP = {'CONFIRMED':conf_grp,'LIKELY':like_grp,'UNCERTAIN':unc_grp,
        'REJECTED':rej_grp,'UPGRADED':up_grp,
        'COMMITTEE_CONFIRMED':conf_grp,'COMMITTEE_LIKELY':like_grp,
        'COMMITTEE_UNCERTAIN':unc_grp,'VETO_REJECTED':rej_grp}
LGRP = {'unelectrified_village':unelec_g,'electrified_village':elec_g,'non_village':non_g}

for _, row in output_df.iterrows():
    final   = ss(row, 'plot_label',     'non_village')
    verdict = ss(row, 'committee_verdict', ss(row, 'fact_verdict', 'UNCERTAIN'))
    color   = COLOR.get(final, '#FFFFFF')
    vcolor  = VRING.get(verdict, '#888888')
    conf    = sf(row, 'plot_conf', 0.5)
    cv2     = si(row, 'consensus_v2')
    radius  = max(6, min(22, 6 + cv2 * 2))
    label_t = final.replace('_', ' ').title()
    vv      = si(row, 'votes_village');   vnv = si(row, 'votes_non_village')
    vtot    = vv + vnv
    cc      = '#3BFF8A' if conf > 0.85 else '#FFAA33' if conf > 0.65 else '#FF3B3B'
    vc      = {'CONFIRMED':'#FFD700','LIKELY':'#aaa','UNCERTAIN':'#FF6600',
               'REJECTED':'#ff4444','UPGRADED':'#00ffff',
               'COMMITTEE_CONFIRMED':'#FFD700','COMMITTEE_LIKELY':'#aaa'}.get(verdict,'#888')
    evid    = ss(row, 'evidence_str')
    warn    = ss(row, 'warning_str')
    popup_html = f

    mk = folium.CircleMarker(
        location=[float(row['lat']), float(row['lon'])],
        radius=radius, color=color, fill=True,
        fill_color=color, fill_opacity=max(0.4, conf), weight=2,
        popup=folium.Popup(popup_html, max_width=290),
        tooltip=f"{label_t} | {verdict} | {conf*100:.0f}% | cv2={cv2}"
    )
    mk.add_to(VGRP.get(verdict, unc_grp))
    folium.CircleMarker(
        location=[float(row['lat']), float(row['lon'])],
        radius=radius, color=color, fill=True, fill_color=color,
        fill_opacity=max(0.4, conf), weight=2,
        popup=folium.Popup(popup_html, max_width=290),
        tooltip=f"{label_t} | {conf*100:.0f}%"
    ).add_to(LGRP.get(final, non_g))

    folium.CircleMarker(
        location=[float(row['lat']), float(row['lon'])],
        radius=radius + 5, color=vcolor, fill=False, weight=1.5, opacity=0.65
    ).add_to(VGRP.get(verdict, unc_grp))

    if ss(row, 'priority_tier') == 'TIER_1_HIGH_ROI':
        folium.CircleMarker([float(row['lat']), float(row['lon'])],
                            radius=16, color='#00FF88', weight=1, dashArray='4 4'
                            ).add_to(conf_grp)
    if si(row, 'infra_emergency') == 1:
        folium.CircleMarker([float(row['lat']), float(row['lon'])],
                            radius=13, color='#FF0000', weight=2).add_to(emerg_g)
    if si(row, 'shadow_electrified') == 1:
        folium.CircleMarker([float(row['lat']), float(row['lon'])],
                            radius=13, color='#00FFFF', weight=2).add_to(shadow_g)

for g in [conf_grp, like_grp, up_grp, unc_grp, rej_grp,
          unelec_g, elec_g, non_g, emerg_g, shadow_g]:
    g.add_to(m)
fig = plt.figure(figsize=(16, 4), facecolor='#080808')
gs  = gridspec.GridSpec(1, 4, figure=fig, wspace=0.4)

def dax(ax):
    ax.set_facecolor('#0f0f0f')
    for s in ax.spines.values(): s.set_edgecolor('#222')
    ax.tick_params(colors='#555', labelsize=7)
    return ax

vc_vals = output_df.get('fact_verdict',
                         output_df.get('committee_verdict',
                                        pd.Series(['UNCERTAIN']*len(output_df))))
vcounts = vc_vals.value_counts().reindex(
    ['CONFIRMED','LIKELY','UNCERTAIN','REJECTED','UPGRADED']).fillna(0)

ax1 = dax(fig.add_subplot(gs[0]))
ax1.bar(range(5), vcounts.values, color=['#FFD700','#aaa','#FF6600','#ff4444','#00ffff'],
        alpha=0.85, edgecolor='#080808')
ax1.set_xticks(range(5))
ax1.set_xticklabels(['CONF','LIKE','UNC','REJ','UP'], fontsize=6.5, color='#aaa')
ax1.set_title('Verdicts', color='#888', fontsize=9)
for i, v in enumerate(vcounts.values):
    if v > 0: ax1.text(i, v+0.1, str(int(v)), ha='center', color='#ccc', fontsize=7)

ax2 = dax(fig.add_subplot(gs[1]))
sizes = [max(0,n_unelec), max(0,n_elec), max(0,n_non)]
if sum(sizes) > 0:
    ax2.pie(sizes, labels=['Unelec.','Elec.','Non-V.'],
            colors=['#FF3B3B','#3BFF8A','#3B8AFF'],
            autopct='%1.0f%%', startangle=90,
            textprops={'color':'#999','fontsize':7},
            wedgeprops={'linewidth':0.5,'edgecolor':'#080808','width':0.5})
ax2.set_title('Distribution', color='#888', fontsize=9)

ax3 = dax(fig.add_subplot(gs[2]))
ax3.scatter(output_df.get('votes_village', 0),
            output_df['plot_conf'],
            c=[COLOR.get(l, '#888') for l in output_df['plot_label']],
            alpha=0.8, s=40, edgecolors='#333', linewidth=0.4)
ax3.axhline(y=0.8, color='#FFD700', linestyle='--', linewidth=1, alpha=0.6)
ax3.set_xlabel('Village Votes', color='#666', fontsize=7)
ax3.set_ylabel('Confidence', color='#666', fontsize=7)
ax3.set_title('Votes vs Confidence', color='#888', fontsize=9)

ax4 = dax(fig.add_subplot(gs[3]))
cv2_s = output_df.get('consensus_v2', pd.Series([0]*len(output_df)))
for cls, clr in COLOR.items():
    sub = cv2_s[output_df['plot_label'] == cls]
    if len(sub) > 0:
        ax4.hist(sub, bins=range(0,10), alpha=0.75, color=clr,
                 edgecolor='#080808', linewidth=0.4,
                 label=cls.split('_')[0].title())
ax4.set_xlabel('Consensus (0-8)', color='#666', fontsize=7)
ax4.set_title('Consensus by Class', color='#888', fontsize=9)
ax4.legend(fontsize=6, labelcolor='#aaa', facecolor='#111', edgecolor='#333')

buf = BytesIO()
plt.savefig(buf, format='png', dpi=120, bbox_inches='tight', facecolor='#080808')
plt.close()
buf.seek(0)
chart_b64 = base64.b64encode(buf.read()).decode()
stats_html = (f'<div id="dk-stats" style="position:fixed;bottom:20px;right:20px;z-index:1000;'
              f'background:rgba(8,8,8,0.96);padding:10px;border-radius:12px;border:1px solid #222;">'
              f'<span onclick="document.getElementById(\'dk-stats\').style.display=\'none\'" '
              f'style="color:#444;cursor:pointer;font-size:10px;font-family:monospace;'
              f'float:right">✕</span>'
              f'<img src="data:image/png;base64,{chart_b64}" '
              f'style="width:530px;border-radius:6px;display:block;clear:both"></div>')
m.get_root().html.add_child(folium.Element(stats_html))

title_html = (f'<div style="position:fixed;top:10px;left:54px;z-index:1000;'
              f'background:rgba(8,8,8,0.96);color:white;padding:13px 18px;border-radius:10px;'
              f'font-family:\'Courier New\',monospace;border:1px solid #1a1a1a;">'
              f'🌑 <span style="font-size:17px;font-weight:bold;letter-spacing:3px">DARKMAP</span>'
              f'<span style="font-size:9px;color:#333;margin-left:8px">v4.0 · VERIFIED</span><br>'
              f'<span style="font-size:9px;color:#444">'
              f'{TARGET_PROVINCE} · VIIRS·S1·S2·GHSL·WorldCover·JRC·OpenBuildings</span>'
              f'<div style="margin-top:8px;font-size:12px;display:flex;gap:14px">'
              f'<span style="color:#FF3B3B">● {n_unelec} Unelectrified</span>'
              f'<span style="color:#3BFF8A">● {n_elec} Electrified</span>'
              f'<span style="color:#3B8AFF">● {n_non} Non-Village</span></div>'
              f'<div style="margin-top:4px;font-size:9px;color:#333;display:flex;gap:10px">'
              f'<span style="color:#FFD700">✓ {n_conf} Confirmed</span>'
              f'<span style="color:#ff4444">✗ {n_rej} Rejected</span>'
              f'<span>Conf {mean_c:.0%}</span></div></div>')
m.get_root().html.add_child(folium.Element(title_html))

legend_html = (f'<div style="position:fixed;top:10px;right:10px;z-index:1000;'
               f'background:rgba(8,8,8,0.96);color:#bbb;padding:12px 15px;border-radius:10px;'
               f'font-family:\'Courier New\',monospace;font-size:10.5px;border:1px solid #1a1a1a;">'
               f'<b style="color:#ddd">LEGEND</b><br><br>'
               f'<span style="color:#FF3B3B">●</span> Unelectrified Village<br>'
               f'<span style="color:#3BFF8A">●</span> Electrified Village<br>'
               f'<span style="color:#3B8AFF">●</span> Non-Village<br><br>'
               f'<b style="color:#555;font-size:9px">VERDICT RINGS</b><br>'
               f'<span style="color:#FFD700">◯</span> CONFIRMED<br>'
               f'<span style="color:#aaa">◯</span> LIKELY<br>'
               f'<span style="color:#FF6600">◯</span> UNCERTAIN<br>'
               f'<span style="color:#ff4444">◯</span> REJECTED<br>'
               f'<span style="color:#00ffff">◯</span> UPGRADED<br><br>'
               f'<div style="color:#333;font-size:8px">'
               f'Radius = consensus (0-8)<br>Opacity = confidence<br><br>'
               f'Sources: VIIRS · S2 · GHSL<br>WorldCover · OpenBuildings<br>'
               f'SAR · Landsat LST · OSM</div></div>')
m.get_root().html.add_child(folium.Element(legend_html))

MiniMap(toggle_display=True, tile_layer='CartoDB dark_matter', position='bottomleft').add_to(m)
Fullscreen(position='topleft').add_to(m)
folium.LayerControl(collapsed=False, position='bottomright').add_to(m)

verified_path = f'{VIIRS}/darkmap_verified_final.html'
m.save(verified_path)

import json

output_df = output_df.loc[:, ~output_df.columns.duplicated()]

for col in ['consensus_v2', 'votes_village', 'votes_non_village', 'plot_conf']:
    if col not in output_df.columns:
        output_df[col] = 0
for col in ['fact_verdict', 'plot_label', 'evidence_str', 'warning_str']:
    if col not in output_df.columns:
        output_df[col] = ''

zones_json = output_df.to_dict(orient='records')
json_path  = f'{DRIVE_BASE}/dark_zones.json'
with open(json_path, 'w') as f:
    json.dump(zones_json, f, indent=2, default=str)

print(f'\n✅ DARKMAP COMPLETE')
print(f'   Verified map:    {verified_path}')
print(f'   Dark zones JSON: {json_path}')
print(f'   Unelectrified: {n_unelec}  Electrified: {n_elec}  Non-village: {n_non}')
print(f'   Confirmed: {n_conf}  Rejected: {n_rej}  Mean conf: {mean_c:.3f}')

print('\n=== FEATURE SIGNAL CHECK ===')
for col in ['ntl_radiance', 'ntl_mean', 'population', 'ghsl_built',
            'dw_built_prob', 'built_consensus', 'wc_built']:
    if col in output_df.columns:
        print(f'  {col}: mean={output_df[col].mean():.4f}  max={output_df[col].max():.4f}')
    else:
        print(f'  {col}: MISSING')

show_cols = [c for c in ['lat', 'lon', 'plot_label', 'fact_verdict',
                          'plot_conf', 'consensus_v2', 'ntl_radiance',
                          'dw_built_prob', 'ghsl_built']
             if c in output_df.columns]
print(output_df[show_cols].to_string())
m