# SEGO — CNN MNIST sur FPGA

SEGO est un projet d’inférence sur **PYNQ-Z2** qui utilise un réseau de neurones convolutionnel (CNN) pour reconnaître des chiffres manuscrits. Le modèle Keras est converti en matériel avec [hls4ml](https://github.com/fastmachinelearning/hls4ml) et synthétisé avec Vitis HLS. Vivado intègre l’IP CNN au système Zynq et au DMA. La cible est le **Zynq-7020** (`xc7z020clg400-1`), avec une horloge CNN de **50 MHz**.

## Architecture

```mermaid
flowchart LR
    DDR["DDR du Zynq"] -->|Image| TX["AXI DMA MM2S"]
    TX --> IN["Adaptateur VHDL — entrée"]
    IN --> CNN["IP CNN hls4ml"]
    CNN --> OUT["Adaptateur VHDL — sortie"]
    OUT --> RX["AXI DMA S2MM"]
    RX -->|Scores| DDR
    PS["Processeur Zynq"] --> CTRL["SmartConnect AXI-Lite v1.1"]
    CTRL --> CNN
```

Le DMA envoie **784 mots de 32 bits** par image de 28 × 28 pixels. L’adaptateur transmet les 16 bits de poids faible de chaque mot au CNN, au format fixe signé `ap_fixed<16,6>`. Au retour, il envoie **10 scores** au DMA et signale la fin de la trame par `TLAST` sur le dernier score.

L’IP **v1.0** est disponible à l’import dans Vivado. La variante **v1.1** conserve le chemin de données AXI-Stream et ajoute le port `s_axi_control`. Le logiciel démarre une inférence en écrivant `0x01` à l’offset `0x00` et surveille le bit `ap_done`. Vivado attribue l’adresse de base, que le notebook lit dans les métadonnées de l’overlay.

## Fichiers du dépôt

| Fichier | Utilisation |
| --- | --- |
| [IP CNN v1.0 à 50 MHz](CNN_PYNQ_Z2_50MHz.zip) | Archive IP avec `component.xml`, RTL et contraintes. Extraire l’archive et ajouter le dossier contenant `component.xml` aux **IP Repositories** de Vivado. |
| [Intégration VHDL](CNN_PYNQ_Z2_AXI_VHDL.zip) · [Intégration Verilog](CNN_PYNQ_Z2_connexions_AXI.zip) | Adaptateurs AXI-Stream, bancs de test et Tcl de raccordement CNN/DMA. |
| [Adaptateur VHDL](cnn_axis_adapter.vhd) · [Reconstruction HLS](rebuild_axilite.py) · [Intégration Vivado](rebuild_vivado.tcl) | Sources et scripts de la variante AXI-Lite. |
| [Notebook de reconstruction](00_reconstruction_ubuntu.ipynb) · [Notebook de test PYNQ](01_test_cnn_axilite.ipynb) | Reconstruction sur Ubuntu et validation sur carte. |

## Reconstruction AXI-Lite

Le lanceur s’exécute dans l’environnement Ubuntu-SEGO avec Vivado et Vitis 2024.2 et l’environnement Python QKeras du projet. Il utilise le projet d’origine `~/SEGO-Linux/cnn_pynq/cnn_pynq.xpr`, le firmware `mnist_cnn_pynq_resource_20ns/firmware/` et le modèle `models/mnist_cnn_baseline.keras`. Les deux derniers chemins sont relatifs à `~/hls4ml-tutorial/fdf-hls4ml-tutorial/`.

Depuis la racine du dépôt, ouvrir le notebook de reconstruction ou lancer cette commande.

```bash
bash lancer_reconstruction.sh
```

Le script exporte l’IP v1.1 et reconstruit le système dans une copie datée du projet Vivado. Une construction réussie produit un dossier `deployment*/verified/` avec `system.bit`, `system.hwh`, `manifest.json`, `mnist_reference.npz` et le notebook de test. Transférer ces fichiers ensemble sur la PYNQ-Z2, puis exécuter le notebook depuis le dossier du paquet. Il contrôle les empreintes des fichiers, lance les transferts DMA et compare les scores FPGA aux références Keras sur dix images.

Les 11 tests de préparation des scripts et des notebooks se lancent avec `python -B -m unittest -v test_preparation`. Le projet Vivado natif, le firmware HLS d’origine et les exports v1.1 restent à récupérer depuis Ubuntu-SEGO.

## Résultats de synthèse HLS

Estimations du CNN dans le [rapport Vitis HLS du 28 novembre 2026](cnn_pynq_resource_20ns_synthese_HLS_2026-11-28.rpt), pour une période cible de 20 ns.

| Mesure | Estimation HLS |
| --- | ---: |
| Période d’horloge | 14,224 ns |
| Latence CNN | 25 384–25 526 cycles (0,508–0,511 ms) |
| LUT | 31 683 / 53 200 (59 %) |
| Bascules (FF) | 33 361 / 106 400 (31 %) |
| DSP | 36 / 220 (16 %) |
| BRAM 18K | 118 / 280 (42 %) |

Les mesures de latence de bout en bout sur la PYNQ-Z2 restent à relever avec le notebook de test.