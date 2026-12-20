"""Merge rigid assemblies in a GLB with Blender. Called by sculta_kit.py."""
import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


def game_coords(v):
    return (v.x, v.z, -v.y)


def srgb(c):
    return round(255 * max(0, min(1, 12.92 * c if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055)))


def bounds(objects):
    points = [obj.matrix_world @ vertex.co for obj in objects for vertex in obj.data.vertices]
    return tuple(min(p[i] for p in points) for i in range(3)) + tuple(max(p[i] for p in points) for i in range(3))


def rigid_groups(mode):
    objects = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
    if not objects:
        raise ValueError('No mesh objects in model')
    if mode == 'static':
        return {'Model': (Matrix.Identity(4), objects)}
    groups = {}
    for obj in objects:
        root = obj
        while root.parent:
            root = root.parent
        if root.name not in groups:
            groups[root.name] = (root.matrix_world.copy(), [])
        groups[root.name][1].append(obj)
    return groups


def pack_mars(groups, output):
    """Use Mars First Rain's fleet.bin layout. One indexed draw per rigid group."""
    palette, material_ids, headers = [], {}, {}
    chunks = bytearray()
    approximated_emission = []

    def material_index(material):
        if material is None or not material.use_nodes:
            raise ValueError('Mars requires a PBR material for every triangle')
        if material.name not in material_ids:
            shader = next((node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
            if shader is None:
                raise ValueError(f'{material.name}: missing Principled BSDF')
            color = shader.inputs['Base Color'].default_value[:3]
            emission = shader.inputs['Emission Color'].default_value[:3]
            strength = shader.inputs['Emission Strength'].default_value
            # The game's shader uses the base color for emission.
            light = max(emission) * strength / max(max(color), .001)
            if light and max(abs(e * strength - c * light) for e, c in zip(emission, color)) > .03:
                approximated_emission.append(material.name)
            rgb = tuple(srgb(c) for c in color)
            index = len(palette)
            if index >= 256:
                raise ValueError('Mars palette exceeds 256 materials')
            palette.append([(rgb[0] << 16) | (rgb[1] << 8) | rgb[2], shader.inputs['Roughness'].default_value,
                            shader.inputs['Metallic'].default_value, light])
            material_ids[material.name] = index
        return material_ids[material.name]

    for name, (transform, objects) in groups.items():
        pivot = transform.translation
        rows, indices, lookup = bytearray(), [], {}
        for obj in objects:
            mesh = obj.data
            mesh.calc_loop_triangles()
            matrix = obj.matrix_world
            normal_matrix = matrix.to_3x3().inverted().transposed()
            mirrored = matrix.to_3x3().determinant() < 0
            for triangle in mesh.loop_triangles:
                if triangle.material_index >= len(obj.material_slots):
                    raise ValueError(f'{obj.name}: missing material slot')
                material = material_index(obj.material_slots[triangle.material_index].material)
                corners = list(triangle.loops)
                if mirrored:
                    corners.reverse()
                for corner in corners:
                    vertex = mesh.vertices[mesh.loops[corner].vertex_index]
                    point = matrix @ vertex.co - pivot
                    normal = (normal_matrix @ mesh.corner_normals[corner].vector).normalized()
                    coordinate = tuple(round(v * 1000) for v in game_coords(point))
                    if any(v < -32768 or v > 32767 for v in coordinate):
                        raise ValueError(f'{name}: Mars coordinates exceed int16 millimetre range')
                    key = coordinate + tuple(round(v * 127) for v in game_coords(normal)) + (material, 255)
                    if key not in lookup:
                        if len(lookup) >= 65536:
                            raise ValueError(f'{name}: Mars mesh exceeds uint16 vertex indices')
                        lookup[key] = len(lookup)
                        rows.extend(struct.pack('<hhhbbbBB', *key))
                    indices.append(lookup[key])
        for lane in range(11):
            chunks.extend(rows[lane::11])
        high = 0
        for index in indices:
            delta = high - index
            high = max(high, index + 1)
            while delta >= 128:
                chunks.append(128 + (delta & 127))
                delta >>= 7
            chunks.append(delta)
        headers[name] = [len(lookup), len(indices), game_coords(pivot)]
    header = json.dumps([palette, headers], separators=(',', ':')).encode()
    if len(header) > 65535:
        raise ValueError('Mars header exceeds uint16 length')
    output.write_bytes(zlib.compress(struct.pack('<H', len(header)) + header + chunks, 9))
    return {'mesh_nodes': len(headers), 'triangles': sum(part[1] // 3 for part in headers.values()), 'bytes': output.stat().st_size,
            'emission_approximations': approximated_emission}


def merge(groups):
    merged = []
    for name, (transform, objects) in groups.items():
        bpy.ops.object.select_all(action='DESELECT')
        anchor = bpy.data.objects.new('__assembly', bpy.data.meshes.new('__assembly'))
        bpy.context.scene.collection.objects.link(anchor)
        anchor.matrix_world = transform
        anchor.select_set(True)
        for obj in objects:
            world = obj.matrix_world.copy()
            # Imported instances can share mesh data. A join must never mutate another assembly.
            obj.data = obj.data.copy()
            obj.parent = None
            obj.matrix_world = world
            obj.select_set(True)
        bpy.context.view_layer.objects.active = anchor
        bpy.ops.object.join()
        merged.append((name, anchor))
    for obj in list(bpy.context.scene.objects):
        if obj.type != 'MESH':
            bpy.data.objects.remove(obj, do_unlink=True)
    for name, obj in merged:
        obj.name = name
        obj.data.name = name
    return [obj for _, obj in merged]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--mode', choices=['static', 'rigid'], required=True)
    parser.add_argument('--mars', type=Path)
    parser.add_argument('--details', type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(args.input))
    bpy.context.view_layer.update()
    groups = rigid_groups(args.mode)
    all_meshes = [obj for _, objects in groups.values() for obj in objects]
    before = bounds(all_meshes)
    pivots = {name: list(game_coords(transform.translation)) for name, (transform, _) in groups.items()}
    details = {'bounds_blender_z_up': before, 'pivots_gltf_y_up': pivots}
    if args.mars:
        details['mars'] = pack_mars(groups, args.mars)
    merged = merge(groups)
    bpy.context.view_layer.update()
    for obj in merged:
        planned = groups[obj.name][0]
        if any(abs(obj.matrix_world[i][j] - planned[i][j]) > 0.0001 for i in range(4) for j in range(4)):
            raise ValueError(f'Merging changed transform of {obj.name}')
    after = bounds(merged)
    if any(abs(a - b) > 0.0001 for a, b in zip(before, after)):
        raise ValueError(f'Merging changed world bounds: {before} -> {after}')
    bpy.ops.export_scene.gltf(filepath=str(args.output), export_format='GLB', export_yup=True,
                             export_materials='EXPORT', export_cameras=False, export_lights=False)
    args.details.write_text(json.dumps(details, indent=2) + '\n')


if __name__ == '__main__':
    main()
