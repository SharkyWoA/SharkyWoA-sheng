#!/usr/bin/env python3
"""Bring up the sheng (Xiaomi Pad 6S Pro, SM8550) microphone capture path.

This is not a tuning patch: the upstream QcomAudio capture route does not match
the board's SoundWire/SWR channel map at all.  The stock Android sheng audio
configuration (vendor_xiaomi_sheng mixer_paths_kalama_mtp.xml) routes:

  main microphone AMIC1 -> ADC1 -> SWRM_TX2_CH1 -> TX SMIC MUX2 SWR_MIC4
  top  microphone AMIC5 -> ADC4 -> SWRM_TX3_CH2 -> TX SMIC MUX3 SWR_MIC9

The upstream driver instead used one master data port (2) for both ADCs and
selected SWR_MIC0/SWR_MIC1 in the LPASS TX macro, so it read the wrong
SoundWire channels.  This script:

  * completes wcd938x_io_init() with the TX feedback, MICBIAS noise-filter,
    TX 3/4 test-block and HPH-surge writes from mainline wcd938x.c;
  * configures WCD938x slave data ports 1 (ADC1, channel 1) and 2 (ADC4,
    channel 2) and the matching physical master DIN ports 3 (channel 1, lane 1)
    and 4 (channel 2, lane 2).  HyperOS logical SWRM_TX2/TX3 are master ports
    3/4 on this hardware, not 2/3;
  * routes LPASS TX decimators 0/1 from SWR_MIC4 and SWR_MIC9 respectively;
  * enables the MICBIAS1..4 TEST_CTL_2 bit0 noise controls from the SM8550
    vendor wcd938x_enable_micbias() sequence;
  * adds the mandatory PCM_CNV stage to the AudioReach capture graph;
  * bumps QcomAudio.inf so Windows selects the new package (2.4.14.0).
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
import sys

DEFINES = """#define WCD938X_DIGITAL_TX_REQ_FB_CTL_0         0x34D0U
#define WCD938X_DIGITAL_TX_REQ_FB_CTL_1         0x34D1U
#define WCD938X_DIGITAL_TX_REQ_FB_CTL_2         0x34D2U
#define WCD938X_DIGITAL_TX_REQ_FB_CTL_3         0x34D3U
#define WCD938X_DIGITAL_TX_REQ_FB_CTL_4         0x34D4U
#define WCD938X_MICB1_TEST_CTL_1                0x306BU
#define WCD938X_MICB2_TEST_CTL_1                0x306EU
#define WCD938X_MICB3_TEST_CTL_1                0x3071U
#define WCD938X_MICB4_TEST_CTL_1                0x3074U
#define WCD938X_MICB1_TEST_CTL_2                0x306CU
#define WCD938X_MICB2_TEST_CTL_2                0x306FU
#define WCD938X_MICB3_TEST_CTL_2                0x3072U
#define WCD938X_MICB4_TEST_CTL_2                0x3075U
#define WCD938X_TX_3_4_TEST_BLK_EN2             0x308FU
#define WCD938X_HPH_SURGE_HPHLR_SURGE_EN        0x30E2U
"""

INIT_BLOCK = """    /* Complete Linux wcd938x_io_init(): TX request feedback, MICB noise-filter
     * resistors, TX 3/4 test block and HPH surge protection.  The original
     * implementation stopped after the TXFE ULP writes, leaving microphone
     * bias/TX noise filtering unconfigured. */
    rc |= qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_TX_REQ_FB_CTL_0, 0xFFU, 0x55U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_TX_REQ_FB_CTL_1, 0xFFU, 0x44U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_TX_REQ_FB_CTL_2, 0xFFU, 0x11U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_TX_REQ_FB_CTL_3, 0xFFU, 0x00U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_TX_REQ_FB_CTL_4, 0xFFU, 0x00U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_MICB1_TEST_CTL_1, 0xE0U, 0xE0U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_MICB2_TEST_CTL_1, 0xE0U, 0xE0U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_MICB3_TEST_CTL_1, 0xE0U, 0xE0U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_MICB4_TEST_CTL_1, 0xE0U, 0xE0U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_TX_3_4_TEST_BLK_EN2, 0x01U, 0x00U);
    rc |= qcom_mic_swr_update(m, dev, WCD938X_HPH_SURGE_HPHLR_SURGE_EN, 0xC0U, 0xC0U);

"""

MICB_NOISE_BLOCK = """    /* SM8550 vendor wcd938x_enable_micbias() also sets TEST_CTL_2 bit 0
     * for MICBIAS1..4.  The previous QcomAudio path only wrote TEST_CTL_1,
     * so the MICBIAS noise filter/test controls were left at their reset
     * value and could inject hum into both microphone channels. */
    (void)qcom_mic_swr_update(m, dev, WCD938X_MICB1_TEST_CTL_2, 0x01U, 0x01U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_MICB2_TEST_CTL_2, 0x01U, 0x01U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_MICB3_TEST_CTL_2, 0x01U, 0x01U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_MICB4_TEST_CTL_2, 0x01U, 0x01U);
