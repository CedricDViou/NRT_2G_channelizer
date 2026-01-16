#!/home/cedric/anaconda3/envs/2point7/bin/python
# -*- coding: utf-8 -*-

################################################################################
#
# Copyright (C) 2022
# Observatoire Radioastronomique de Nançay,
# Observatoire de Paris, PSL Research University, CNRS, Univ. Orléans, OSUC,
# 18330 Nançay, France
#
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
################################################################################
# Author: Cedric Viou (Cedric.Viou@obs-nancay.fr)
#
# Description:
# Configure and run design adc_sst_v7 (SEFRAM + Channelizer (4x28MHz from 1.8GHz))
################################################################################

import time
import numpy as np
import struct
import sys
import logging
import pylab
import matplotlib.pyplot as plt
import signal
import imp

import casperfpga
import ADC_clock
import ADC
import sefram
import channelizer

ADC_clock = imp.reload(ADC_clock)
ADC = imp.reload(ADC)
sefram = imp.reload(sefram)
channelizer = imp.reload(channelizer)


roach2 = "192.168.40.71"
bitstream = "/app/channelizer_daemon/NRT_2G_channelizer/bof/pulsar_mode/pulsar_mode_v0_2023_Feb_02_1350.fpg"

conf_Valon = False
ADC_DVW_cal = True
ADC_OGP_cal = True

# FEED, Fe = 'HF', 3200000000.0 # 1.6-3.2  GHz
FEED, Fe = 'BF', 3700000000.0 #   0-1.85 GHz
F_valon = Fe / 2
Fsys = F_valon / 8
Fin = 130000000  # Hz


Valon = ADC_clock.ADC_clock()
if conf_Valon:
  Valon.set_config(FA=F_valon/1e6,
                   PA=-4,
                   FB=Fin/1e6,
                   PB=-4,
                   )
  Valon.print_config()


lh = logging.StreamHandler()
logger = logging.getLogger(roach2)
logger.addHandler(lh)
logger.setLevel(10)



