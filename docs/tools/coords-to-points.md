# Coords → Points

[← User guide](../README.md) · Group: **Edit**

Turn a list of coordinates into a point layer. You can paste them from an email, a report or a GPS, or load a text or CSV file. Most common formats are recognised automatically.

## Steps

1. Paste coordinates into **Coordinates**, one point per line, or press **Load file...**.
2. In **How to read them**, choose:
   - **Format**:
     - *Auto detect (degrees / DMS / UTM)*: the right choice in most cases;
     - *Geographic degrees (decimal or DMS)*;
     - *Projected X Y in chosen CRS*: also pick the **CRS (projected)**.
   - **Order**:
     - *Auto (lat, lon unless swapped)*;
     - *Latitude, Longitude / Y, X*;
     - *Longitude, Latitude / X, Y*.
3. Check the **Preview**. Lines shown in **red** can't be read and are skipped. Hover over one to see why.
4. Press **Create points**.

## Formats it understands

| Format | Example |
| ------ | ------- |
| Decimal degrees | `33.6844, 73.0479` |
| Degrees, minutes, seconds | `31°32'59"N 74°20'37"E` |
| Compact DMS | `N33 41 12.5 E73 2 45` |
| UTM with zone and band | `43S 312345 3723456` |
| Projected X Y | `312345 3723456`, using the CRS you choose |

- **Labels**: any text after the coordinates becomes the point's label, for example `33.68, 73.04 Well 7`.
- **Tables**: a file with a header row such as `name,lat,lon,type` is read by column name. The other columns become attributes. Recognised names include `lat`/`latitude`/`y`/`northing` and `lon`/`lng`/`longitude`/`x`/`easting`.
- **Swapped values**: in *Auto* order, latitude and longitude given the wrong way round are swapped back.

## Tips

- UTM band letters follow MGRS: **C–M** are south of the equator, **N–X** are north. `43S` is *north* (band S), not "south".
- The layer's CRS follows the input: WGS 84 (EPSG:4326) for degrees, the UTM zone's CRS for UTM (WGS 84 when the lines use several zones), and the chosen CRS for projected X Y.
- If some lines can't be read, VectorForge asks before it skips them.