"""

NEW_PORT_FUNC = r'''/* ---- SoundWire Bank Switch Helper (Master DIN DP3/DP4 + Slave DP1/DP2) ---- */
static int mic_swr_configure_ports_and_switch(QCOM_MIC_CTX *m, uint8_t enable) {
    uint8_t dev = m->wcd_dev_num;
    uint8_t next_bank = (uint8_t)(m->cur_bank ^ 1U);

    /*
     * Stock sheng Android mixer_paths_kalama_mtp.xml:
     *   main mic  AMIC1/ADC1 -> ADC1 ChMap SWRM_TX2_CH1, TX SMIC MUX SWR_MIC4
     *   top  mic  AMIC5/ADC4 -> ADC4 ChMap SWRM_TX3_CH2, TX SMIC MUX SWR_MIC9
     * WCD938x slave ports: port1 = ADC1/2, port2 = ADC3/4.
     * HyperOS logical SWRM_TX2/TX3 map to physical master DIN ports 3/4, so
     * master port 3 receives ADC1 on channel 1 and port 4 receives ADC4 on channel 2.
     */
    const uint8_t  si   = 1U;
    const uint8_t  off1 = 0U;
    const uint8_t  off2 = 0U;

    /* 1. Prepare next bank frame shape on master (qcom_swrm_pre_bank_switch) */
    mic_upd32(m, QMIC_REG_SWR_TX, SWRM_MCP_FRAME_CTRL_BANK_ADDR(next_bank), 0xFFU, SWRM_FRAME_50X16);

    /* 2. Master DIN Port 3 (ADC1 channel 1, lane 1) and Port 4 (ADC4 channel 2, lane 2) */
    static const struct { uint8_t port; uint8_t ch_mask; uint8_t lane; } kMasterPorts[2] = {
        { 3U, 0x01U, 1U },
        { 4U, 0x02U, 2U },
    };
    for (uint32_t i = 0; i < 2U; i++) {
        uint8_t mp = kMasterPorts[i].port;
        uint8_t cm = enable ? kMasterPorts[i].ch_mask : 0x00U;
        mic_wr32(m, QMIC_REG_SWR_TX, SWRM_DPn_BLOCK_CTRL_1(mp), 0U /* bps - 1 = 0 */);
        uint32_t pctrl = ((uint32_t)off1 << 8) | ((uint32_t)off2 << 16) | (uint32_t)si;
        if (enable) pctrl |= ((uint32_t)cm << 24);
        mic_wr32(m, QMIC_REG_SWR_TX, SWRM_DPn_PORT_CTRL_BANK(mp, next_bank), pctrl);
        mic_wr32(m, QMIC_REG_SWR_TX, SWRM_DPn_PORT_CTRL_2_BANK(mp, next_bank), kMasterPorts[i].lane);
        mic_wr32(m, QMIC_REG_SWR_TX, SWRM_DPn_PORT_HCTRL_BANK(mp, next_bank), 0xF0U);
    }

    /* 3. WCD938x Slave TX Port 1 (ADC1 channel 1, lane 1) and Port 2 (ADC4 channel 2, lane 2) */
    static const struct { uint8_t port; uint8_t ch_mask; uint8_t lane; } kSlavePorts[2] = {
        { 1U /* WCD938X_ADC_1_2_PORT */, 0x01U, 1U },
        { 2U /* WCD938X_ADC_3_4_PORT */, 0x02U, 2U },
    };
    for (uint32_t i = 0; i < 2U; i++) {
        uint8_t sp = kSlavePorts[i].port;
        uint8_t cm = enable ? kSlavePorts[i].ch_mask : 0x00U;
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_PORTCTRL(sp), 0x00U /* ISOCH + NORMAL */);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_BLOCKCTRL1(sp), 0x00U /* bps - 1 = 0 */);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_SAMPLECTRL1(sp, next_bank), si);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_SAMPLECTRL2(sp, next_bank), 0x00U);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_OFFSETCTRL1(sp, next_bank), off1);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_OFFSETCTRL2(sp, next_bank), off2);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_HCTRL(sp, next_bank), 0x0FU /* (hstart=0 << 4) | hstop=0xF */);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_LANECTRL(sp, next_bank), kSlavePorts[i].lane);
        (void)qcom_mic_swr_write(m, dev, SDW_DPN_CHANNELEN(sp, next_bank), cm);
    }

    /* 4. Broadcast bank switch (SDW_SCP_FRAMECTRL_B0/B1 -> dev 0x0F, cmd_id 0x0F) */
    uint16_t fctrl_reg = next_bank ? SDW_SCP_FRAMECTRL_B1 : SDW_SCP_FRAMECTRL_B0;
    int rc = qcom_mic_swr_write(m, SWRM_BROADCAST_DEV_NUM, fctrl_reg, (uint8_t)SWRM_FRAME_50X16);
    if (rc != 0) return rc;

    m->cur_bank = next_bank;
    return 0;
}
'''

PORT_FUNC_RE = re.compile(
    r"/\* ---- SoundWire Bank Switch Helper \(Master \+ Slave DP1/DP2 <-> Master DIN Port 2\) ---- \*/\n"
    r"static int mic_swr_configure_ports_and_switch\(QCOM_MIC_CTX \*m, uint8_t enable\) \{.*?\n\}\n",
    re.S,
)

OLD_ROUTING_RE = re.compile(
    r"    /\* 4\. LPASS TX Macro \(0x06AE0000\) Decimator 0 & 1 \(sheng HiFi\.conf Mic3 Stereo\):.*?"
    r"\n    mic_upd32\(m, QMIC_REG_TX_MACRO, CDC_TX_INP_MUX_ADC_MUXn_CFG0\(1U\), 0x0FU, 0x01U\);\n",
    re.S,
)

NEW_ROUTING = r'''    /* 4. LPASS TX Macro (0x06AE0000) Decimator 0 & 1:
     *    DEC0 (channel 0) <- SWR_MIC4 (master port3 ch1 = ADC1 / AMIC1 main mic)
     *    DEC1 (channel 1) <- SWR_MIC9 (master port4 ch2 = ADC4 / AMIC5 top mic)
     *    CFG1=1 selects SWR_MIC; CFG0 is the SWR_MICn input index (SWR_MIC4=5, SWR_MIC9=10).
     */
    mic_upd32(m, QMIC_REG_TX_MACRO, CDC_TX_INP_MUX_ADC_MUXn_CFG1(0U), 0x03U, 0x01U);
    mic_upd32(m, QMIC_REG_TX_MACRO, CDC_TX_INP_MUX_ADC_MUXn_CFG0(0U), 0x0FU, 0x05U);
    mic_upd32(m, QMIC_REG_TX_MACRO, CDC_TX_INP_MUX_ADC_MUXn_CFG1(1U), 0x03U, 0x01U);
    mic_upd32(m, QMIC_REG_TX_MACRO, CDC_TX_INP_MUX_ADC_MUXn_CFG0(1U), 0x0FU, 0x0AU);
'''

TX_HPF_OLD = """    /* Configure DEC0 & DEC1: AMIC (bit 7 = 0), HPF 150Hz (bits [6:5] = 2), NORMAL mode, muted during startup */
    for (uint32_t d = 0; d < 2U; d++) {
        mic_upd32(m, QMIC_REG_TX_MACRO, CDC_TXn_TX_PATH_CFG0(d), 0xE6U, (2U << 5));
        /* PCM_RATE = 4 (48 kHz), PGA_MUTE = 1 (bit 4), CLK_EN = 1 (bit 5) */
        mic_wr32(m, QMIC_REG_TX_MACRO, CDC_TXn_TX_PATH_CTL(d), (1U << 5) | (1U << 4) | 4U);
        mic_wr32(m, QMIC_REG_TX_MACRO, CDC_TXn_TX_VOL_CTL(d), qcom_tx_macro_vol_reg(m->gain_db[d]));
    }
