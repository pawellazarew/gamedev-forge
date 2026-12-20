#!/usr/bin/env python3
"""Build and optimize Sculta models for game import."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from glb import check_budget, load_glb, scene_stats

HERE = Path(__file__).resolve().parent


def executable(env, name, fallback):
    value = os.environ.get(env) or shutil.which(name) or fallback
    path = Path(value).expanduser().resolve()
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError(f'{name} not found. Set {env} to its executable.')
    return str(path)


def sculta():
    return executable('SCULTA_BIN', 'sculta', Path.home() / '.local/bin/sculta')


def blender():
    return executable('BLENDER_APP', 'blender', '/Applications/Blender.app/Contents/MacOS/Blender')


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('budget must be positive')
    return number


def options(parser, source_name):
    parser.add_argument(source_name, type=Path)
    parser.add_argument('--out', type=Path, required=True, help='New or empty artifact directory')
    parser.add_argument('--mode', choices=['static', 'rigid'], required=True, help='One static mesh or one mesh per scene root')
    parser.add_argument('--max-triangles', type=positive)
    parser.add_argument('--max-meshes', type=positive)
    parser.add_argument('--max-primitives', type=positive, help='Portable GLB material primitive budget')
    parser.add_argument('--mars-pack', action='store_true', help='Also export Mars fleet-compatible vertex PBR binary')


def check_source(doc, stats, mode, mars):
    if mode == 'rigid' and (not all(stats['roots']) or len(set(stats['roots'])) != len(stats['roots'])):
        raise ValueError('Rigid mode requires unique, nonempty scene root names')
    if mars:
        if doc.get('textures') or doc.get('images'):
            raise ValueError('Mars pack supports untextured PBR materials only')
        if any('COLOR_0' in primitive.get('attributes', {})
               for mesh in doc.get('meshes', []) for primitive in mesh['primitives']):
            raise ValueError('Mars pack requires named material colors; vertex color input is unsupported')
        for material in doc.get('materials', []):
            if material.get('alphaMode', 'OPAQUE') != 'OPAQUE' or material.get('doubleSided'):
                raise ValueError('Mars pack supports opaque, single-sided PBR materials only')
            extensions = set(material.get('extensions', {})) - {'KHR_materials_emissive_strength'}
            if extensions:
                raise ValueError(f'Mars pack does not support material extensions: {sorted(extensions)}')


def build(args):
    source = (args.source if args.command == 'build' else args.input).expanduser().resolve()
    output = args.out.expanduser().resolve()
    if not source.is_file():
        raise ValueError(f'Input file not found: {source}')
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError(f'Output directory must be new or empty: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    blender_bin = blender()
    with tempfile.TemporaryDirectory(prefix='.sculta-kit-', dir=output.parent) as temp:
        stage = Path(temp) / 'artifacts'
        stage.mkdir()
        raw = stage / 'model.raw.glb'
        if args.command == 'build':
            if source.suffix.lower() != '.sculta':
                raise ValueError('Build requires a .sculta source file')
            subprocess.run([sculta(), 'eval', '--strict', '--scene', '--out', str(raw), '--render',
                            str(stage / 'preview.png'), '--size', '768', '--view', 'quad', str(source)], check=True)
        else:
            shutil.copyfile(source, raw)
        doc = load_glb(raw)
        before = scene_stats(doc)
        check_source(doc, before, args.mode, args.mars_pack)
        check_budget(before, max_triangles=args.max_triangles)
        optimized = stage / 'model.glb'
        details_file = Path(temp) / 'details.json'
        command = [blender_bin, '-b', '--factory-startup', '--python-exit-code', '1', '--python',
                   str(HERE / 'optimize_blender.py'), '--', '--input', str(raw), '--output', str(optimized),
                   '--mode', args.mode, '--details', str(details_file)]
        if args.mars_pack:
            command.extend(['--mars', str(stage / 'model.mars.bin')])
        subprocess.run(command, check=True)
        after = scene_stats(load_glb(optimized))
        details = json.loads(details_file.read_text())
        if after['triangles'] != before['triangles']:
            raise ValueError(f'Triangle count changed during merge: {before["triangles"]} -> {after["triangles"]}')
        expected = 1 if args.mode == 'static' else len(before['roots'])
        if after['mesh_nodes'] != expected:
            raise ValueError(f'Expected {expected} optimized meshes, got {after["mesh_nodes"]}')
        if args.mode == 'rigid' and set(after['roots']) != set(before['roots']):
            raise ValueError('Rigid assembly names changed during merge')
        if args.mars_pack and (details['mars']['triangles'] != before['triangles'] or details['mars']['mesh_nodes'] != expected):
            raise ValueError('Mars pack geometry statistics do not match the model')
        check_budget(after, max_triangles=args.max_triangles, max_meshes=args.max_meshes, max_primitives=args.max_primitives)
        report = {'source': str(source), 'mode': args.mode, 'before': {**before, 'bytes': raw.stat().st_size},
                  'after': {**after, 'bytes': optimized.stat().st_size}, **details}
        (stage / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
        if output.exists():
            output.rmdir()  # Only an empty directory may be replaced.
        stage.rename(output)
    print(json.dumps(report, indent=2))
    print(f'Artifacts: {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    options(sub.add_parser('build', help='Strict Sculta evaluation, preview and optimization'), 'source')
    options(sub.add_parser('optimize', help='Optimize an existing static or rigid GLB'), 'input')
    sub.add_parser('doctor', help='Check installed tools')
    args = parser.parse_args()
    try:
        if args.command == 'doctor':
            subprocess.run([sculta(), '--version'], check=True)
            subprocess.run([blender(), '--version'], check=True)
        else:
            build(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'sculta-kit: {error}\n')


if __name__ == '__main__':
    main()
