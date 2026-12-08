"""Generate ordinary ipynb JSON; no notebook dependency required."""
import json
from pathlib import Path
from inspect import cleandoc

ROOT = Path(__file__).resolve().parent


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": cleandoc(text).strip() + "\n"}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None,
            "outputs": [], "source": cleandoc(text).strip() + "\n"}


def write(name, cells, kernel, display):
    notebook = {"nbformat": 4, "nbformat_minor": 5, "cells": cells,
                "metadata": {"kernelspec": {"name": kernel, "display_name": display, "language": "python"},
                             "language_info": {"name": "python"}}}
    for i, cell in enumerate(cells):
        cell["id"] = f"cnn-axil-{i:03d}"
    (ROOT / name).write_text(json.dumps(notebook, ensure_ascii=False, indent=2), encoding="utf-8")


write("00_reconstruction_ubuntu.ipynb", [
    md("""# Reconstruction du CNN avec commande AXI-Lite
    À exécuter sur **Ubuntu-SEGO**, pas sur la PYNQ. Les projets existants ne sont pas modifiés.
    Le programme crée un nouveau dossier daté, recompile le HLS, clone le projet Vivado,
    ajoute les registres du CNN au bus du processeur et reconstruit BIT/HWH.
    Cette procédure n'a pas encore été exécutée dans votre Ubuntu depuis cette session.
    Fermer Vivado avant la reconstruction pour partir de la dernière version enregistrée.
    Une reconstruction peut durer longtemps; conserver le disque D connecté et le PC alimenté.
    """),
    code("""import platform
    from pathlib import Path
    import subprocess

    assert platform.system() == 'Linux' and platform.machine() == 'x86_64', 'Exécuter sur Ubuntu du PC.'
    dossier = Path.cwd().resolve()
    assert (dossier / 'lancer_reconstruction.sh').is_file()
    print('Scripts :', dossier)
    """),
    md("""## Lancer toute la reconstruction
    La cellule utilise les outils déjà installés et ne réentraîne pas le réseau.
    Elle ouvre ensuite un serveur Jupyter dans le dossier du paquet de test; son lien apparaît dans la sortie.
    Le notebook de test matériel doit être transféré et exécuté sur la PYNQ-Z2.
    """),
    code("""processus = subprocess.Popen(['bash', str(dossier / 'lancer_reconstruction.sh')],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for ligne in processus.stdout:
        print(ligne, end='', flush=True)
    code_retour = processus.wait()
    if code_retour:
        raise RuntimeError(f'Reconstruction arrêtée, code {code_retour}. Lire le journal affiché au-dessus.')
    """),
], "sego-qkeras-classic", "CNN - QKeras classique")

