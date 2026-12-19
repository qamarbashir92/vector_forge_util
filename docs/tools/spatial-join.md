# Spatial Join

[← User guide](../README.md) · Group: **Merge & Query**

For each feature of a **target layer**, take data from the features of a **join layer** by location. You can take their attributes, a summary of them, or the nearest features and their distance.

**Use it when** you want, for example, the district name on every well, the number of wells in every parcel, or the nearest hospital for every village.

## Steps

1. Pick the **Target layer** (it receives the data) and the **Join layer** (it gives the data).
2. Choose a **Mode** (see below) and set its options.
3. In **Join layer fields**, tick the fields to bring across.
4. Choose an output (or leave it empty for a temporary layer) and press **Join**.

## Modes

### Attributes of matching features

Copies the attributes of the join features that match the target feature.

- **Where target features:** intersect, contain, equal, touch, overlap, are within, cross. Tick one or more.
- **Join type:**
  - *One feature per match (one-to-many)*: a target feature that matches 3 join features appears 3 times.
  - *First match only (one-to-one)*: keeps one feature, with the first match.
  - *Largest overlap only (one-to-one)*: keeps the match that overlaps the most.

### Summary of matching features

One row per target feature with statistics of the matching join features, such as *count*, *sum* and *mean* (the default). Others: unique, min, max, range, median, stddev, minority, majority, q1, q3, iqr, empty, filled, min/max/mean length.

*Example:* the number of wells and the total yield per parcel.

### Nearest feature(s) and distance

Takes the **Neighbors** nearest join features (1 or more) and adds the distance to each one.

- **Max distance:** ignore join features farther than this. Leave it at *no limit* to always find a neighbour.

## Options for every mode

| Option | Meaning |
| ------ | ------- |
| Field prefix | Added in front of joined field names, for example `j_`. |
| Drop target features without a match | Leaves out target features that found nothing. |

## Tips

- Layers in different CRSs are fine: the join layer is reprojected on the fly.
- Distances are in the target layer's units. Use a projected CRS for metres.