# make class to control CASPER FPGA design for NRT channelizer
class NRT_pulsar(object):
  def __init__(self, name, bitstream=None, Fe=None, feed='BF'):
    self.name = name
    self.fpga = casperfpga.CasperFpga(self.name)

    assert self.fpga.is_connected(), 'ERROR connecting to server %s.\n' % (self.name)
    if bitstream is not None:
      print('------------------------')
      print('Programming FPGA with %s...' % bitstream)
      sys.stdout.flush()
      self.fpga.upload_to_ram_and_program(bitstream)
      time.sleep(0.2)
      print('done')

    self.Fe = Fe
    self.F_valon = self.Fe / 2
    self.Fsys = self.F_valon / 8
    self._feed = feed


    self.monitoring_regs = (
                   'sys_board_id',
                   'sys_clkcounter',
                   'sys_rev',
                   'sys_rev_rcs',
                   'sys_scratchpad',

                   'FPGA_ver',
                   'sync_cnt',
                   'armed_sync_cnt',                   

                   # SEFRAM
                   'frmr_pck_cur_timestamp',
                   'frmr_pck_cur_sample_cnt',
                   'frmr_pck_cur_sysfreq',
                   'frmr_acc_cnt',
                   'OneGbE_tx_full',

                   # Channelizer
                   'channelizer_reorder_frm_cnt0',
                   'sync_cnt',
                   'armed_sync_cnt',
                   'frm_data_ovr0',
                   'frm_data_ovr1',
                   'frm_data_ovr2',
                   'frm_data_ovr3',
                   'frm_data_ovr4',
                   'frm_data_ovr5',
                   'frm_data_ovr6',
                   'frm_data_ovr7',
                   'TGbE_tx_afull0',
                   'TGbE_tx_afull1',
                   'TGbE_tx_afull2',
                   'TGbE_tx_afull3',
                   'TGbE_tx_afull4',
                   'TGbE_tx_afull5',
                   'TGbE_tx_afull6',
                   'TGbE_tx_afull7',
                   'TGbE_tx_cnt0',
                   'TGbE_tx_cnt1',
                   'TGbE_tx_cnt2',
                   'TGbE_tx_cnt3',
                   'TGbE_tx_cnt4',
                   'TGbE_tx_cnt5',
                   'TGbE_tx_cnt6',
                   'TGbE_tx_cnt7',
                   'TGbE_tx_ovr0',
                   'TGbE_tx_ovr1',
                   'TGbE_tx_ovr2',
                   'TGbE_tx_ovr3',
                   'TGbE_tx_ovr4',
                   'TGbE_tx_ovr5',
                   'TGbE_tx_ovr6',
                   'TGbE_tx_ovr7',
                   )

    # Add peripherals and submodules
    self.ADCs = (ADC.ADC(fpga=self.fpga, zdok_n=0, Fe=self.Fe, snap_basename='adcsnap'),
                 ADC.ADC(fpga=self.fpga, zdok_n=1, Fe=self.Fe, snap_basename='adcsnap'))
    self.SEFRAM = sefram.sefram(fpga=self.fpga, Fe=self.Fe)
    self.Channelizer = channelizer.pulsar_channelizer(fpga=self.fpga, Fe=self.Fe, rescale_basename='channelizer_rescale_')

    # init modules
    self.SEFRAM.disable()


    # Configure 10G network
    # stop everything before configuration
    self.fpga.write_int('TenGbE_rst', 0xff)
    #for gbe in self.fpga.gbes:
    #    print(gbe.get_arp_details()[170:190])

    pkt_len=1024  # as 64-bit words, as 8-byte words
    #                                                       # header 1 : hdr_head_id: packet counter generated in HW
    self.fpga.write_int('hdr_ADC_Freq',  int(self.Fe/1e6))  # header 2
    self.fpga.write_int('hdr_heap_offset', 0xcc03)          # header 3
    self.fpga.write_int('hdr_len_w',       pkt_len)         # header 4 : MUST be packet payload len
    self.fpga.write_int('hdr5',            0xcc05)          # header 5
    self.fpga.write_int('hdr6',            0xcc06)          # header 6
    self.fpga.write_int('hdr7_free',       0xcc07)          # header 7



  def cnt_rst(self):
    self.fpga.write_int('cnt_rst', 1)
    self.fpga.write_int('cnt_rst', 0)

  def arm_PPS(self, at='now'):
    """
    Arm logic to trig on next PSS edge
    """
    self.fpga.write_int('reg_arm', 0)
    print("l.246 ", time.time())
    if at == "now":
      at = time.time()
    else:
      full_seconds_to_sleep = at - time.time() - 0.5
      print("l.251 ", time.time())
      time.sleep(full_seconds_to_sleep)
      print("l.253 ", time.time())


    before_half_second = 0.5 - (at-int(at))
    if before_half_second < 0:
      before_half_second += 1
    print("l.259 ", time.time())
    time.sleep(before_half_second)
    print("l.261 ", time.time())
    self.fpga.write_int('reg_arm', 1)
    print("l.263 : armed", time.time())


  def listdev(self):
    return self.fpga.listdev() # afficher tous les registres

  def monitor(self):
    for reg in self.monitoring_regs:
        print(reg, self.fpga.read_uint(reg))

  def PPS_presents(self, nof_PPS=1):
    for pps in range(nof_PPS):
      prev = self.fpga.read_uint('sync_cnt')
      time.sleep(1)
      curr = self.fpga.read_uint('sync_cnt')
      assert curr-prev == 1, "PPS not detected"
      print(".")
    return True

  def PPS_phase(self):
    # returns when change of PPS occurs during the second
    curr_PPS_cnt = self.fpga.read_uint('sync_cnt')
    new_PPS_cnt = self.fpga.read_uint('sync_cnt')
    while new_PPS_cnt == curr_PPS_cnt:
      new_PPS_cnt = self.fpga.read_uint('sync_cnt')
    at = time.time()
    return at-int(at)

  @property
  def feed(self):
    return self._feed

  @feed.setter
  def feed(self, value):
    if value not in ('BF', 'HF'):
      raise ValueError('NRT feeds are BF (1-1.8GHz, connected on ADC_I) or HF (1.7-3.5GHz, conected on ADC_Q)')
    self._feed = value
    adcmode = {'BF': 'I',
               'HF': 'Q',
               }
    for ADC in self.ADCs:
      ADC.adcmode=adcmode[self._feed]
      ADC.adcmode=adcmode[self._feed]


  def restart(self, at='now'):
    """Part of the counter reset test for Ismael pulsar integration"""
    # test restarting 10G
    self.monitor(); print("\033[31;1;4mentering restart()\033[0m")
    self.Channelizer.arm()
    self.monitor(); print("\033[31;1;4marm done\033[0m")
    self.Channelizer.force_eof()
    self.monitor(); print("\033[31;1;4mforce_eof done\033[0m")
    time.sleep(0.2)
    self.monitor(); print("\033[31;1;4msleep(0.2) done\033[0m")
    self.Channelizer.reset()
    self.monitor(); print("\033[31;1;4mreset done\033[0m")

    self.SEFRAM.disable()
    self.monitor(); print("\033[31;1;4mSEFRAM.disable done\033[0m")
    self.cnt_rst()
    self.monitor(); print("\033[31;1;4mcnt_rst done\033[0m")
    #self.SEFRAM.arm()    # à renomer
    #self.monitor(); print("\033[31;1;4mSEFRAM.arm done\033[0m")
    self.SEFRAM.enable()
    self.monitor(); print("\033[31;1;4mSEFRAM.enable done\033[0m")
    
    self.monitor(); print("\033[31;1;4mentering arm_PPS at=%s\033[0m" % str(at))
    self.arm_PPS(at=at)
    self.monitor(); print("\033[31;1;4marm_PPS done\033[0m")

    print(time.time())
    print(self.PPSSphase())
    print(time.time())

    self.monitor(); print("\033[31;1;4mTRIGGED!!!!\033[0m")

    self.SEFRAM.time = "now"  # set time to current UNIX timestamp
    self.monitor(); print("\033[31;1;4mSEFRAM.time = now done\033[0m")

    time.sleep(0.2)
    self.monitor(); print("\033[31;1;4mRestart done\033[0m")



