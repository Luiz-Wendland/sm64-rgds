// SPDX-License-Identifier: GPL-3.0-or-later
/* BananaOS owns lid/power and SIGSTOP. React at the next frame boundary,
 * never call SDL, GL, malloc or save code from a signal handler. */
#ifdef BANANA_SECOND_SCREEN
#define _POSIX_C_SOURCE 200809L
#include <signal.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>
_Static_assert(ATOMIC_INT_LOCK_FREE==2,"signal flags must be lock-free");
enum { WAKE=1,QUIT=2 };
static atomic_int continued,terminate;
static uint64_t last_boot_delta;
static int boot_valid,initialized;
static void runtime_signal(int sig){
    if(sig==SIGCONT)atomic_store_explicit(&continued,1,memory_order_relaxed);
    else atomic_store_explicit(&terminate,1,memory_order_relaxed);
}
static uint64_t clock_ns(clockid_t id){
    struct timespec ts;
    if(clock_gettime(id,&ts)||ts.tv_sec<0)return 0;
    return (uint64_t)ts.tv_sec*UINT64_C(1000000000)+ts.tv_nsec;
}
static int observe_suspend(uint64_t mono,uint64_t boot){
    if(!mono||boot<mono)return 0;
    uint64_t delta=boot-mono;
    int wake=boot_valid&&delta>last_boot_delta&&delta-last_boot_delta>UINT64_C(200000000);
    last_boot_delta=delta;boot_valid=1;return wake;
}
void banana_runtime_init(void){
    if(initialized)return;
    initialized=1;
    struct sigaction sa={0};sa.sa_handler=runtime_signal;sigemptyset(&sa.sa_mask);
    sa.sa_flags=SA_RESTART;
    const int sigs[]={SIGCONT,SIGTERM,SIGINT,SIGHUP};
    for(unsigned i=0;i<sizeof sigs/sizeof sigs[0];i++)
        if(sigaction(sigs[i],&sa,NULL))perror("BANANA-LIFE sigaction");
    uint64_t mono=clock_ns(CLOCK_MONOTONIC);
#ifdef CLOCK_BOOTTIME
    observe_suspend(mono,clock_ns(CLOCK_BOOTTIME));
#else
    (void)mono;
#endif
}
unsigned banana_runtime_poll(void){
    unsigned flags=atomic_load_explicit(&terminate,memory_order_relaxed)?QUIT:0;
    if(atomic_exchange_explicit(&continued,0,memory_order_relaxed))flags|=WAKE;
#ifdef CLOCK_BOOTTIME
    uint64_t mono=clock_ns(CLOCK_MONOTONIC);
    if(observe_suspend(mono,clock_ns(CLOCK_BOOTTIME)))flags|=WAKE;
#endif
    return flags;
}
#endif
