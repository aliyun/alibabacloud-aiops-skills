#!/usr/bin/env python3
"""Exact IP-set arithmetic only. Does NOT decide whether a WAF rule is effective."""
import argparse
import ipaddress
import json
from pathlib import Path
import sys

MAX_INPUT_BYTES = 10 * 1024 * 1024
MAX_ENTRIES = 100000


def parse_range(value):
    if not isinstance(value, str) or not value.strip() or '%' in value:
        raise ValueError('Address must be an IP, CIDR, or start-to-end IP range without a zone ID')
    value = value.strip()
    if '-' in value:
        parts = value.split('-')
        if len(parts) != 2:
            raise ValueError('Invalid IP range format')
        start, end = (ipaddress.ip_address(p.strip()) for p in parts)
        if start.version != end.version or int(start) > int(end):
            raise ValueError('IP range endpoints must share an address family, with the start not greater than the end')
        return start.version, int(start), int(end), f'{start}-{end}', False
    network = ipaddress.ip_network(value, strict=False)
    normalized = str(network) if '/' in value else str(network.network_address)
    host_bits = '/' in value and ipaddress.ip_address(value.split('/')[0]) != network.network_address
    return network.version, int(network.network_address), int(network.broadcast_address), normalized, host_bits


def merge(ranges):
    result = []
    for lo, hi in sorted(ranges):
        if result and lo <= result[-1][1] + 1:
            result[-1] = (result[-1][0], max(hi, result[-1][1]))
        else:
            result.append((lo, hi))
    return result


def intersect(left, right):
    result, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        lo, hi = max(left[i][0], right[j][0]), min(left[i][1], right[j][1])
        if lo <= hi:
            result.append((lo, hi))
        if left[i][1] < right[j][1]:
            i += 1
        else:
            j += 1
    return result


def complement(ranges, low, high):
    result, cursor = [], low
    for lo, hi in ranges:
        if lo > cursor:
            result.append((cursor, lo - 1))
        cursor = hi + 1
    if cursor <= high:
        result.append((cursor, high))
    return result


def analyze(query, groups, *, mode, limit=100):
    if mode not in ('all', 'any'):
        raise ValueError('Explicitly specify all (intersection) or any (union)')
    if not isinstance(groups, list) or not groups or len(groups) > 100:
        raise ValueError('groups must contain 1 to 100 IP conditions with confirmed semantics')
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 10000:
        raise ValueError('limit must be between 1 and 10000')
    version, low, high, normalized, host_bits = parse_range(query)
    warnings = ['Query CIDR contains host bits and was normalized to its network address; confirm the query scope'] if host_bits else []
    result = [(low, high)] if mode == 'all' else []
    evidence, total_entries, negative = [], 0, False
    for index, group in enumerate(groups):
        if not isinstance(group, dict) or group.get('operator') not in ('in', 'not-in'):
            raise ValueError(f'Condition {index}: operator must be in or not-in')
        values = group.get('values')
        if not isinstance(values, list):
            raise ValueError(f'Condition {index}: values must be an array; do not guess delimiters')
        total_entries += len(values)
        if total_entries > MAX_ENTRIES:
            raise ValueError('More than 100000 address entries; calculate in batches and merge without truncating input')
        ranges, overlapping = [], []
        overlap_count = 0
        for entry_index, value in enumerate(values):
            try:
                family, lo, hi, canonical, changed = parse_range(value)
            except ValueError as error:
                raise ValueError(f'Condition {index}, address entry {entry_index} is invalid; do not treat it as a non-match') from error
            if changed and 'Configuration CIDR contains host bits and was normalized' not in warnings:
                warnings.append('Configuration CIDR contains host bits and was normalized')
            if family == version and lo <= high and hi >= low:
                ranges.append((max(lo, low), min(hi, high)))
                overlap_count += 1
                if len(overlapping) < limit:
                    overlapping.append({'value': value, 'normalized': canonical})
        ranges = merge(ranges)
        if group['operator'] == 'not-in':
            negative = True
            ranges = complement(ranges, low, high)
        evidence.append({'index': index, 'operator': group['operator'],
                         'overlapping_entries': overlapping,
                         'overlapping_entry_count': overlap_count,
                         'truncated': overlap_count > limit})
        result = intersect(result, ranges) if mode == 'all' else merge(result + ranges)
    count = sum(hi - lo + 1 for lo, hi in result)
    address_type = ipaddress.IPv4Address if version == 4 else ipaddress.IPv6Address
    cidrs, cidr_count = [], 0
    for lo, hi in result:
        for network in ipaddress.summarize_address_range(address_type(lo), address_type(hi)):
            cidr_count += 1
            if len(cidrs) < limit:
                cidrs.append(str(network))
    return {'ok': True, 'interpretation': 'ip_conditions_only', 'query': query,
            'normalized_query': normalized, 'ip_version': version, 'mode': mode,
            'coverage': 'none' if count == 0 else 'full' if count == high - low + 1 else 'partial',
            'matched_count': str(count), 'query_count': str(high - low + 1),
            'matched_cidrs': cidrs, 'matched_cidr_count': cidr_count,
            'truncated': cidr_count > limit or any(e['truncated'] for e in evidence),
            'has_negative_condition': negative, 'conditions': evidence, 'warnings': warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query', required=True, help='Single IP, CIDR, or start-to-end IP range')
    parser.add_argument('--groups-file', required=True, help='JSON file containing an array of IP conditions')
    parser.add_argument('--mode', required=True, choices=['all', 'any'])
    parser.add_argument('--limit', type=int, default=100, help='Limit display only; never truncate calculation')
    args = parser.parse_args()
    try:
        with Path(args.groups_file).open('rb') as stream:
            raw = stream.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError('Input file exceeds 10 MiB; refusing to process truncated data')
        result = analyze(args.query, json.loads(raw), mode=args.mode, limit=args.limit)
    except (ValueError, OSError, UnicodeError) as error:
        print(json.dumps({'ok': False, 'error': str(error), 'coverage': 'unknown'}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
