# SEGO — MNIST CNN on FPGA

SEGO is a **PYNQ-Z2** inference project that uses a convolutional neural network (CNN) to recognize handwritten digits. [hls4ml](https://github.com/fastmachinelearning/hls4ml) converts the Keras model to hardware, Vitis HLS synthesizes it, and Vivado integrates the CNN IP with the Zynq processing system and DMA. The target is the **Zynq-7020** (`xc7z020clg400-1`), with a **50 MHz** CNN clock.

## Architecture

```mermaid
flowchart LR
    DDR["Zynq DDR"] -->|Image| TX["AXI DMA MM2S"]
    TX --> IN["VHDL input adapter"]
    IN --> CNN["hls4ml CNN IP"]
    CNN --> OUT["VHDL output adapter"]
    OUT --> RX["AXI DMA S2MM"]
    RX -->|Scores| DDR
    PS["Zynq processor"] --> CTRL["SmartConnect AXI-Lite v1.1"]
    CTRL --> CNN
```

The DMA sends **784 32-bit words** per 28 × 28 image. The adapter passes the low 16 bits of each word to the CNN as signed fixed-point `ap_fixed<16,6>` data. It returns **10 scores** to the DMA and asserts `TLAST` on the last score.

The **v1.0 IP** is available for import into Vivado. The **v1.1** variant retains the AXI-Stream data path and adds `s_axi_control`. Software starts inference by writing `0x01` at offset `0x00` and polls the `ap_done` bit. Vivado assigns the base address, which the notebook reads from the overlay metadata.

## Repository contents

| File | Purpose |
| --- | --- |
| [50 MHz CNN IP v1.0](CNN_PYNQ_Z2_50MHz.zip) | Packaged IP with `component.xml`, RTL, and constraints. Extract the archive and add the folder containing `component.xml` to **IP Repositories** in Vivado. |
| [VHDL integration](CNN_PYNQ_Z2_AXI_VHDL.zip) · [Verilog integration](CNN_PYNQ_Z2_connexions_AXI.zip) | AXI-Stream adapters, testbenches, and Tcl scripts for wiring the CNN and DMA. |
| [VHDL adapter](cnn_axis_adapter.vhd) · [HLS rebuild](rebuild_axilite.py) · [Vivado integration](rebuild_vivado.tcl) | Source files and build scripts for the AXI-Lite variant. |
| [Rebuild notebook](00_reconstruction_ubuntu.ipynb) · [PYNQ test notebook](01_test_cnn_axilite.ipynb) | Ubuntu rebuild and on-board validation. |

## Rebuilding the AXI-Lite variant

Run the launcher in Ubuntu-SEGO with Vivado and Vitis 2024.2 and the project's QKeras Python environment. It uses the original Vivado project at `~/SEGO-Linux/cnn_pynq/cnn_pynq.xpr`, the firmware at `mnist_cnn_pynq_resource_20ns/firmware/`, and the model at `models/mnist_cnn_baseline.keras`. The last two paths are relative to `~/hls4ml-tutorial/fdf-hls4ml-tutorial/`.

Open the rebuild notebook or run this command from the repository root.

```bash
bash lancer_reconstruction.sh
```

The script exports the v1.1 IP and rebuilds the system in a dated copy of the Vivado project. A successful build produces a `deployment*/verified/` directory with `system.bit`, `system.hwh`, `manifest.json`, `mnist_reference.npz`, and the test notebook. Transfer these files together to the PYNQ-Z2 and run the notebook from that directory. It verifies file hashes, starts DMA transfers, and compares FPGA scores with Keras reference scores for ten images.

Run the 11 script and notebook preparation tests with `python -B -m unittest -v test_preparation`. The native Vivado project, original HLS firmware, and v1.1 exports remain to be recovered from Ubuntu-SEGO.

## HLS synthesis results

CNN estimates from the [November 28, 2026 Vitis HLS report](cnn_pynq_resource_20ns_synthese_HLS_2026-11-28.rpt), with a target clock period of 20 ns.

| Metric | HLS estimate |
| --- | ---: |
| Clock period | 14.224 ns |
| CNN latency | 25,384–25,526 cycles (0.508–0.511 ms) |
| LUTs | 31,683 / 53,200 (59%) |
| Flip-flops | 33,361 / 106,400 (31%) |
| DSPs | 36 / 220 (16%) |
| 18K BRAMs | 118 / 280 (42%) |

End-to-end latency on the PYNQ-Z2 remains to be measured with the test notebook.