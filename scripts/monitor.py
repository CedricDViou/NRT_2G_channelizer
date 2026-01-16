#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Script simplifié pour monitorer les registres d'un FPGA en production
sans recharger le firmware.
"""

import time
import logging
import casperfpga  # Assurez-vous que ce module est disponible dans votre environnement Python 2.7

# Classe simplifiée NRT_pulsar
class NRT_pulsar:
    def __init__(self, name, bitstream=None, Fe=3700000000.0, feed='BF'):
        """
        Initialisation minimale :
         - Connexion au FPGA
         - Programmation du FPGA si un bitstream est fourni (à éviter en production)
         - Définition d'une liste minimale de registres à monitorer
        """
        self.name = name
        self.fpga = casperfpga.CasperFpga(self.name)
        print(self.fpga.listdev())
        if not self.fpga.is_connected():
            raise RuntimeError("Erreur de connexion au serveur %s." % self.name)

        # En production, éviter de reprogrammer le FPGA
        if bitstream is not None:
            print "Programmation du FPGA avec %s ..." % bitstream
            self.fpga.upload_to_ram_and_program(bitstream)
            time.sleep(0.2)
            print "Programmation terminée."

        self.Fe = Fe
        self.feed = feed


        self.monitoring_regs = (
                       'sys_board_id',
                       'sys_clkcounter',
                       'sys_scratchpad',

                       'FPGA_ver',
                       'sync_cnt',              

                       # SEFRAM
                       'frmr_pck_cur_timestamp',
                       'frmr_pck_cur_sample_cnt',
                       'frmr_pck_cur_sysfreq',
                       'frmr_acc_cnt',

                       # Channelizer
                       'channelizer_reorder_frm_cnt0',
                       'sync_cnt',
                       )

    def monitor(self):
        """Affiche la valeur de chaque registre de suivi."""
        print "Monitoring des registres FPGA :"
        for reg in self.monitoring_regs:
            try:
                value = self.fpga.read_uint(reg)
                print "  %s : %s" % (reg, value)
            except Exception as e:
                print "  %s : erreur de lecture (%s)" % (reg, e)


if __name__ == '__main__':
    # Configuration du logger
    roach2 = "192.168.40.71"
    logger = logging.getLogger(roach2)
    logger.addHandler(logging.StreamHandler())
    logger.setLevel(logging.DEBUG)

    # Instanciation de NRT_pulsar sans programmer le FPGA (bitstream=None)
    Fe = 3700000000.0  # Exemple de fréquence d'échantillonnage
    feed = 'BF'
    mydesign = NRT_pulsar(name=roach2, bitstream=None, Fe=Fe, feed=feed)

    # Exécution de la méthode monitor pour afficher les registres
    mydesign.monitor()
