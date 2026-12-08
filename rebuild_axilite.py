"""Run in Ubuntu-SEGO. Build an isolated AXI-Lite variant; never edit the originals."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from datetime import datetime
import xml.etree.ElementTree as ET


def patch_top(text: str) -> str:
    match = re.search(r"\bvoid\s+myproject\s*\([^)]*\)\s*\{", text, re.S)
    if not match:
        raise ValueError("Prototype myproject inattendu : aucune modification effectuee.")
    # Only the top-level return interface changes. Keep DATAFLOW and all layer pragmas.
    text = re.sub(
        r"^[ \t]*#pragma\s+HLS\s+INTERFACE\s+(?:mode=)?(?:ap_ctrl_hs|ap_ctrl_none|ap_ctrl_chain|s_axilite)\b[^\n]*\bport\s*=\s*return\b[^\n]*\n?",
        "", text, flags=re.M,
    )
    match = re.search(r"\bvoid\s+myproject\s*\([^)]*\)\s*\{", text, re.S)
    return text[:match.end()] + "\n#pragma HLS INTERFACE s_axilite port=return bundle=control\n" + text[match.end():].lstrip("\r\n")


def tcl_string(path: Path) -> str:
    value = str(path.resolve()).replace("\\", "/")
    if "{" in value or "}" in value:
        raise ValueError("Chemin avec accolades non pris en charge.")
    return "{" + value + "}"


def run_logged(command: list[str], cwd: Path, log: Path) -> None:
    print("\nExecution :", command[0], "-- journal :", log, flush=True)
    with log.open("w", encoding="utf-8") as out:
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, errors="replace")
        assert process.stdout is not None
        for line in process.stdout:
            print(line, end="", flush=True)
            out.write(line)
        code = process.wait()
    if code:
        raise RuntimeError(f"Echec (code {code}). Voir {log}. Les originaux sont conserves.")


def package_pair(bit: Path, hwh: Path, destination: Path) -> None:
    root = ET.parse(hwh).getroot()
    cnn = [m for m in root.iter("MODULE") if m.get("INSTANCE") == "cnn_0"]
    if len(cnn) != 1:
        raise RuntimeError("Le HWH ne contient pas exactement un cnn_0.")
    if not any("s_axi_control" in str(n.attrib).lower() for n in cnn[0].iter()):
        raise RuntimeError("Le HWH ne decrit pas s_axi_control pour cnn_0.")
    ranges = [n for n in root.iter() if n.tag.rsplit("}", 1)[-1] == "MEMRANGE"
              and "cnn_0" in str(n.attrib)]
    if not ranges:
        raise RuntimeError("cnn_0 existe mais aucune plage memoire n'est trouvee dans le HWH.")
    destination.mkdir(parents=True, exist_ok=True)
    for source, name in [(bit, "system.bit"), (hwh, "system.hwh")]:
        shutil.copy2(source, destination / name)


def build(resume: Path | None = None) -> Path:
    if sys.platform != "linux":
        raise RuntimeError("Ce programme doit etre lance dans Ubuntu-SEGO.")
    home = Path.home()
    tutorial = home / "hls4ml-tutorial/fdf-hls4ml-tutorial"
    source_hls = tutorial / "mnist_cnn_pynq_resource_20ns"
    original_xpr = home / "SEGO-Linux/cnn_pynq/cnn_pynq.xpr"
    for required in [source_hls / "firmware/myproject.cpp", original_xpr]:
        if not required.is_file():
            raise FileNotFoundError(required)
    for tool in (["vitis-run", "vivado"] if resume is None else ["vivado"]):
        if not shutil.which(tool):
            raise RuntimeError(f"{tool} absent du PATH. Utiliser lancer_reconstruction.sh.")

    bundle = Path(__file__).resolve().parent
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if resume is None:
        work = home / "SEGO-Linux/projets" / ("cnn_pynq_axilite_" + stamp)
        work.mkdir(parents=True, exist_ok=False)
        hls = work / "hls"
        hls.mkdir()
        shutil.copytree(source_hls / "firmware", hls / "firmware")
        for name in ["myproject_test.cpp", "tb_data"]:
            source = source_hls / name
            if source.is_dir():
                shutil.copytree(source, hls / name)
            elif source.is_file():
                shutil.copy2(source, hls / name)
        cpp = hls / "firmware/myproject.cpp"
        original = cpp.read_text()
        (hls / "myproject.cpp.avant-axilite").write_text(original)
        cpp.write_text(patch_top(original))
        (work / "logs").mkdir()
        manifest = {
            "status": "prepared", "original_project": str(original_xpr),
            "original_hls": str(source_hls), "work": str(work),
            "changed_firmware": str(cpp), "clock_ns": 20,
            "firmware_original_sha256": hashlib.sha256(original.encode()).hexdigest(),
        }
    else:
        work = resume.expanduser().resolve()
        base = (home / "SEGO-Linux/projets").resolve()
        if not work.is_relative_to(base) or not work.name.startswith("cnn_pynq_axilite_"):
            raise ValueError("La reprise exige un dossier cnn_pynq_axilite_* sous ~/SEGO-Linux/projets.")
        manifest = json.loads((work / "etat_reconstruction.json").read_text())
        if Path(manifest["original_project"]).resolve() != original_xpr.resolve():
            raise ValueError("Le manifeste ne correspond pas au projet d'origine attendu.")
        if Path(manifest["work"]).resolve() != work:
            raise ValueError("Le manifeste ne correspond pas au dossier de reprise.")
        hls = work / "hls"
        print("REPRISE : export HLS conserve; seule la partie Vivado sera relancee.", flush=True)
    shutil.copy2(bundle / "cnn_axis_adapter.vhd", work / "cnn_axis_adapter.vhd")
    shutil.copy2(bundle / "01_test_cnn_axilite.ipynb", work / "01_test_cnn_axilite.ipynb")
    manifest_path = work / "etat_reconstruction.json"
    def save(status: str) -> None:
        manifest["status"] = status
        manifest_path.write_text(json.dumps(manifest, indent=2))

    hls_tcl = "\n".join([
        "open_project myproject_prj", "set_top myproject",
        'add_files firmware/myproject.cpp -cflags "-std=c++0x"',
        'if {[file exists myproject_test.cpp]} {add_files -tb myproject_test.cpp -cflags "-std=c++0x"}',
        "add_files -tb firmware/weights",
        "if {[file exists tb_data]} {add_files -tb tb_data}",
        "open_solution solution1 -flow_target vivado",
        "set_part xc7z020clg400-1", "create_clock -period 20 -name default",
        "set_clock_uncertainty 27% default", "config_compile -name_max_length 80",
        "config_schedule -enable_dsp_full_reg=false",
        "if {[file exists myproject_test.cpp]} {csim_design}",
        "csynth_design", "export_design -format ip_catalog -version 1.1.0", "exit", "",
    ])
    if resume is None:
        (hls / "build_axilite.tcl").write_text(hls_tcl)
    try:
        if resume is None:
            save("hls_running")
            run_logged(["vitis-run", "--mode", "hls", "--tcl", "build_axilite.tcl"],
                       hls, work / "logs/hls.log")
        ip = hls / "myproject_prj/solution1/impl/ip"
        component = ip / "component.xml"
        xml = component.read_text()
        if "s_axi_control" not in xml:
            raise RuntimeError("L'export HLS ne contient pas s_axi_control.")
        save("hls_exported")

        # A resumed run clones into a fresh folder and keeps the failed Vivado copy.
        suffix = "" if resume is None else "_reprise_" + stamp
        vivado_dir = work / ("vivado" + suffix)
        deployment = work / ("deployment" + suffix)
        reports = work / ("reports" + suffix)
        manifest["vivado_project_dir"] = str(vivado_dir)
        manifest["deployment_dir"] = str(deployment)
        manifest["reports_dir"] = str(reports)
        tcl = "\n".join([
            f"set original_xpr {tcl_string(original_xpr)}",
            f"set new_dir {tcl_string(vivado_dir)}",
            f"set cnn_ip_dir {tcl_string(ip)}",
            f"set adapter_file {tcl_string(work / 'cnn_axis_adapter.vhd')}",
            f"set result_dir {tcl_string(deployment)}",
            f"set reports_dir {tcl_string(reports)}",
            (bundle / "rebuild_vivado.tcl").read_text(),
        ])
        generated_tcl = work / ("rebuild_vivado" + suffix + ".tcl")
        generated_tcl.write_text(tcl)
        save("vivado_running")
        run_logged(["vivado", "-mode", "batch", "-nojournal", "-nolog",
                    "-source", str(generated_tcl)], work,
                   work / ("logs/vivado" + suffix + ".log"))
        package_pair(deployment / "system.bit", deployment / "system.hwh", deployment / "verified")
        save("hardware_built_timing_checked")

        # Prepare a portable, board-side notebook and test data without changing training.
        shutil.copy2(bundle / "01_test_cnn_axilite.ipynb", deployment / "verified/01_test_cnn_axilite.ipynb")
        print("\nPREPARATION DES REFERENCES KERAS", flush=True)
        import numpy as np
        from tensorflow.keras.datasets import mnist
        from tensorflow.keras.models import load_model
        (_, _), (images, labels) = mnist.load_data()
        pixels = np.floor(images[:10].astype(np.float32) / 255.0 * 1024).astype(np.uint32)
        qimages = (pixels.astype(np.float32) / 1024).reshape(-1, 28, 28, 1)
        model = load_model(tutorial / "models/mnist_cnn_baseline.keras", compile=False)
        predictions = model.predict(qimages, verbose=0)
        np.savez(deployment / "verified/mnist_reference.npz", pixels=pixels.reshape(-1, 784),
                 labels=labels[:10], keras_scores=predictions)
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (deployment / "verified").iterdir() if p.is_file()}
        (deployment / "verified/manifest.json").write_text(json.dumps({
            "work": str(work), "clock_mhz": 50, "files_sha256": hashes,
            "control": "cnn_0/s_axi_control", "note": "Hardware execution not yet tested on PYNQ."
        }, indent=2))
        archive = shutil.make_archive(str(work / ("CNN_AXILITE_PYNQ" + suffix)), "zip", deployment / "verified")
        save("ready_for_board_test")
        print(f"\nTERMINE : {archive}\nNotebook : {deployment / 'verified/01_test_cnn_axilite.ipynb'}", flush=True)
    except Exception:
        manifest["last_stage_before_failure"] = manifest["status"]
        save("failed")
        print(f"\nARRET : journaux dans {work / 'logs'}", file=sys.stderr)
        raise
    return deployment / "verified"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jupyter", action="store_true")
    parser.add_argument("--resume", type=Path, help="Reprendre un export HLS reussi sans le reconstruire.")
    args = parser.parse_args()
    result = build(resume=args.resume)
    if args.jupyter:
        server_python = Path.home() / "hls4ml-tutorial/venv_hls4ml/bin/python"
        notebook_dir = result
        os.chdir(notebook_dir)
        os.execv(str(server_python), [str(server_python), "-m", "notebook", "--no-browser",
                                    "--ip=127.0.0.1", "01_test_cnn_axilite.ipynb"])