mydesign = NRT_pulsar(
  roach2,
  bitstream=bitstream,
  Fe=Fe
  )

mydesign.feed = FEED

dev = mydesign.listdev()
for d in dev:
    print(d)
print("")

# FPGA design need a PPS to provide time information to system.  Check that!
print("PPS?")
if mydesign.PPS_presents(nof_PPS=2):
    print('PPS found!')
else:
  raise "PPS NOT found!!!"

# We noticed that when moving PC_roach from chariot to cHorloge room and then to computer room and then on Univers, PPS_phase was different.
# This means that the exact second YYYYMMDD_HHMMSS.00000 is different between the PPS received by the ROACH2
# (generated by GPS in clock room and transfered to chariot with WR-LEN) and the NTP time provided to Univers.
# WE NEED TO UNDERSTAND THAT !!!
PPS_phase = mydesign.PPS_phase()
print('PPS phase = %f s' % PPS_phase)
#assert -0.1 < PPS_phase < 0.1, "PPS rising edge too far away from system time full second: %f s" % PPS_phase


if ADC_DVW_cal:
  """Calibration of the FPGA digital input phase to properly capture samples from ADCs.
  REQUIRED after FPGA programming.  May be stable over time for the same design but needs to be done between design reloads"""
  print('Calibrating ADCs')
  [ ADC.run_DVW_calibration() for ADC in mydesign.ADCs ]
  [ ADC.print_DVW_calibration() for ADC in mydesign.ADCs ]
  print('Done')



mydesign.feed = FEED


if False:
  """Debug:
  Capture 100 snapshots and plot them all"""
  [ ADC.get_snapshot(count=100) for ADC in mydesign.ADCs ]
  [ ADC.dump_snapshot() for ADC in mydesign.ADCs ]

