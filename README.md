# Exactus Technician Coverage Map

Live page: https://ss-team-exactus.github.io/coverage-map/ (password protected)

One template, one config, one build script. No framework.

## Layout
- `config.json`: title, statuses in scope, map center and zoom, `tiles` (false = inline US states basemap, true = OSM tiles)
- `src/template.html`: Leaflet page, Exactus styleguide, password lock
- `build.py`: places each "City, ST" at its ZIP centroid average, merges duplicates, encrypts the data, writes `index.html`
- `vendor/states-10m.json`: US state boundaries (us-atlas, US Census)
- `data/` (gitignored, never committed): `techs.csv` and `manual_locations.csv`

## This repo is public
Only encrypted output and code are committed. Raw technician data stays in `data/`, which is gitignored. Never commit it.

## Run
```
pip install --break-system-packages zipcodes us cryptography
MAP_PASSWORD=... python3 build.py
```
`data/techs.csv` columns: `approx_address, ir_capable, status, n`. No names, emails, phones or street addresses. The build refuses input with those fields.

The build decrypts the current `index.html`, compares technician totals, and aborts if the count moves more than 20%. Rerun with `--force` if the change is real.

## Data source
Power BI model "Technician Database" (workspace Field Operations), table "Technician Data - Power BI":
```
EVALUATE SUMMARIZECOLUMNS(
  'Technician Data - Power BI'[Approximate Address for Maps Plotting],
  'Technician Data - Power BI'[IR Capable Drone?],
  'Technician Data - Power BI'[Site Technician Status],
  TREATAS({"Active","Awaiting First Survey"}, 'Technician Data - Power BI'[Site Technician Status]),
  "n", COUNTROWS('Technician Data - Power BI'))
```
Thermal = `IR Capable Drone? = Yes`. Target source is live Dataverse (contact table, `cat_approximateaddressformapsplotting`) once connector access is restored.

## Schedule
Rebuilt every Tuesday around 12:00 Mexico City time by a Claude scheduled task.