"""

TX_HPF_NEW = """    /* Configure DEC0 & DEC1: AMIC (bit 7 = 0), HPF 150Hz (bits [6:5] = 2), NORMAL mode, muted during startup */
    for (uint32_t d = 0; d < 2U; d++) {
        mic_upd32(m, QMIC_REG_TX_MACRO, CDC_TXn_TX_PATH_CFG0(d), 0xE6U, (2U << 5));
        /* PCM_RATE = 4 (48 kHz), PGA_MUTE = 1 (bit 4), CLK_EN = 1 (bit 5) */
        mic_wr32(m, QMIC_REG_TX_MACRO, CDC_TXn_TX_PATH_CTL(d), (1U << 5) | (1U << 4) | 4U);
        mic_wr32(m, QMIC_REG_TX_MACRO, CDC_TXn_TX_VOL_CTL(d), qcom_tx_macro_vol_reg(m->gain_db[d]));
    }

    /* Commit the HPF cutoff (Linux tx_macro_tx_hpf_corner_freq_callback, AMIC path):
     * CDC_TXn_TX_PATH_SEC2(n) = 0x0418 + 0x80*n; F_CHANGE=bit1, ZERO_GATE=bit0.
     * Without this latch sequence the HPF value in CFG0 is not applied, so the
     * 20-200 Hz microphone rumble/hum passes straight through. */
    for (uint32_t d = 0; d < 2U; d++) {
        mic_upd32(m, QMIC_REG_TX_MACRO, (0x0418U + 0x80U * d), 0x03U, 0x02U);
        mic_upd32(m, QMIC_REG_TX_MACRO, (0x0418U + 0x80U * d), 0x03U, 0x01U);
    }