write("01_test_cnn_axilite.ipynb", [
    md("""# Test du CNN Keras sur PYNQ-Z2 — contrôle AXI-Lite
    Ce notebook tourne **sur la carte**, avec `system.bit`, `system.hwh`,
    `manifest.json` et `mnist_reference.npz` du nouveau paquet dans le même dossier.
    Les pixels passent par le DMA; les registres de `cnn_0` démarrent le calcul.
    Ne pas mélanger ces fichiers avec les anciens BIT/HWH sans contrôle AXI-Lite.
    Aucun résultat matériel n'a encore été mesuré par ce notebook.
    """),
    code("""from pathlib import Path
    import platform
    import json
    import hashlib
    import time
    import numpy as np

    if platform.machine() not in ('armv7l', 'aarch64'):
        raise RuntimeError('Ce test doit tourner dans le Jupyter de la PYNQ, pas dans Ubuntu sur le PC.')
    from pynq import Overlay, allocate
    dossier = Path.cwd()
    for nom in ('system.bit', 'system.hwh', 'manifest.json', 'mnist_reference.npz'):
        if not (dossier / nom).is_file():
            raise FileNotFoundError(dossier / nom)
    manifeste = json.loads((dossier / 'manifest.json').read_text())
    for nom in ('system.bit', 'system.hwh', 'mnist_reference.npz'):
        attendu = manifeste['files_sha256'][nom]
        obtenu = hashlib.sha256((dossier / nom).read_bytes()).hexdigest()
        assert obtenu == attendu, f'Fichier modifié ou paire incorrecte : {nom}'
    print('Fichiers vérifiés. Machine :', platform.machine())
    """),
    code("""# Lire les métadonnées AVANT de reprogrammer le FPGA.
    overlay = Overlay(str(dossier / 'system.bit'), download=False)
    print('IP adressables :', list(overlay.ip_dict))
    assert 'cnn_0' in overlay.ip_dict, 'Le nouveau contrôle cnn_0 est absent du HWH.'
    assert 'axi_dma_0' in overlay.ip_dict, 'DMA absent du HWH.'
    print('CNN :', overlay.ip_dict['cnn_0']['type'])
    print('Adresse CNN :', hex(overlay.ip_dict['cnn_0']['phys_addr']))
    """),
    code("""# Programmer le nouveau système; cette opération remplace l'overlay courant.
    overlay.download()
    cnn = overlay.cnn_0
    dma = overlay.axi_dma_0
    print('Registres CNN :', cnn.register_map)
    print('Contrôle initial :', hex(cnn.read(0x00)))
    """),
    md("""## Une image par commande
    Entrée : exactement 784 mots uint32, bits ap_fixed<16,6> dans les 16 bits bas.
    Sortie : 10 mots uint32, un score fixe dans les 16 bits bas; TLAST sur le dixième.
    L'adaptateur conserve sa conversion de largeur; sa sortie `cnn_start` n'est plus reliée au CNN.
    Le registre 0x00 utilise ap_start au bit 0 et ap_done au bit 1. Auto-restart reste désactivé.
    """),
    code("""references = np.load(dossier / 'mnist_reference.npz')
    pixels = references['pixels']
    labels = references['labels']
    scores_keras = references['keras_scores']
    assert pixels.dtype == np.uint32 and pixels.shape[1:] == (784,)
    entree = allocate(shape=(784,), dtype=np.uint32)
    sortie = allocate(shape=(10,), dtype=np.uint32)

    def predire(index, timeout_s=5.0):
        # Après un timeout, recharger l'overlay avant de retenter.
        if not dma.sendchannel.running or not dma.recvchannel.running:
            raise RuntimeError('DMA arrêté : recharger la cellule overlay.download() avant de retester.')
        entree[:] = pixels[index]
        sortie[:] = 0
        cnn.read(0x00)  # acquitter un éventuel ap_done de l'image précédente
        debut = time.perf_counter()
        dma.recvchannel.transfer(sortie)
        cnn.write(0x00, 0x01)  # une exécution, sans auto-restart
        dma.sendchannel.transfer(entree)
        fin_limite = time.monotonic() + timeout_s
        cnn_termine = False
        while True:
            controle = cnn.read(0x00)
            cnn_termine = cnn_termine or bool(controle & 0x02)
            status_envoi = dma.mmio.read(0x04)
            status_reception = dma.mmio.read(0x34)
            if (status_envoi | status_reception) & 0x70:
                raise RuntimeError(f'Erreur DMA : MM2S={status_envoi:#x}, S2MM={status_reception:#x}. Recharger overlay.')
            if cnn_termine and dma.sendchannel.idle and dma.recvchannel.idle:
                break
            if time.monotonic() > fin_limite:
                raise TimeoutError(f'Transfert bloqué : contrôle CNN={controle:#x}, MM2S={status_envoi:#x}, S2MM={status_reception:#x}. Recharger overlay avant de retenter.')
            time.sleep(0.001)
        # Les canaux sont terminés : wait acquitte leur état et gère le cache.
        dma.sendchannel.wait()
        dma.recvchannel.wait()
        duree_ms = (time.perf_counter() - debut) * 1000
        brut = (np.array(sortie) & 0xFFFF).astype(np.uint16)
        scores = brut.view(np.int16).astype(np.float32) / 1024
        return scores, duree_ms

    scores, duree_ms = predire(0)
    print('Chiffre réel :', int(labels[0]))
    print('Keras :', int(np.argmax(scores_keras[0])))
    print('FPGA :', int(np.argmax(scores)))
    print('Scores FPGA :', scores)
    print('Écart max avec Keras :', float(np.max(np.abs(scores - scores_keras[0]))))
    print('Temps total Python + commandes + transferts + calcul (ms) :', duree_ms)
    """),
    code("""predictions = []
    for i in range(len(pixels)):
        scores, duree_ms = predire(i)
        predictions.append(int(np.argmax(scores)))
        print(i, 'attendu', int(labels[i]), 'FPGA', predictions[-1], 'ms', round(duree_ms, 3))
    predictions = np.asarray(predictions)
    print('Exactitude sur ce petit lot :', float(np.mean(predictions == labels)))
    print('Accord avec Keras :', float(np.mean(predictions == np.argmax(scores_keras, axis=1))))
    """),
    md("""Ces dix images constituent un test de démarrage, pas une mesure de précision représentative.
    La référence est le modèle Keras flottant évalué sur les mêmes pixels quantifiés,
    pas une référence bit à bit HLS. Les différences doivent être analysées avant de conclure.
    Le temps affiché comprend les transferts et le polling Python; ce n'est pas la latence du seul CNN.
    """),
    code("""# Libérer seulement après les transferts réussis.
    assert dma.sendchannel.idle and dma.recvchannel.idle
    entree.freebuffer()
    sortie.freebuffer()
    """),
], "python3", "Python 3")

if __name__ == "__main__":
    print("Notebooks générés.")