if False:
  """Debug:
  Capture count snapshots synchronously to PPS and plot them all"""
  count = 1
  fig, axs = plt.subplots(nrows = len(mydesign.ADCs), 
                          ncols = 3,
                          sharex='col', sharey='col',
                          )
  for ADC_axs, ADC in zip(axs, mydesign.ADCs):
    ADC.get_snapshot(man_trig=False, count=count)
    ADC.plot_interleaved_data(ADC_axs)
  plt.tight_layout()
  plt.show(block=False)



if True:
  """Reset and configure SEFRAM.
  SEFRAM may be disabled when a dedicated ROACH will be assigned to this."""
  print('SEFRAM Configuration')
  
  mydesign.SEFRAM.disable()
  mydesign.cnt_rst()
  time.sleep(0.2)
  
  # SEFRAM
  Nspec_per_sec = mydesign.SEFRAM.Fe / mydesign.SEFRAM.Nfft
  acc_len = int(Nspec_per_sec // 10)
  mydesign.SEFRAM.acc_len = acc_len
  print('vacc_n_frmr_acc_cnt = ', mydesign.SEFRAM.acc_cnt)
  
  mydesign.SEFRAM.dst_addr = ("192.168.41.1", 0xcece)
  mydesign.SEFRAM.IFG = 100000
  mydesign.SEFRAM.print_datarate()

  mydesign.SEFRAM.arm()    # à renomer


if True:
  # FFT shift of PFB/FFT (required for pulsar "BHR",  and SEFRAM if used)
  fft_shift_reg = 0b1111111111
  mydesign.SEFRAM.fft_shift = fft_shift_reg
  print('SEFRAM FFT gain = ', mydesign.SEFRAM.fft_gain)
    


if True:
  """Reset and configure Pulsar channelizer.
  REQUIRED"""
  print('Channelizer Configuration')
  
  mydesign.Channelizer.disable()
  mydesign.Channelizer.network_config()
  
  
  # configure rescaler
  # Selects which 8 bits from 18 are outputted.
  # 0 is lowest 8-bits: bits 0-7 (inclusive)
  # 1: bits 4-11
  # 2: bits 8-15
  # 3 is highest 8-bits: bits 10-17
  scale = 0
  mydesign.Channelizer.scale = scale
  
  mydesign.Channelizer.enable()
  mydesign.Channelizer.arm()


if False:
  """DEBUG:
  Catch 10G data and control signals on 10GbE0 interface for debug"""
  snap_name = 'TGbEsnap'
  data = mydesign.fpga.snapshots[snap_name].read_raw(man_valid=True, man_trig=False)
  dt_snap=np.dtype([
      ('empty',np.uint32),
      ('eof', np.uint16),
      ('valid', np.uint16),
      ('data', np.int8, 8),
      ])
  tmp  = np.frombuffer(data[0]['data'], dtype=dt_snap)
  # fig, axs = plt.subplots(nrows = 3, 
  #                         ncols = 1,
  #                         sharex='col', sharey='col',
  #                         )
  # axs[0].plot(tmp['valid'], '.')
  # axs[1].plot(tmp['eof'], 'x')
  # axs[2].plot(tmp['data'],'+')


# Arm system and wait for PPS to trigger dataflow and processing
print('Wait for half second and arm PPS_trigger')
mydesign.arm_PPS()
mydesign.monitor()

print('Started!!!')
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()


mydesign.monitor()

# after dummy frame, allow outputing SEFRAM data and starting framer 
mydesign.SEFRAM.enable()

mydesign.SEFRAM.time = "now"  # set time to current UNIX timestamp
print(mydesign.SEFRAM.time)


mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
print("System is running")
# configuration is done.  Carri is receiving data.






1/0
# After this, this is code to test counter reset for Ismael pulsar integration

# Test restarting datastreams
time.sleep(2)
mydesign.monitor()
print("System to be restarted now")
mydesign.restart(at='now')
#restart(mydesign, at='now')

mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
print("System is running")


# Test restarting datastreams at a specific time
time.sleep(2)
mydesign.monitor()
print("System to be restarted in 10s")
mydesign.restart(at=int(time.time()) + 10)

mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
time.sleep(1)
mydesign.monitor()
print("System is running")




plt.show()



