import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
from glb import check_budget, load_glb, scene_stats
from sculta_kit import blender, check_source, sculta


def example_doc():
    return {'scenes': [{'nodes': [0, 1]}], 'nodes': [{'name': 'left', 'mesh': 0}, {'name': 'right', 'mesh': 0}],
            'meshes': [{'primitives': [{'indices': 0}]}], 'accessors': [{'count': 12}]}


def tools_available():
    try:
        sculta()
        blender()
        return True
    except ValueError:
        return False


class StatsTests(unittest.TestCase):
    def test_counts_instances_and_budget(self):
        stats = scene_stats(example_doc())
        self.assertEqual((stats['mesh_nodes'], stats['primitives'], stats['triangles']), (2, 2, 8))
        with self.assertRaisesRegex(ValueError, 'triangles.*budget'):
            check_budget(stats, max_triangles=7)
        with self.assertRaisesRegex(ValueError, 'primitives.*budget'):
            check_budget(stats, max_primitives=1)

    def test_animated_and_cyclic_input_rejected(self):
        doc = example_doc()
        doc['animations'] = [{}]
        with self.assertRaisesRegex(ValueError, 'rigid'):
            scene_stats(doc)
        doc = example_doc()
        doc['nodes'][0]['children'] = [0]
        with self.assertRaisesRegex(ValueError, 'cyclic'):
            scene_stats(doc)

    def test_mars_vertex_colors_rejected(self):
        doc = example_doc()
        doc['meshes'][0]['primitives'][0]['attributes'] = {'COLOR_0': 1}
        with self.assertRaisesRegex(ValueError, 'vertex color'):
            check_source(doc, scene_stats(doc), 'rigid', True)

    def test_header_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'bad.glb'
            p.write_bytes(b'glTF')
            with self.assertRaisesRegex(ValueError, 'Truncated'):
                load_glb(p)


@unittest.skipUnless(tools_available(), 'Sculta and Blender are required for integration tests')
class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = KIT / 'tests/rigid.sculta'

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, *args, success=True):
        run = subprocess.run([sys.executable, str(KIT / 'sculta_kit.py'), *map(str, args)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode == 0, success, run.stdout + run.stderr)
        return run

    def test_rigid_and_mars(self):
        out = self.root / 'rigid'
        self.invoke('build', self.source, '--out', out, '--mode', 'rigid', '--max-meshes', '3', '--mars-pack')
        report = json.loads((out / 'report.json').read_text())
        self.assertGreater(report['before']['mesh_nodes'], 3)
        self.assertEqual(report['after']['mesh_nodes'], 3)
        self.assertEqual(report['after']['triangles'], report['before']['triangles'])
        self.assertEqual(report['after']['roots'], ['Chassis', 'Wheel_L', 'Wheel_R'])
        glb = load_glb(out / 'model.glb')
        root_nodes = {glb['nodes'][i]['name']: glb['nodes'][i] for i in glb['scenes'][0]['nodes']}
        for name, x in [('Wheel_L', -.65), ('Wheel_R', .65)]:
            self.assertAlmostEqual(report['pivots_gltf_y_up'][name][0], x, places=5)
            self.assertAlmostEqual(report['pivots_gltf_y_up'][name][1], .3, places=5)
            self.assertAlmostEqual(root_nodes[name]['translation'][0], x, places=5)
            self.assertAlmostEqual(root_nodes[name]['translation'][1], .3, places=5)
        pack = zlib.decompress((out / 'model.mars.bin').read_bytes())
        size = struct.unpack_from('<H', pack)[0]
        _, parts = json.loads(pack[2:2 + size])
        self.assertEqual(len(parts), 3)
        self.assertEqual(sum(v[1] // 3 for v in parts.values()), report['after']['triangles'])
        self.assertTrue((out / 'preview.png').is_file())

    def test_static_and_budget_failure(self):
        out = self.root / 'static'
        self.invoke('build', self.source, '--out', out, '--mode', 'static', '--max-meshes', '1')
        self.assertEqual(scene_stats(load_glb(out / 'model.glb'))['mesh_nodes'], 1)
        rejected = self.root / 'rejected'
        self.invoke('optimize', out / 'model.raw.glb', '--out', rejected, '--mode', 'rigid', '--max-meshes', '1', success=False)
        self.assertFalse(rejected.exists())
        self.invoke('build', self.source, '--out', out, '--mode', 'static', success=False)
        self.assertTrue((out / 'model.glb').is_file())


if __name__ == '__main__':
    unittest.main()
