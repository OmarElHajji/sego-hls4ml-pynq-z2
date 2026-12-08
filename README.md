# SEGO · CNN MNIST sur PYNQ-Z2

Projet d’inférence MNIST sur PYNQ-Z2 (`xc7z020clg400-1`). Le CNN est converti avec hls4ml et exporté avec Vitis HLS 2024.2. Vivado 2024.2 intègre le CNN et l’adaptateur AXI-Stream avec le DMA. La variante AXI-Lite ajoute le contrôle logiciel du démarrage du CNN.

## Fichiers disponibles

| Fichier | Contenu |
| --- | --- |
| `CNN_PYNQ_Z2_50MHz.zip` | IP HLS `xilinx.com:hls:myproject:1.0`, à 50 MHz, avec `component.xml`, RTL et contraintes. Extraire l’archive pour l’ajouter au catalogue d’IP Vivado. |
| `CNN_PYNQ_Z2_AXI_VHDL.zip` et `CNN_PYNQ_Z2_connexions_AXI.zip` | Adaptateurs VHDL et Verilog, bancs de test et Tcl de raccordement CNN/DMA. |
| `cnn_axis_adapter.vhd`, `rebuild_axilite.py`, `rebuild_vivado.tcl` | Adaptateur et scripts de reconstruction de la variante AXI-Lite. Ils exportent l’IP v1.1 avec `s_axi_control`, raccordent le bus de contrôle et génèrent les rapports Vivado. |
| `00_reconstruction_ubuntu.ipynb` et `01_test_cnn_axilite.ipynb` | Reconstruction sur Ubuntu et test de l’overlay sur la PYNQ-Z2. |
| `cnn_pynq_resource_20ns_synthese_HLS_2026-11-28.rpt` | Rapport de synthèse Vitis HLS pour une horloge cible de 20 ns. |

## Reconstruction AXI-Lite

Depuis la racine du dépôt sous Ubuntu, ouvrir le notebook `00_reconstruction_ubuntu.ipynb` ou lancer `bash lancer_reconstruction.sh`. Le lanceur utilise l’installation SEGO de Vivado et Vitis 2024.2. Il attend aussi le projet Vivado d’origine `~/SEGO-Linux/cnn_pynq/cnn_pynq.xpr` ainsi que le firmware et le modèle MNIST sous `~/hls4ml-tutorial/fdf-hls4ml-tutorial`.

Le dépôt contient les sources de préparation et l’IP v1.0. Le projet natif Vivado de la variante AXI-Lite, le paquet IP v1.1 et l’éventuelle paire de fichiers `.bit` et `.hwh` restent à récupérer depuis Ubuntu-SEGO. Le test sur carte requiert une paire `.bit` et `.hwh` issue de la même construction.

La bibliothèque [hls4ml](https://github.com/fastmachinelearning/hls4ml) est une dépendance du projet.
