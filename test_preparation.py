import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rebuild_axilite", ROOT / "rebuild_axilite.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PreparationTests(unittest.TestCase):
    def test_address_report_uses_standard_tcl(self):
        source = (ROOT / "rebuild_vivado.tcl").read_text(encoding="utf-8")
        self.assertNotIn("redirect ", source)
        self.assertIn("set address_report [open", source)
        self.assertIn("puts $address_report", source)
        self.assertIn("close $address_report", source)

    def test_documented_wrapper_and_wait_commands(self):
        source = (ROOT / "rebuild_vivado.tcl").read_text(encoding="utf-8")
        self.assertIn("make_wrapper -top -import -force $bd", source)
        self.assertIn("wait_on_runs synth_1", source)
        self.assertIn("wait_on_runs impl_1", source)

    def test_module_refresh_uses_ip_objects_and_reopens_clone(self):
        source = (ROOT / "rebuild_vivado.tcl").read_text(encoding="utf-8")
        self.assertIn("get_ips -quiet *cnn_axis_adapter*", source)
        self.assertIn("update_module_reference -verbose $adapter_ips", source)
        self.assertNotIn("update_module_reference [get_bd_cells", source)
        self.assertIn("open_project [file join $new_dir cnn_pynq_axilite.xpr]", source)

    def test_resume_skips_hls_and_preserves_failed_clone(self):
        home = ROOT / "mock-home"
        work = (home / "SEGO-Linux/projets/cnn_pynq_axilite_test").resolve()
        original_xpr = (home / "SEGO-Linux/cnn_pynq/cnn_pynq.xpr").resolve()
        manifest = {"work": str(work), "original_project": str(original_xpr), "status": "failed"}
        real_read_text = Path.read_text
        def fake_read(path, *args, **kwargs):
            if path.name == "etat_reconstruction.json":
                return json.dumps(manifest)
            if path.name == "component.xml":
                return '<busInterface name="s_axi_control"/>'
            return real_read_text(path, *args, **kwargs)
        with patch.object(module.sys, "platform", "linux"), patch.object(Path, "home", return_value=home), \
             patch.object(Path, "is_file", return_value=True), patch.object(Path, "read_text", fake_read), \
             patch.object(Path, "write_text"), patch.object(module.shutil, "which", return_value="mock-tool"), \
             patch.object(module.shutil, "copy2"), \
             patch.object(module, "run_logged", side_effect=RuntimeError("STOP_TEST_BEFORE_VIVADO")) as runner:
            with self.assertRaisesRegex(RuntimeError, "STOP_TEST_BEFORE_VIVADO"):
                module.build(resume=work)
            self.assertEqual(runner.call_count, 1)
            self.assertEqual(runner.call_args.args[0][0], "vivado")
            self.assertIn("_reprise_", runner.call_args.args[0][-1])

    def test_vitis_schedule_uses_equals_syntax(self):
        source = (ROOT / "rebuild_axilite.py").read_text(encoding="utf-8")
        self.assertIn('"config_schedule -enable_dsp_full_reg=false"', source)
        self.assertNotIn('"config_schedule -enable_dsp_full_reg false"', source)

    def test_patch_preserves_computation(self):
        src = '''void myproject(hls::stream<input_t> &input_1, hls::stream<result_t> &layer15_out) {
#pragma HLS INTERFACE axis port=input_1
#pragma HLS INTERFACE axis port=layer15_out
#pragma HLS INTERFACE ap_ctrl_hs port=return
#pragma HLS DATAFLOW
    dense<config13>(x, y, w, b);
}
'''
        patched = module.patch_top(src)
        self.assertIn("s_axilite port=return bundle=control", patched)
        self.assertNotIn("ap_ctrl_hs port=return", patched)
        self.assertIn("#pragma HLS DATAFLOW", patched)
        self.assertIn("dense<config13>(x, y, w, b);", patched)
        self.assertEqual(patched.count("INTERFACE axis"), 2)

    def test_patch_is_idempotent(self):
        src = "void myproject(int &a) {\n#pragma HLS INTERFACE mode=s_axilite port=return bundle=old\n}\n"
        self.assertEqual(module.patch_top(module.patch_top(src)), module.patch_top(src))

    def test_unknown_top_rejected(self):
        with self.assertRaises(ValueError):
            module.patch_top("void other() {}")

    def test_metadata_requires_control_and_address(self):
        bit, hwh = ROOT / "mock.bit", ROOT / "mock.hwh"
        missing_range = ET.ElementTree(ET.fromstring('<ROOT><MODULE INSTANCE="cnn_0"><BUSINTERFACE NAME="s_axi_control"/></MODULE></ROOT>'))
        valid = ET.ElementTree(ET.fromstring('<ROOT><MODULE INSTANCE="cnn_0"><BUSINTERFACE NAME="s_axi_control"/></MODULE><MEMRANGE INSTANCE="cnn_0" BASEVALUE="0x40000000"/></ROOT>'))
        with patch.object(module.ET, "parse", return_value=missing_range):
            with self.assertRaises(RuntimeError):
                module.package_pair(bit, hwh, ROOT / "mock-result")
        with patch.object(module.ET, "parse", return_value=valid), patch.object(Path, "mkdir"), patch.object(module.shutil, "copy2") as copy:
            module.package_pair(bit, hwh, ROOT / "mock-result")
            self.assertEqual(copy.call_count, 2)
            self.assertEqual(copy.call_args_list[0].args[1].name, "system.bit")
            self.assertEqual(copy.call_args_list[1].args[1].name, "system.hwh")

    def test_all_notebook_cells_compile(self):
        for path in ROOT.glob("*.ipynb"):
            nb = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(nb["nbformat"], 4)
            for i, cell in enumerate(nb["cells"]):
                if cell["cell_type"] == "code":
                    compile(cell["source"], f"{path.name}:cell{i}", "exec")

    def test_board_wait_is_bounded_and_control_is_explicit(self):
        nb = json.loads((ROOT / "01_test_cnn_axilite.ipynb").read_text(encoding="utf-8"))
        source = "\n".join(c["source"] for c in nb["cells"])
        self.assertIn("cnn.write(0x00, 0x01)", source)
        self.assertIn("time.monotonic() > fin_limite", source)
        self.assertIn("raise TimeoutError", source)
        self.assertLess(source.index("dma.recvchannel.transfer(sortie)"), source.index("dma.sendchannel.transfer(entree)"))


if __name__ == "__main__":
    unittest.main()
