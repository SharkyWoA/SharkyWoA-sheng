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
typedef struct { ULONG LastFence; USHORT OwnerAsid; LONG ActiveAsids[4]; LIST_ENTRY Vmas; } A740_BO;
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
        test.write_text(STUBS + msm[start:end] + CASES, encoding='utf-8')
        flags = ['-fsanitize=address,undefined'] if args.sanitize else []
        subprocess.run([args.cc, '-O1', '-Wall', '-Wextra', '-Werror', *flags,
                        '-I', src, test, src / 'a740_sched.c', '-o', exe], check=True)
        subprocess.run([exe], check=True, timeout=15)


if __name__ == '__main__':
    main()
