#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Crop GATK ModelSegments .seg files against centromere intervals.

Usage:
    centromere_crop.py <centromere.bed> <seg_in> <seg_out>

Segments that fall entirely within a centromere are dropped. Segments that
cross a centromere boundary are clipped to that boundary and, if a segment
spans the whole centromere, split into two so that no remaining segment
contains centromeric sequence.

The clip points are placed exactly on the centromere coordinates
(``END == centromere_start`` and ``START == centromere_stop``) rather than one
base inside of them, because seg_extend.py uses those exact values to decide
it should not stitch a segment pair back together across the centromere.

The .seg file is expected to look like GATK ModelSegments output:
  * zero or more leading header lines beginning with '@'
  * exactly one column-name header line
  * data lines whose first three columns are CONTIG, START, END
Rows are written back in their original order and every column after END is
passed through untouched.
"""
import shutil
import sys

CHR_PREFIX = 'chr'


def is_int(value):
    try:
        int(value)
        return True
    except ValueError:
        return False


def read_centromeres(path):
    """Return {contig: (start, stop)} from a BED-like centromere file."""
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


def lookup(centromeres, contig):
    """Look up a contig, tolerating a chr-prefix mismatch between the inputs."""
    if contig in centromeres:
        return centromeres[contig]
    if contig.startswith(CHR_PREFIX):
        return centromeres.get(contig[len(CHR_PREFIX):])
    return centromeres.get(CHR_PREFIX + contig)


def crop(start, end, centromere):
    """Return the (start, end) pieces of a segment left after cropping."""
    cen_start, cen_stop = centromere

    # no overlap with the centromere
    if end < cen_start or start > cen_stop:
        return [(start, end)]

    # entirely inside the centromere
    if start >= cen_start and end <= cen_stop:
        return []

    # spans the whole centromere, split in two
    if start < cen_start and end > cen_stop:
        return [(start, cen_start), (cen_stop, end)]

    # crosses the centromere start
    if start < cen_start:
        return [(start, cen_start)]

    # crosses the centromere stop
    return [(cen_stop, end)]


def extend_to_centromere(rows, centromeres):
    """Grow the segments either side of a centromere out to its boundaries.

    GATK leaves a gap wherever the centromere was excluded from the interval
    list. Rather than leaving that gap for seg_extend.py to stitch closed at
    some arbitrary midpoint, the closest segment on each side is grown out to
    the centromere coordinate. seg_extend.py then recognises the pair as
    centromere-adjacent and leaves the split alone.
    """
    for contig, (cen_start, cen_stop) in centromeres.items():
        left = None
        right = None

        for idx, (row_contig, start, end, _) in enumerate(rows):
            if row_contig != contig:
                continue
            if end <= cen_start and (left is None or end > rows[left][2]):
                left = idx
            if start >= cen_stop and (right is None or start < rows[right][1]):
                right = idx

        if left is not None:
            row_contig, start, _, rest = rows[left]
            rows[left] = (row_contig, start, cen_start, rest)

        if right is not None:
            row_contig, _, end, rest = rows[right]
            rows[right] = (row_contig, cen_stop, end, rest)

    return rows


def main():
    if len(sys.argv) != 4:
        sys.stderr.write(
            'Usage: centromere_crop.py <centromere.bed> <seg_in> <seg_out>\n')
        return 1

    centromere_path, seg_in, seg_out = sys.argv[1:4]
    centromeres = read_centromeres(centromere_path)

    if not centromeres:
        sys.stderr.write(
            'WARNING: centromere_crop.py found no usable intervals in {}, '
            'copying {} through unchanged\n'.format(centromere_path, seg_in))
        shutil.copyfile(seg_in, seg_out)
        return 0

    header = []
    rows = []
    seen_header = False

    with open(seg_in) as handle:
        for line in handle:
            line = line.rstrip('\n')
            if not line.strip():
                continue

            fields = line.split('\t')

            if line.startswith('@'):
                header.append(line)
                continue

            # the column-name header is the first non-'@' line that does not
            # start with a numeric coordinate
            if not seen_header and len(fields) > 2 and not (
                    is_int(fields[1]) and is_int(fields[2])):
                header.append(line)
                seen_header = True
                continue

            seen_header = True
            rows.append(fields)

    cropped = []
    dropped = 0
    matched = 0
    unmatched = []

    for fields in rows:
        contig, start, end = fields[0], int(fields[1]), int(fields[2])
        centromere = lookup(centromeres, contig)

        if centromere is None:
            if contig not in unmatched:
                unmatched.append(contig)
            cropped.append((contig, start, end, fields[3:]))
            continue

        matched += 1
        pieces = crop(start, end, centromere)

        if not pieces:
            dropped += 1

        for piece_start, piece_end in pieces:
            cropped.append((contig, piece_start, piece_end, fields[3:]))

    cropped = extend_to_centromere(cropped, centromeres)

    with open(seg_out, 'w') as handle:
        for line in header:
            handle.write(line + '\n')
        for contig, start, end, rest in cropped:
            handle.write('\t'.join([contig, str(start), str(end)] + rest) + '\n')

    sys.stderr.write(
        'centromere_crop.py: {} segment(s) in, {} dropped as centromeric, '
        '{} written to {}\n'.format(len(rows), dropped, len(cropped), seg_out))

    if rows and matched == 0:
        sys.stderr.write(
            'WARNING: centromere_crop.py matched none of the contigs in {} '
            'against {}, no segments were cropped '
            '(seg contigs: {})\n'.format(
                seg_in, centromere_path,
                ','.join(unmatched[:5]) or 'none'))

    return 0


if __name__ == '__main__':
    sys.exit(main())
