#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Seg Stitch

Take a GATK ModelSegments .seg file and rebuild continuous segmentation
across it:

  * any segment that still spans a centromere is split at the centromere
    boundaries (centromere_crop.py normally removes these first, this is the
    defensive fallback)
  * directly adjacent segments on a contig are stitched together at the
    midpoint of the gap between them, so there are no unsupported gaps in the
    segmentation

Segments that sit either side of a centromere are never stitched back
together; the split is kept.

Usage:
    seg_extend.py <centromere.bed> <seg>

The .seg file is rewritten in place.

Originally written by dpenaherrera (2016) for the tempe pipeline.
"""
import sys


def is_int(value):
    try:
        int(value)
        return True
    except ValueError:
        return False


def read_centromeres(path):
    centromeres = {}
    with open(path) as handle:
        for line in handle:
            line = line.rstrip('\n')
            if not line or line.startswith(('#', 'track', 'browser')):
                continue
            fields = line.split('\t')
            if len(fields) < 3 or not (is_int(fields[1]) and is_int(fields[2])):
                continue
            centromeres[fields[0]] = (int(fields[1]), int(fields[2]))
    return centromeres


def parse(path):
    """Split a seg file into '@' lines, the column header and the data rows."""
    at_lines = []
    column_names = None
    rows = []

    with open(path) as handle:
        for line in handle:
            line = line.rstrip('\n')
            if not line.strip():
                continue
            fields = line.split('\t')

            if line.startswith('@'):
                at_lines.append(fields)
                continue

            if column_names is None and len(fields) > 2 and not (
                    is_int(fields[1]) and is_int(fields[2])):
                column_names = fields
                continue

            rows.append(fields)

    return at_lines, column_names, rows


def split_centromere_crossings(rows, centromeres):
    """Split any segment that spans a whole centromere in two."""
    split_rows = []

    for fields in rows:
        contig = fields[0]
        centromere = centromeres.get(contig)

        if centromere is not None:
            cen_start, cen_stop = centromere
            start, end = int(fields[1]), int(fields[2])

            if start < cen_start and end > cen_stop:
                split_rows.append(split_row(fields, cen_start, cen_stop))
                fields = list(fields)
                fields[2] = cen_start
                split_rows.append(fields)
                continue

        split_rows.append(fields)

    return split_rows


def split_row(fields, cen_start, cen_stop):
    """Build the piece of a segment that lies after the centromere."""
    piece = list(fields)
    piece[1] = cen_stop
    return piece


def stitch(rows, centromeres):
    """Stitch adjacent segments on a contig together at their midpoint."""
    for idx in range(len(rows) - 1):
        current, following = rows[idx], rows[idx + 1]

        if current[0] != following[0]:
            continue

        centromere = centromeres.get(current[0])
        if centromere is None:
            continue

        cen_start, cen_stop = centromere

        if int(current[2]) == cen_start and int(following[1]) == cen_stop:
            # keep the centromere gap
            continue

        midpoint = round((int(current[2]) + int(following[1])) / 2)
        current[2] = midpoint
        following[1] = midpoint

    return rows


def write(path, at_lines, column_names, rows):
    with open(path, 'w') as handle:
        for fields in at_lines:
            handle.write('\t'.join(fields) + '\n')

        if column_names is not None:
            handle.write('\t'.join(column_names) + '\n')

        for fields in rows:
            handle.write('\t'.join(str(field) for field in fields) + '\n')


def main():
    if len(sys.argv) != 3:
        sys.stderr.write('Usage: seg_extend.py <centromere.bed> <seg>\n')
        return 1

    centromere_path, seg_path = sys.argv[1:3]
    centromeres = read_centromeres(centromere_path)

    if not centromeres:
        sys.stderr.write(
            'WARNING: seg_extend.py found no usable intervals in {}, '
            'no stitching performed\n'.format(centromere_path))
        return 0

    at_lines, column_names, rows = parse(seg_path)

    if not rows:
        sys.stderr.write(
            'WARNING: seg_extend.py found no segments in {}\n'.format(seg_path))
        return 0

    rows = split_centromere_crossings(rows, centromeres)
    rows = stitch(rows, centromeres)

    write(seg_path, at_lines, column_names, rows)

    sys.stderr.write(
        'seg_extend.py: stitched {} segment(s) in {}\n'.format(
            len(rows), seg_path))

    return 0


if __name__ == '__main__':
    sys.exit(main())
