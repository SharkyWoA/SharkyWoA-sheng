/* Native Windows ARM64 diagnostic for sheng. Build with llvm-mingw:
 * aarch64-w64-mingw32-clang -O2 -Wall -Wextra -Werror WinShengCpuVerify.c -o WinShengCpuVerify.exe -lpowrprof
 * Short active windows only. Never write a vote, enable counters or load a driver.
 */
#include <windows.h>
#include <powrprof.h>
#include <stdio.h>
#include <stdint.h>

#define GET_STATUS 0x80002000u
#define PRIME 7
#define WINDOWS 16

typedef struct {
    LONG temperature;
    DWORD zone, count[4], level[4], khz[4];
} Status;
_Static_assert(sizeof(Status) == 56, "SM8550Perf GET_STATUS ABI");

static int sample(HANDLE driver, Status *s) {
    DWORD size = 0;
    if (!DeviceIoControl(driver, GET_STATUS, NULL, 0, s, sizeof(*s), &size, NULL) ||
        size != sizeof(*s) || !s->count[3] || s->count[3] > 40 ||
        s->level[3] >= s->count[3] || s->khz[3] == 0 || s->khz[3] > 3187200 ||
        s->temperature <= 0 || s->temperature >= 90000 || s->zone) {
        fputs("Stop: invalid status, thermal mitigation or high sensor temperature.\n", stderr);
        return 0;
    }
    return 1;
}

static LONG WINAPI unsupported(EXCEPTION_POINTERS *e) {
    DWORD code = e->ExceptionRecord->ExceptionCode;
    if (code == EXCEPTION_ILLEGAL_INSTRUCTION || code == EXCEPTION_PRIV_INSTRUCTION) {
        fputs("The OS does not permit user-mode cycle counting.\n", stderr);
        ExitProcess(4);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

static uint64_t cycles(void) {
    uint64_t result;
    __asm__ volatile("isb; mrs %0, PMCCNTR_EL0; isb" : "=r"(result) :: "memory");
    return result;
}

static int run(HANDLE driver) {
    LARGE_INTEGER freq, begin, now;
    // PROCESSOR_POWER_INFORMATION is absent in some MinGW headers.
    struct { ULONG Number, MaxMhz, CurrentMhz, MhzLimit, MaxIdleState, CurrentIdleState; } info[8];
    if (CallNtPowerInformation(ProcessorInformation, NULL, 0, info, sizeof(info)) ||
        info[PRIME].Number != PRIME || !QueryPerformanceFrequency(&freq) ||
        !SetThreadAffinityMask(GetCurrentThread(), 1u << PRIME)) return 2;
    printf("Windows PPM CPU 7 max: %lu MHz\n", info[PRIME].MaxMhz);
    puts("window,temperature_C,request_start_MHz,request_end_MHz,cycles_per_us");
    unsigned valid = 0;
    double best = 0;
    for (int i = 0; i < WINDOWS; i++) {
        Status a,b;
        if (!sample(driver, &a) || GetCurrentProcessorNumber() != PRIME) return 3;
        QueryPerformanceCounter(&begin);
        uint64_t start = cycles();
        do {
            for (int j=0; j<256; ++j) __asm__ volatile("nop");
            QueryPerformanceCounter(&now);
        } while (now.QuadPart - begin.QuadPart < freq.QuadPart/100);
        uint64_t end = cycles();
        QueryPerformanceCounter(&now);
        if (GetCurrentProcessorNumber() != PRIME || !sample(driver, &b)) return 3;
        double seconds = (double)(now.QuadPart - begin.QuadPart)/freq.QuadPart;
        if (seconds <= 0 || seconds > 0.015 || end <= start) continue;
        double mhz = (double)(end-start) / seconds / 1e6;
        if (mhz > 3250 || mhz < 100) continue;  /* reset or unavailable */
        printf("%d,%.1f,%.1f,%.1f,%.2f\n", i+1, b.temperature/1000.,
               a.khz[3]/1000., b.khz[3]/1000., mhz);
        if (a.khz[3] == 3187200 && b.khz[3] == 3187200) {
            valid++;
            if (mhz > best) best = mhz;
        }
    }
    if (!valid) { puts("No valid window with peak requests at both ends."); return 5; }
    printf("Peak request at both ends: %u windows, best interval average %.2f MHz\n", valid, best);
    return 0;
}

int main(void) {
    if (GetActiveProcessorCount(ALL_PROCESSOR_GROUPS) != 8) return 1;
    HANDLE driver = CreateFileW(L"\\\\.\\SM8550Perf", GENERIC_READ,
        FILE_SHARE_READ|FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    if (driver == INVALID_HANDLE_VALUE) { fputs("SM8550Perf unavailable.\n", stderr); return 1; }
    SetUnhandledExceptionFilter(unsupported);
    int rc = run(driver);
    CloseHandle(driver);
    return rc;
}
