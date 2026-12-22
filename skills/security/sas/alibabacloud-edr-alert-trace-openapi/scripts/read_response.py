#!/usr/bin/env python3
"""Decode an OpenAPI response without making network requests."""
import argparse
import collections
import json
import sys


def decode(response):
    if not isinstance(response, dict):
        raise ValueError('Response must be an object')
    if response.get('Success') is False or 'QueryResult' not in response:
        raise ValueError('OpenAPI failed or QueryResult missing: Code=%s RequestId=%s' %
                         (response.get('Code', 'unknown'), response.get('RequestId', 'unknown')))
    graph = response['QueryResult']
    if isinstance(graph, str):
        graph = json.loads(graph)
    if not isinstance(graph, dict):
        raise ValueError('QueryResult must decode to an object')
    for field in ('nodes', 'edges'):
        if not isinstance(graph.get(field), list):
            raise ValueError('QueryResult.%s must be an array' % field)
    if any(not isinstance(n, dict) or not isinstance(n.get('key'), str) for n in graph['nodes']):
        raise ValueError('Every node must have a string key')
    if any(not isinstance(e, dict) for e in graph['edges']):
        raise ValueError('Every edge must be an object')
    return graph


def summary(response, graph):
    keys = {n['key'] for n in graph['nodes']}
    missing = set()
    unknown = 0
    for edge in graph['edges']:
        for field, nested in (('source', 'from'), ('target', 'to')):
            endpoint = edge.get(nested)
            key = edge.get(field) or (endpoint.get('key') if isinstance(endpoint, dict) else None)
            if not isinstance(key, str) or not key:
                unknown += 1
            elif key not in keys:
                missing.add(key)
    return dict(requestId=response.get('RequestId'), schemaVersion=graph.get('schemaVersion'),
                nodeCount=len(graph['nodes']), edgeCount=len(graph['edges']),
                nodeTypes=dict(collections.Counter(n.get('type', 'unknown') for n in graph['nodes'])),
                duplicateNodeKeys=len(graph['nodes']) - len(keys),
                missingEndpointKeys=sorted(missing), invalidEndpointCount=unknown,
                queryCapabilities=graph.get('queryCapabilities'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', help='OpenAPI response JSON file, or - for stdin')
    parser.add_argument('--graph', action='store_true', help='Output full decoded graph instead of summary')
    args = parser.parse_args()
    try:
        if args.file == '-':
            response = json.load(sys.stdin)
        else:
            with open(args.file, encoding='utf-8') as handle:
                response = json.load(handle)
        graph = decode(response)
        print(json.dumps(graph if args.graph else summary(response, graph), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        print('Cannot read graph: %s' % error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