"""

ADC_COMMENT_RE = re.compile(
    r"    /\* 2\. WCD9380 ADC1 \(AMIC1 Right\) & ADC4 \(AMIC5 Left\).*?\*/\n",
    re.S,
)

NEW_ADC_COMMENT = r'''    /* 2. WCD9380 ADC1 (AMIC1 main) & ADC4 (AMIC5 top), matching stock sheng Android audio:
     *    ADC1 -> slave port1 channel1 (master DIN port3 channel1, SWR_MIC4)
     *    ADC4 -> slave port2 channel2 (master DIN port4 channel2, SWR_MIC9)
     */
'''

GAIN_OLD = """    /* Analog PGA gain: +12 dB (reg val 4, 3 dB/step -> +12 dB clean voice level) */
    (void)qcom_mic_swr_update(m, dev, WCD938X_ANA_TX_CH1, 0x1FU, 4U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_ANA_TX_CH4, 0x1FU, 4U);
"""

GAIN_NEW = """    /* Analog PGA gain: ADC1/ADC4 Volume = 5 (restored; gain was altering timbre). */
    (void)qcom_mic_swr_update(m, dev, WCD938X_ANA_TX_CH1, 0x1FU, 5U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_ANA_TX_CH4, 0x1FU, 5U);
"""

ADC_MODE_NORMAL = """    (void)qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_CDC_TX_ANA_MODE_0_1, 0xFFU, 0x03U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_CDC_TX_ANA_MODE_2_3, 0xFFU, 0x30U);
"""

ADC_MODE_HIFI = """    (void)qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_CDC_TX_ANA_MODE_0_1, 0xFFU, 0x01U);
    (void)qcom_mic_swr_update(m, dev, WCD938X_DIGITAL_CDC_TX_ANA_MODE_2_3, 0xFFU, 0x10U);
