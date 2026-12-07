// Optional Linux-only validation shim. Measure native IO issued by the current thread.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <time.h>
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

struct counters { long calls, bytes, nanos, writes, write_bytes, write_nanos, syncs, sync_nanos; };
static __thread struct counters local;
static struct stat target;
static int matched_device;
static ssize_t (*real_pread)(int,void *,size_t,off_t);
static ssize_t (*real_pread64)(int,void *,size_t,off64_t);
static ssize_t (*real_pwrite)(int,const void *,size_t,off_t);
static ssize_t (*real_pwrite64)(int,const void *,size_t,off64_t);
static int (*real_fsync)(int),(*real_fdatasync)(int);

__attribute__((constructor)) static void load(void) {
    const char *path=getenv("FIT_FILE_CALLS_TARGET");
    if(path && stat(path,&target)==0) matched_device=1;
    real_pread=dlsym(RTLD_NEXT,"pread"); real_pread64=dlsym(RTLD_NEXT,"pread64");
    real_pwrite=dlsym(RTLD_NEXT,"pwrite"); real_pwrite64=dlsym(RTLD_NEXT,"pwrite64");
    real_fsync=dlsym(RTLD_NEXT,"fsync"); real_fdatasync=dlsym(RTLD_NEXT,"fdatasync");
}
static long now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec*1000000000L+t.tv_nsec;
}
static int tracked(int fd) {
    struct stat st;
    return matched_device && fstat(fd,&st)==0 && st.st_dev==target.st_dev && st.st_ino==target.st_ino;
}
#define READ_FN(NAME,OFFSET) ssize_t NAME(int fd,void *buf,size_t n,OFFSET pos) { \
    if(!tracked(fd))return real_##NAME(fd,buf,n,pos); \
    long start=now(); ssize_t r=real_##NAME(fd,buf,n,pos); int saved=errno; \
    local.calls++; if(r>0)local.bytes+=r; local.nanos+=now()-start; errno=saved; return r; }
#define WRITE_FN(NAME,OFFSET) ssize_t NAME(int fd,const void *buf,size_t n,OFFSET pos) { \
    if(!tracked(fd))return real_##NAME(fd,buf,n,pos); \
    long start=now(); ssize_t r=real_##NAME(fd,buf,n,pos); int saved=errno; \
    local.writes++; if(r>0)local.write_bytes+=r; local.write_nanos+=now()-start; errno=saved; return r; }
#define SYNC_FN(NAME) int NAME(int fd) { if(!tracked(fd))return real_##NAME(fd); long start=now();int r=real_##NAME(fd);int saved=errno; \
    local.syncs++;local.sync_nanos+=now()-start;errno=saved;return r; }
READ_FN(pread,off_t)
READ_FN(pread64,off64_t)
WRITE_FN(pwrite,off_t)
WRITE_FN(pwrite64,off64_t)
SYNC_FN(fsync)
SYNC_FN(fdatasync)
void fit_file_calls(struct counters *out) { *out=local; }
