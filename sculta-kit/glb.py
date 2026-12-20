"""Read geometry statistics from a triangle-only glTF binary scene."""
import json
import struct
from pathlib import Path


def load_glb(path):
    data = Path(path).read_bytes()
    if len(data) < 20:
        raise ValueError('Truncated GLB')
    magic, version, length, json_length, kind = struct.unpack_from('<4sIIII', data)
    if magic != b'glTF' or version != 2 or length != len(data) or kind != 0x4e4f534a:
        raise ValueError('Invalid GLB 2.0 header')
    if 20 + json_length > len(data):
        raise ValueError('Truncated GLB JSON')
    return json.loads(data[20:20 + json_length])


def scene_stats(doc):
    if doc.get('animations') or doc.get('skins') or doc.get('cameras') or doc.get('extensions', {}).get('KHR_lights_punctual'):
        raise ValueError('Only static or rigid articulated geometry is supported')
    if len(doc.get('scenes', [])) != 1:
        raise ValueError('Exactly one glTF scene is required')
    nodes = doc.get('nodes', [])
    meshes = doc.get('meshes', [])
    accessors = doc.get('accessors', [])
    roots = doc['scenes'][doc.get('scene', 0)].get('nodes', [])
    seen = set()
    stats = {'mesh_nodes': 0, 'primitives': 0, 'triangles': 0, 'roots': []}

    def walk(index):
        if index in seen:
            raise ValueError('Duplicated or cyclic node in GLB scene')
        seen.add(index)
        node = nodes[index]
        if 'mesh' in node:
            stats['mesh_nodes'] += 1
            for primitive in meshes[node['mesh']]['primitives']:
                if primitive.get('mode', 4) != 4 or primitive.get('targets'):
                    raise ValueError('Only triangle geometry without morph targets is supported')
                count = accessors[primitive['indices'] if 'indices' in primitive else primitive['attributes']['POSITION']]['count']
                if count % 3:
                    raise ValueError('Invalid triangle index count')
                stats['primitives'] += 1
                stats['triangles'] += count // 3
        for child in node.get('children', []):
            walk(child)

    for root in roots:
        stats['roots'].append(nodes[root].get('name', ''))
        walk(root)
    if stats['triangles'] == 0:
        raise ValueError('Scene contains no triangles')
    return stats


def check_budget(stats, *, max_triangles=None, max_meshes=None, max_primitives=None):
    for key, limit in [('triangles', max_triangles), ('mesh_nodes', max_meshes), ('primitives', max_primitives)]:
        if limit is not None and stats[key] > limit:
            raise ValueError(f'{key}: {stats[key]} exceeds budget {limit}')
