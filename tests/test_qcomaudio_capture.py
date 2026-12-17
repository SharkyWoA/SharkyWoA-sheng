"""Exercise the generated microphone driver without a WDK or a live mic."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from scripts.patch_qcomaudio_mic import patch

DRIVER = Path(__file__).resolve().parents[1] / 'drivers/QcomAudio'


@unittest.skipUnless((DRIVER / 'src/qcom_aud_hw.c').exists(), 'initialize drivers/QcomAudio first')
class CaptureTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        shutil.copytree(DRIVER / 'src', self.root / 'src')
        shutil.copyfile(DRIVER / 'QcomAudio.inf', self.root / 'QcomAudio.inf')
        with contextlib.redirect_stdout(io.StringIO()):
            patch(self.root)
        self.source = (self.root / 'src/qcom_aud_hw.c').read_text(encoding='utf-8')

    def test_repeat_build(self):
        tracked = [self.root / f for f in ('src/qcom_aud_hw.c', 'src/qcom_mic_hw.c',
                                           'src/qcom_mic_hw.h', 'QcomAudio.inf')]
        first = [p.read_bytes() for p in tracked]
        with contextlib.redirect_stdout(io.StringIO()):
            patch(self.root)
        self.assertEqual(first, [p.read_bytes() for p in tracked])
        self.assertIn(b'2.4.23.0', first[-1])
        self.assertIn('480U /* num_frames_per_buffer', self.source)
        self.assertIn('KeSetEvent(&Hw->CapPumpTickEvent', self.source)
        start = self.source.split('NTSTATUS QcomAudHwCapStartStream(')[1].split('VOID QcomAudHwCapStopStream(')[0]
        self.assertLess(start.index('KeClearEvent(&Hw->CapPumpIdleEvent'), start.index('KeSetEvent(&Hw->CapPumpWakeEvent'))
        stop = self.source.split('VOID QcomAudHwCapStopStream(')[1].split('VOID QcomAudHwCapGetPosition(')[0]
        self.assertNotIn('CapPumpWakeEvent', stop)

    def test_capture(self):
        cc = os.environ.get('HOST_CC') or shutil.which('cc') or shutil.which('clang')
        if not cc:
            self.skipTest('set HOST_CC to a native C compiler')
        # Compile the actual packet copy and position paths with kernel calls stubbed out.
        def section(begin, end):
            i = self.source.index(begin)
            return self.source[i:self.source.index(end, i)]
        code = STUBS + section('static uint32_t CapRingOffset(', 'static VOID QcomAudCapPumpThreadProc(')
        code += section('VOID QcomAudHwCapGetPosition(', 'NTSTATUS QcomAudHwCapRegisterEvent(')
        code += 'static void receive(QCOM_AUD_HW *Hw, uint32_t addrLo, uint32_t dataOff, uint32_t dataSz) {\n'
        code += '    const uint32_t slotSz=1920, period=1920, nSlots=4, tokBase=0x7000; do {\n'
        code += section('                uint32_t stageOff = addrLo -', '                /* Re-queue this slot')
        code += '} while (0); }\n' + CASES
        src = self.root / 'capture.c'
        src.write_text(code, encoding='utf-8')
        binary = self.root / 'capture.exe'
        subprocess.run([cc, '-std=c11', '-O2', str(src), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True, timeout=10)


STUBS = r'''
#include <stdint.h>
#include <assert.h>
#include <string.h>
#define QCOMAUD_BLOCK_ALIGN 4U
#define VOID void
#define KIRQL int
#define LONG64 int64_t
#define ULONGLONG uint64_t
#define KeAcquireSpinLock(a,b) ((void)0)
#define KeReleaseSpinLock(a,b) ((void)0)
#define KeQueryPerformanceCounter(a) ((struct clock){0})
#define KeMemoryBarrier() ((void)0)
#define RtlCopyMemory memcpy
#define ArSubmitCapBuffer(a,b,c,d) (++requeued)
#define SignalCapNotifyEvents(a) (++notifications)
struct clock { int QuadPart; };
typedef struct {
    uint8_t CapStageVa[8192], *CapRingVa;
    uint32_t CapStageDmaAddr, CapRingSize, CapLastDoneQpc;
    int64_t CapWriteBytes;
} QCOM_AUD_HW;
static unsigned notifications, shortDone, doneOk, invalid, requeued, nonZero;
static int32_t peakAbs;
'''

CASES = r'''
int main(void) {
    QCOM_AUD_HW hw = {0};
    uint64_t w, r;
    hw.CapStageDmaAddr = 0x10000;
    QcomAudHwCapGetPosition(&hw, &w, &r);
    assert(w == 0 && r == 0);
    uint8_t ring[3840] = {0};
    hw.CapRingVa = ring;
    hw.CapRingSize = sizeof(ring);
    uint64_t total = 0;
    for (unsigned i = 0; i < 887; i++) {
        uint32_t slot = i % 4 * 1920, n = i ? 1920 : 576;
        for (unsigned j = 0; j < n; j++) hw.CapStageVa[slot+j] = (total+j) % 251;
        receive(&hw, hw.CapStageDmaAddr+slot, 0, n);
        for (unsigned j = 0; j < n; j++) assert(hw.CapRingVa[(total+j)%3840] == (total+j)%251);
        total += n;
        QcomAudHwCapGetPosition(&hw, &w, &r);
        assert(w == total % 3840 && r == w && notifications == total/1920);
        if (i == 438) assert(total == 841536);
    }
    assert(total == 1701696 && shortDone == 1 && doneOk == 887);
    receive(&hw, hw.CapStageDmaAddr, 0, 0);
    receive(&hw, hw.CapStageDmaAddr, 4, 1920);
    receive(&hw, hw.CapStageDmaAddr, 0, 6);
    receive(&hw, hw.CapStageDmaAddr, UINT32_MAX, 4);
    receive(&hw, hw.CapStageDmaAddr+1, 0, 1920);
    receive(&hw, hw.CapStageDmaAddr+7680, 0, 1920);
    assert(invalid == 6 && requeued == 4 && (uint64_t)hw.CapWriteBytes == total);
    /* Resume with a partially filled period and a counter beyond 4 GiB. */
    hw.CapWriteBytes = 3840LL * 1200000 + 576;
    notifications = 0;
    receive(&hw, hw.CapStageDmaAddr, 4, 576);
    assert(notifications == 0);
    receive(&hw, hw.CapStageDmaAddr, 0, 768);
    QcomAudHwCapGetPosition(&hw, &w, &r);
    assert(notifications == 1 && w == 1920 && r == w);
    return 0;
}
'''