"""

# (old, new) replacements for qcom_aud_hw.c
DIRECT_GRAPH_PATCHES = [('    o = PutU32(buf, o, SG_CAP_STREAM_ID); o = PutU32(buf, o, CONT_CAP_STREAM_ID); o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, AR_MODULE_ID_PCM_ENC);          o = PutU32(buf, o, MIID_CAP_PCM_ENC);\n    o = PutU32(buf, o, AR_MODULE_ID_RD_SHARED_MEM_EP); o = PutU32(buf, o, MIID_CAP_RD_SHMEM);', '    o = PutU32(buf, o, SG_CAP_STREAM_ID); o = PutU32(buf, o, CONT_CAP_STREAM_ID); o = PutU32(buf, o, 1U);\n    o = PutU32(buf, o, AR_MODULE_ID_RD_SHARED_MEM_EP); o = PutU32(buf, o, MIID_CAP_RD_SHMEM);'), ('    o = PutU32(buf, o, 3U);\n    static const uint32_t miids[3] = { MIID_CAP_DMA_SRC, MIID_CAP_PCM_ENC, MIID_CAP_RD_SHMEM };\n    static const uint32_t maxIp[3] = { 0U, 1U, 1U };\n    static const uint32_t maxOp[3] = { 1U, 1U, 0U };\n    for (int i = 0; i < 3; i++) {', '    o = PutU32(buf, o, 2U);\n    static const uint32_t miids[2] = { MIID_CAP_DMA_SRC, MIID_CAP_RD_SHMEM };\n    static const uint32_t maxIp[2] = { 0U, 1U };\n    static const uint32_t maxOp[2] = { 1U, 0U };\n    for (int i = 0; i < 2; i++) {'), ('    o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, MIID_CAP_DMA_SRC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_PCM_ENC);  o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, MIID_CAP_PCM_ENC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_RD_SHMEM); o = PutU32(buf, o, 2U);', '    o = PutU32(buf, o, 1U);\n    o = PutU32(buf, o, MIID_CAP_DMA_SRC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_RD_SHMEM); o = PutU32(buf, o, 2U);'), ('    /* Configure PCM_ENC output format (48kHz 16-bit 2ch interleaved) & RD_SH_MEM_EP cfg */\n    uint8_t pfmt[96]; RtlZeroMemory(pfmt, sizeof(pfmt));\n    k = 16U;\n    k = PutU32(pfmt, k, MIID_CAP_PCM_ENC); k = PutU32(pfmt, k, PARAM_ID_PCM_OUTPUT_FORMAT_CFG);\n    k = PutU32(pfmt, k, 32U); k = PutU32(pfmt, k, 0U);\n    k = PutU32(pfmt, k, 1U); k = PutU32(pfmt, k, MEDIA_FMT_ID_PCM); k = PutU32(pfmt, k, 20U);\n    k = PutU16(pfmt, k, 16U); k = PutU16(pfmt, k, 1U); k = PutU16(pfmt, k, 16U); k = PutU16(pfmt, k, 15U);\n    k = PutU16(pfmt, k, 1U);  k = PutU16(pfmt, k, 1U /* PCM_INTERLEAVED */); k = PutU16(pfmt, k, 0U); k = PutU16(pfmt, k, 2U);\n    pfmt[k++] = 1U; pfmt[k++] = 2U; k += 2U;\n\n    k = PutU32(pfmt, k, MIID_CAP_RD_SHMEM); k = PutU32(pfmt, k, AR_PARAM_ID_RD_SH_MEM_CFG);\n    k = PutU32(pfmt, k, 8U); k = PutU32(pfmt, k, 0U);\n    k = PutU32(pfmt, k, 1U /* num_frames_per_buffer */);\n    k = PutU32(pfmt, k, 0U /* metadata_control_flags */);\n    PutU32(pfmt, 12U, k - 16U);\n    if (!GprSendSync(g, APM_MODULE_INSTANCE_ID, CLIENT_GPR_PORT, 0x33U, APM_CMD_SET_CFG, pfmt, k, 0U)) {\n        QcomAudLogFmt("[MIC] AR PCM_ENC/RD_SHMEM SET_CFG failed\\r\\n");\n        return FALSE;\n    }', '    /* RD_SH_MEM_EP cfg only: CODEC_DMA_SOURCE writes directly (no PCM_CNV/PCM_ENC) */\n    uint8_t pfmt[96]; RtlZeroMemory(pfmt, sizeof(pfmt));\n    k = 16U;\n    k = PutU32(pfmt, k, MIID_CAP_RD_SHMEM); k = PutU32(pfmt, k, AR_PARAM_ID_RD_SH_MEM_CFG);\n    k = PutU32(pfmt, k, 8U); k = PutU32(pfmt, k, 0U);\n    k = PutU32(pfmt, k, 480U /* num_frames_per_buffer = 10ms @ 48kHz */);\n    k = PutU32(pfmt, k, 0U /* metadata_control_flags */);\n    PutU32(pfmt, 12U, k - 16U);\n    if (!GprSendSync(g, APM_MODULE_INSTANCE_ID, CLIENT_GPR_PORT, 0x33U, APM_CMD_SET_CFG, pfmt, k, 0U)) {\n        QcomAudLogFmt("[MIC] AR RD_SHMEM SET_CFG failed\\r\\n");\n        return FALSE;\n    }')]

NO_PCM_CNV = True  # experiment: bypass PCM_CNV and keep the base ENC->SHMEM graph

AUD_HW_PATCHES = [
    (
        "#define MIID_CAP_RD_SHMEM        0x00006022U",
        "#define MIID_CAP_RD_SHMEM        0x00006022U\n#define MIID_CAP_PCM_CNV         0x00006023U",
    ),
    (
        "    o = PutU32(buf, o, SG_CAP_STREAM_ID); o = PutU32(buf, o, CONT_CAP_STREAM_ID); o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, AR_MODULE_ID_PCM_ENC);          o = PutU32(buf, o, MIID_CAP_PCM_ENC);\n    o = PutU32(buf, o, AR_MODULE_ID_RD_SHARED_MEM_EP); o = PutU32(buf, o, MIID_CAP_RD_SHMEM);",
        "    o = PutU32(buf, o, SG_CAP_STREAM_ID); o = PutU32(buf, o, CONT_CAP_STREAM_ID); o = PutU32(buf, o, 3U);\n    o = PutU32(buf, o, MODULE_ID_PCM_CNV);             o = PutU32(buf, o, MIID_CAP_PCM_CNV);\n    o = PutU32(buf, o, AR_MODULE_ID_PCM_ENC);          o = PutU32(buf, o, MIID_CAP_PCM_ENC);\n    o = PutU32(buf, o, AR_MODULE_ID_RD_SHARED_MEM_EP); o = PutU32(buf, o, MIID_CAP_RD_SHMEM);",
    ),
    (
        "    o = PutU32(buf, o, 3U);\n    static const uint32_t miids[3] = { MIID_CAP_DMA_SRC, MIID_CAP_PCM_ENC, MIID_CAP_RD_SHMEM };\n    static const uint32_t maxIp[3] = { 0U, 1U, 1U };\n    static const uint32_t maxOp[3] = { 1U, 1U, 0U };\n    for (int i = 0; i < 3; i++) {",
        "    o = PutU32(buf, o, 4U);\n    static const uint32_t miids[4] = { MIID_CAP_DMA_SRC, MIID_CAP_PCM_CNV, MIID_CAP_PCM_ENC, MIID_CAP_RD_SHMEM };\n    static const uint32_t maxIp[4] = { 0U, 1U, 1U, 1U };\n    static const uint32_t maxOp[4] = { 1U, 1U, 1U, 0U };\n    for (int i = 0; i < 4; i++) {",
    ),
    (
        "    o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, MIID_CAP_DMA_SRC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_PCM_ENC);  o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, MIID_CAP_PCM_ENC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_RD_SHMEM); o = PutU32(buf, o, 2U);",
        "    o = PutU32(buf, o, 3U);\n    o = PutU32(buf, o, MIID_CAP_DMA_SRC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_PCM_CNV); o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, MIID_CAP_PCM_CNV); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_PCM_ENC); o = PutU32(buf, o, 2U);\n    o = PutU32(buf, o, MIID_CAP_PCM_ENC); o = PutU32(buf, o, 1U); o = PutU32(buf, o, MIID_CAP_RD_SHMEM); o = PutU32(buf, o, 2U);",
    ),
    (
        "    /* Configure PCM_ENC output format (48kHz 16-bit 2ch interleaved) & RD_SH_MEM_EP cfg */\n    uint8_t pfmt[96]; RtlZeroMemory(pfmt, sizeof(pfmt));\n    k = 16U;\n    k = PutU32(pfmt, k, MIID_CAP_PCM_ENC); k = PutU32(pfmt, k, PARAM_ID_PCM_OUTPUT_FORMAT_CFG);\n    k = PutU32(pfmt, k, 32U); k = PutU32(pfmt, k, 0U);\n    k = PutU32(pfmt, k, 1U); k = PutU32(pfmt, k, MEDIA_FMT_ID_PCM); k = PutU32(pfmt, k, 20U);\n    k = PutU16(pfmt, k, 16U); k = PutU16(pfmt, k, 1U); k = PutU16(pfmt, k, 16U); k = PutU16(pfmt, k, 15U);\n    k = PutU16(pfmt, k, 1U);  k = PutU16(pfmt, k, 1U /* PCM_INTERLEAVED */); k = PutU16(pfmt, k, 0U); k = PutU16(pfmt, k, 2U);\n    pfmt[k++] = 1U; pfmt[k++] = 2U; k += 2U;\n\n    k = PutU32(pfmt, k, MIID_CAP_RD_SHMEM); k = PutU32(pfmt, k, AR_PARAM_ID_RD_SH_MEM_CFG);\n    k = PutU32(pfmt, k, 8U); k = PutU32(pfmt, k, 0U);\n    k = PutU32(pfmt, k, 1U /* num_frames_per_buffer */);\n    k = PutU32(pfmt, k, 0U /* metadata_control_flags */);\n    PutU32(pfmt, 12U, k - 16U);\n    if (!GprSendSync(g, APM_MODULE_INSTANCE_ID, CLIENT_GPR_PORT, 0x33U, APM_CMD_SET_CFG, pfmt, k, 0U)) {\n        QcomAudLogFmt(\"[MIC] AR PCM_ENC/RD_SHMEM SET_CFG failed\\r\\n\");\n        return FALSE;\n    }",
        "    /* Configure PCM_CNV + PCM_ENC output formats (48kHz 16-bit 2ch interleaved) & RD_SH_MEM_EP cfg */\n    uint8_t pfmt[160]; RtlZeroMemory(pfmt, sizeof(pfmt));\n    k = 16U;\n    static const uint32_t fmtMiids[2] = { MIID_CAP_PCM_CNV, MIID_CAP_PCM_ENC };\n    for (int i = 0; i < 2; i++) {\n        k = PutU32(pfmt, k, fmtMiids[i]); k = PutU32(pfmt, k, PARAM_ID_PCM_OUTPUT_FORMAT_CFG);\n        k = PutU32(pfmt, k, 32U); k = PutU32(pfmt, k, 0U);\n        k = PutU32(pfmt, k, 1U); k = PutU32(pfmt, k, MEDIA_FMT_ID_PCM); k = PutU32(pfmt, k, 20U);\n        k = PutU16(pfmt, k, 16U); k = PutU16(pfmt, k, 1U); k = PutU16(pfmt, k, 16U); k = PutU16(pfmt, k, 15U);\n        k = PutU16(pfmt, k, 1U);  k = PutU16(pfmt, k, 1U /* PCM_INTERLEAVED */); k = PutU16(pfmt, k, 0U); k = PutU16(pfmt, k, 2U);\n        pfmt[k++] = 1U; pfmt[k++] = 2U; k += 2U;\n    }\n\n    k = PutU32(pfmt, k, MIID_CAP_RD_SHMEM); k = PutU32(pfmt, k, AR_PARAM_ID_RD_SH_MEM_CFG);\n    k = PutU32(pfmt, k, 8U); k = PutU32(pfmt, k, 0U);\n    k = PutU32(pfmt, k, 480U /* num_frames_per_buffer = 10ms @ 48kHz */);\n    k = PutU32(pfmt, k, 0U /* metadata_control_flags */);\n    PutU32(pfmt, 12U, k - 16U);\n    if (!GprSendSync(g, APM_MODULE_INSTANCE_ID, CLIENT_GPR_PORT, 0x33U, APM_CMD_SET_CFG, pfmt, k, 0U)) {\n        QcomAudLogFmt(\"[MIC] AR PCM_CNV/PCM_ENC/RD_SHMEM SET_CFG failed\\r\\n\");\n        return FALSE;\n    }",
    ),
    (
        "        uint32_t doneOk = 0U, nonZero = 0U;",
        "        uint32_t doneOk = 0U, nonZero = 0U;\n        uint32_t minSz = 0xFFFFFFFFU, maxSz = 0U, shortDone = 0U;",
    ),
    (
        "                if (dataOff + dataSz > slotSz) dataSz = slotSz - dataOff;",
        "                if (dataOff + dataSz > slotSz) dataSz = slotSz - dataOff;\n                if (dataSz < minSz) minSz = dataSz;\n                if (dataSz > maxSz) maxSz = dataSz;\n                if (dataSz < slotSz) shortDone++;",
    ),
    (
        "        QcomAudLogFmt(\"[MIC] Capture pump stopped (rd_done_ok=%u rd_err=%u bytes=%lld peak=%d nonzero=%u)\\r\\n\",\n                      doneOk, Hw->Glink.rd_done_err_cnt, Hw->CapWriteBytes, peakAbs, nonZero);",
        "        QcomAudLogFmt(\"[MIC] Capture pump stopped (rd_done_ok=%u rd_err=%u bytes=%lld peak=%d nonzero=%u minSz=%u maxSz=%u short=%u)\\r\\n\",\n                      doneOk, Hw->Glink.rd_done_err_cnt, Hw->CapWriteBytes, peakAbs, nonZero, minSz, maxSz, shortDone);",
    ),
]


def patch(root: Path) -> bool:
    h = root / "src" / "qcom_mic_hw.h"
    c = root / "src" / "qcom_mic_hw.c"
    a = root / "src" / "qcom_aud_hw.c"
    inf = root / "QcomAudio.inf"

    # --- qcom_mic_hw.h: register defines for the completed io_init ---
    ht = h.read_text(encoding="utf-8").replace("\r\n", "\n")
    if "WCD938X_DIGITAL_TX_REQ_FB_CTL_0" not in ht:
        anchor = "#define WCD938X_DIGITAL_EFUSE_REG_0             0x34B0U"
        if anchor not in ht:
            raise SystemExit(f"header anchor not found in {h}")
        ht = ht.replace(anchor, anchor + "\n" + DEFINES.rstrip() + "\n", 1)
        h.write_text(ht, encoding="utf-8", newline="\n")
        print(f"[patch] added WCD938X init defines to {h}")

    # --- qcom_mic_hw.c ---
    ct = c.read_text(encoding="utf-8").replace("\r\n", "\n")

    if "WCD938X_DIGITAL_TX_REQ_FB_CTL_0" not in ct:
        anchor = "    /* Program MICBIAS1..4 voltage = 2750 mV (sheng.dts: 0x29f630 uV -> vout_ctl = 35 = 0x23) */"
        if anchor not in ct:
            raise SystemExit(f"source anchor not found in {c}")
        ct = ct.replace(anchor, INIT_BLOCK + anchor, 1)
        print(f"[patch] added missing wcd938x_io_init writes to {c}")

    # MICBIAS TEST_CTL_2 bit0: present in SM8550 vendor wcd938x_enable_micbias().
    if "WCD938X_MICB1_TEST_CTL_2, 0x01U, 0x01U" not in ct:
        anchor = "    (void)qcom_mic_swr_update(m, dev, WCD938X_ANA_MICB1, 0xC0U, 0x40U);\n"
        if anchor not in ct:
            raise SystemExit(f"MICBIAS enable anchor not found in {c}")
        ct = ct.replace(anchor, MICB_NOISE_BLOCK + anchor, 1)
        print(f"[patch] enabled MICBIAS1..4 TEST_CTL_2 noise controls in {c}")
    else:
        print(f"[patch] MICBIAS TEST_CTL_2 controls already enabled in {c}")

    # SoundWire port mapping: replace the whole port helper.
    if "kMasterPorts" not in ct:
        replaced, n = PORT_FUNC_RE.subn(NEW_PORT_FUNC, ct, count=1)
        if n != 1:
            raise SystemExit(f"SoundWire port helper anchor not found in {c}")
        ct = replaced
        print(f"[patch] rewrote SoundWire master/slave port mapping in {c}")
    else:
        print(f"[patch] SoundWire port mapping already rewritten in {c}")

    # TX macro decimator input routing.
    if "DEC0 (channel 0) <- SWR_MIC4" not in ct:
        replaced, n = OLD_ROUTING_RE.subn(NEW_ROUTING, ct, count=1)
        if n != 1:
            raise SystemExit(f"TX macro routing anchor not found in {c}")
        ct = replaced
        print(f"[patch] routed TX DEC0/DEC1 from SWR_MIC4/SWR_MIC9 in {c}")
    else:
        print(f"[patch] TX macro routing already SWR_MIC4/SWR_MIC9 in {c}")

    # TX macro HPF latch: SEC2 F_CHANGE/ZERO_GATE sequence, missing upstream.
    if "Commit the HPF cutoff" not in ct:
        if TX_HPF_OLD not in ct:
            raise SystemExit(f"TX HPF anchor not found in {c}")
        ct = ct.replace(TX_HPF_OLD, TX_HPF_NEW, 1)
        print(f"[patch] added TX macro HPF latch sequence in {c}")
    else:
        print(f"[patch] TX macro HPF latch already present in {c}")

    if GAIN_OLD in ct:
        ct = ct.replace(GAIN_OLD, GAIN_NEW, 1)
        print(f"[patch] matched stock Android ADC1/ADC4 volume on {c}")
    elif GAIN_NEW not in ct:
        raise SystemExit(f"ADC gain anchor not found in {c}")

    # ADC operating mode: NORMAL -> HIFI (WCD938X_ADC_MODE_VAL_HIFI = 0x01).
    if "DIGITAL_CDC_TX_ANA_MODE_0_1, 0xFFU, 0x01U" not in ct:
        if ADC_MODE_NORMAL not in ct:
            raise SystemExit(f"ADC mode anchor not found in {c}")
        ct = ct.replace(ADC_MODE_NORMAL, ADC_MODE_HIFI, 1)
        print(f"[patch] switched ADC1/ADC4 to HIFI mode in {c}")
    else:
        print(f"[patch] ADC1/ADC4 already in HIFI mode in {c}")

    if "ADC1 -> slave port1 channel1" not in ct:
        ct, n = ADC_COMMENT_RE.subn(NEW_ADC_COMMENT, ct, count=1)
        if n != 1:
            raise SystemExit(f"ADC2/ADC4 comment anchor not found in {c}")
        print(f"[patch] updated ADC1/ADC4 routing comment in {c}")

    c.write_text(ct, encoding="utf-8", newline="\n")

    # --- qcom_aud_hw.c: capture graph tweaks ---
    at = a.read_text(encoding="utf-8").replace("\r\n", "\n")
    changed = False
    if NO_PCM_CNV:
        # experiment: direct CODEC_DMA_SOURCE -> RD_SH_MEM (no PCM_CNV, no PCM_ENC)
        patches = [p for p in AUD_HW_PATCHES if "MIID_CAP_PCM_CNV" not in p[1] and "fmtMiids" not in p[1]]
        for old, new in DIRECT_GRAPH_PATCHES:
            if new in at:
                continue
            if old not in at:
                raise SystemExit(f"direct graph anchor not found: {old[:80]}...")
            at = at.replace(old, new, 1)
            changed = True
        frames_old = "    k = PutU32(pfmt, k, 1U /* num_frames_per_buffer */);"
        frames_new = "    k = PutU32(pfmt, k, 480U /* num_frames_per_buffer = 10ms @ 48kHz */);"
        if frames_new not in at:
            if frames_old not in at:
                raise SystemExit("base num_frames_per_buffer anchor not found")
            at = at.replace(frames_old, frames_new, 1)
            changed = True
    else:
        patches = AUD_HW_PATCHES
    for old, new in patches:
        if new in at:
            continue
        if old not in at:
            raise SystemExit(f"qcom_aud_hw.c anchor not found: {old[:80]}...")
        at = at.replace(old, new, 1)
        changed = True
    if changed:
        a.write_text(at, encoding="utf-8", newline="\n")
        print(f"[patch] capture graph updated (NO_PCM_CNV={NO_PCM_CNV}) in {a}")

    # --- INF version bump ---
    it = inf.read_text(encoding="utf-8")
    old_values = (
        "DriverVer   = 12/14/2026,2.4.5.0",
        "DriverVer   = 12/16/2026,2.4.6.0",
        "DriverVer   = 12/16/2026,2.4.7.0",
        "DriverVer   = 12/16/2026,2.4.8.0",
        "DriverVer   = 12/16/2026,2.4.9.0",
        "DriverVer   = 12/16/2026,2.4.10.0",
        "DriverVer   = 12/16/2026,2.4.11.0",
        "DriverVer   = 12/16/2026,2.4.12.0",
        "DriverVer   = 12/16/2026,2.4.13.0",
        "DriverVer   = 12/16/2026,2.4.14.0",
        "DriverVer   = 12/16/2026,2.4.15.0",
        "DriverVer   = 12/16/2026,2.4.16.0",
        "DriverVer   = 12/16/2026,2.4.17.0",
        "DriverVer   = 12/16/2026,2.4.18.0",
        "DriverVer   = 12/16/2026,2.4.19.0",
        "DriverVer   = 12/16/2026,2.4.20.0",
    )
    new = "DriverVer   = 12/16/2026,2.4.21.0"
    if new not in it:
        for old in old_values:
            if old in it:
                it = it.replace(old, new, 1)
                break
        else:
            raise SystemExit(f"INF DriverVer anchor not found in {inf}")
        inf.write_text(it, encoding="utf-8", newline="\n")
        print(f"[patch] bumped QcomAudio.inf DriverVer to {new}")
    else:
        print("[patch] QcomAudio.inf DriverVer already 2.4.21.0")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("drivers/QcomAudio"))
    args = ap.parse_args()
    root = args.root.resolve()
    if not (root / "src" / "qcom_mic_hw.c").is_file():
        raise SystemExit(f"QcomAudio source tree not found at {root}")
    patch(root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
