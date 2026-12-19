"""Replay a cleared translation IRQ and BO retirement using the patched KMD C code."""
import argparse
from pathlib import Path
import subprocess
import tempfile

STUBS = r'''
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include "a740_sched.h"
typedef uint32_t ULONG;
typedef uint16_t USHORT;
typedef int32_t LONG;
typedef int BOOLEAN;
#define VOID void
#define TRUE 1
#define FALSE 0
#define A740_BO_MAX_ACTIVE_ASIDS 4u
#define InterlockedCompareExchange(p,a,b) (*(p))
#define CONTAINING_RECORD(p,t,f) ((t*)((char*)(p)-offsetof(t,f)))
typedef struct Entry { struct Entry *Flink; } LIST_ENTRY, *PLIST_ENTRY;
typedef struct { ULONG fence[4]; } A740_AS;
typedef struct { LIST_ENTRY Link; A740_AS *As; } A740_BO_VMA;
typedef struct { ULONG LastFence; USHORT OwnerAsid; LONG ActiveAsids[4]; LIST_ENTRY Vmas; ULONG SubmitPins, Handle, Size, LastWriteFence, UntrackedAccess; } A740_BO;
static ULONG seen[32], n, failed, retired[32], num_retired;
static ULONG HwAsLastRingFence(A740_AS *as, ULONG r) { return as->fence[r]; }
static ULONG HwAsidLastFence(USHORT id) { return 1000u + id; }
static int HwIsFenceDonePublic(ULONG f) {
    for (ULONG i=0; i<num_retired; ++i) if (retired[i]==f) return 1;
    return 0;
}
static int HwWaitFence(ULONG f, ULONG ms) {
    assert(ms==2000 && n<32 && num_retired<32);
    seen[n++]=f;
    if (f==failed) return 0;
    retired[num_retired++]=f;
    return 1;
}
typedef uint64_t ULONGLONG;
typedef struct { A740_BO *Bo; int Desc; } A740_ALLOCATION;
typedef struct { int value; } LARGE_INTEGER;
#define PASSIVE_LEVEL 0
#define STATUS_SUCCESS 0
#define KeGetCurrentIrql() irql
#define KeWaitForSingleObject(lock,why,mode,alert,timeout) take_lock(timeout)
#define KeReleaseMutex(lock,wait) release_lock()
static unsigned irql, locked, contended;
static ULONGLONG ticks;
static A740_BO *publish;
static int take_lock(LARGE_INTEGER *timeout) {
    assert(!irql && !locked);
    if (timeout && contended) return 1;
    locked=1; return 0;
}
static void release_lock(void) { assert(locked); locked=0; }
static int MsmExplicitProducer(int *d, ULONG h, ULONG sz, ULONG w, int pin, int untracked) {
    return *d && h && sz && w && !pin && !untracked;
}
static ULONGLONG KeQueryInterruptTime(void) { return ticks; }
static int HwWedged(void) { return 0; }
static void MsmSleepUs(ULONG us) {
    assert(!locked); ticks+=us*10u;
    if (publish) { publish->LastWriteFence=888; publish->SubmitPins=0; publish=NULL; }
}
static int HwWaitFenceEx(ULONG f, ULONG ms, int reset) {
    assert(!locked && ms && !reset); ticks+=10000;
    return HwWaitFence(f,2000);
}
'''
CASES = r'''
static int extend(ULONG irq, ULONG retry) {
    return A740HangcheckShouldExtend(185328,185328,0x899,0x899,0x2780000,0x2780000,
        0,0,0,38642191,0xe19007,irq,0,retry);
}
int main(void) {
    int fault=A740TranslationFault(0x800000,0x80000402);
    assert(fault && !A740TranslationFault(0x800000,0x400));
    assert(!A740TranslationFault(0x100000,0x80000402));
    for (unsigned i=0; i<3; ++i) {
        assert(extend(0,i)); /* original busy-only false progress */
        assert(!extend(A740HangcheckErrors(0x800000,0),i));
        assert(!extend(A740HangcheckErrors(0,fault),i)); /* ISR + FSR cleared */
    }
    assert(extend(A740HangcheckErrors(0,0),0)); /* fresh generation */
    assert(!extend(0,3));
    A740_AS a={{185340,0,185334,0}}, b={{0,185335,185333,0}};
    A740_BO_VMA x={{NULL},&a}, y={{NULL},&b};
    A740_BO bo={0};
    bo.Vmas.Flink=&x.Link; x.Link.Flink=&y.Link; y.Link.Flink=&bo.Vmas;
    bo.LastFence=185340;
    retired[num_retired++]=185340;
    assert(BoPendingFenceLocked(&bo)==185335 || BoPendingFenceLocked(&bo)==185334);
    BO_FENCES set={0};
    CollectBoFencesLocked(&set,&bo);
    assert(set.Ring[2]==185334);
    a.fence[2]=185400; /* future work cannot extend this snapshot */
    assert(DrainFences(&set) && n==2 && seen[0]==185335 && seen[1]==185334);
    assert(BoPendingFenceLocked(&bo)==185400);
    failed=185400;
    assert(!DrainAsFences(&a));
    failed=0;
    assert(DrainAsFences(&a));
    b.fence[2]=0;
    assert(!BoPendingFenceLocked(&bo));
    bo.OwnerAsid=7; bo.ActiveAsids[3]=9;
    BO_FENCES ids={0}; CollectBoFencesLocked(&ids,&bo);
    assert(DrainFences(&ids) && seen[n-2]==1007 && seen[n-1]==1009);
    set=(BO_FENCES){0}; a.fence[2]=0xfffffffeu; b.fence[2]=2u;
    CollectAsFences(&set,&a); CollectAsFences(&set,&b);
    assert(set.Ring[2]==2u);
    A740_ALLOCATION al={&bo,1};
    bo.Handle=1; bo.Size=100; bo.SubmitPins=1; bo.LastWriteFence=185340;
    BOOLEAN pin=0;
    assert(!MsmScanoutFence(&al,&pin) && pin && !MsmTryPresentReady(&al));
    assert(!MsmWaitPresentReady(&al,1) && ticks==10000 && !locked);
    publish=&bo;
    assert(MsmWaitPresentReady(&al,5) && seen[n-1]==888 && !locked);
    irql=2;
    assert(MsmTryPresentReady(&al));
    bo.UntrackedAccess=1;
    assert(!MsmTryPresentReady(&al)); /* no guessing from the newest fence */
    irql=0; contended=1; assert(!MsmTryPresentReady(&al)); contended=0;
    a.fence[0]=910; a.fence[2]=909; b.fence[2]=0;
    assert(!MsmTryPresentReady(&al));
    failed=909; assert(!MsmWaitPresentReady(&al,10) && !locked);
    assert(seen[n-2]==910 && seen[n-1]==909);
    failed=0; assert(MsmWaitPresentReady(&al,10) && MsmTryPresentReady(&al));
    puts("PASS: unpublished stamps, pin timeout, lock contention, DIRQL deferral and copy waits");
    puts("PASS: translation fault, cleared IRQ, legitimate progress, four FIFO drains, wrap and wait failure");
    return 0;
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kmd', type=Path)
    parser.add_argument('cc')
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    src = args.kmd / 'src'
    msm = (src / 'msm.c').read_text(encoding='utf-8')
    start = msm.index('typedef struct {', msm.index('/* Fence numbers are global'))
    end = msm.index('static VOID MsmSleepUs', start)
    with tempfile.TemporaryDirectory() as tmp:
        test, exe = Path(tmp) / 'fault.c', Path(tmp) / 'fault.exe'
        present = msm[msm.index('static ULONG MsmReadPresentFence'):msm.index('/* Lazy KernelVa')]
        test.write_text(STUBS + msm[start:end] + present + CASES, encoding='utf-8')
        flags = ['-fsanitize=address,undefined'] if args.sanitize else []
        subprocess.run([args.cc, '-O1', '-Wall', '-Wextra', '-Werror', *flags,
                        '-I', src, test, src / 'a740_sched.c', '-o', exe], check=True)
        subprocess.run([exe], check=True, timeout=15)


if __name__ == '__main__':
    main()
