// SPDX-License-Identifier: GPL-3.0-or-later
/* Atomic same-directory replacement; never truncate the current save. */
#ifdef BANANA_SECOND_SCREEN
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/stat.h>
void banana_sync_parent(const char *path){
    char *copy=strdup(path);if(!copy)return;
    char *slash=strrchr(copy,'/');
    const char *dir=".";
    if(slash){if(slash==copy)slash[1]=0;else *slash=0;dir=copy;}
    int fd=open(dir,O_RDONLY|O_DIRECTORY|O_CLOEXEC);
    if(fd>=0){
        if(fsync(fd)&&errno!=EINVAL&&errno!=ENOTSUP&&errno!=EBADF)
            fprintf(stderr,"BANANA-SAVE: directory sync failed: %s\n",strerror(errno));
        close(fd);
    }else fprintf(stderr,"BANANA-SAVE: parent open failed: %s\n",strerror(errno));
    free(copy);
}
FILE *banana_save_open(const char *path,char **temporary){
    *temporary=NULL;
    if(!path||!*path)return NULL;
    size_t n=strlen(path);
    char *tmp=malloc(n+sizeof ".XXXXXX");if(!tmp)return NULL;
    memcpy(tmp,path,n);memcpy(tmp+n,".XXXXXX",sizeof ".XXXXXX");
    int fd=mkstemp(tmp);if(fd<0){free(tmp);return NULL;}
    FILE *f=fdopen(fd,"wb");
    if(!f){close(fd);unlink(tmp);free(tmp);return NULL;}
    *temporary=tmp;return f;
}
int banana_save_finish(FILE *f,char *temporary,const char *path,int commit){
    if(!f||!temporary)return 0;
    int ok=commit&&!ferror(f)&&fflush(f)==0&&fsync(fileno(f))==0;
    if(fclose(f))ok=0;
    if(ok&&rename(temporary,path)==0)banana_sync_parent(path);
    else{ok=0;unlink(temporary);fprintf(stderr,"BANANA-SAVE: preserved previous %s\n",path);}
    free(temporary);return ok;
}
int banana_save_bytes(const char *path,const void *data,size_t size){
    char *tmp;FILE *f=banana_save_open(path,&tmp);
    if(!f)return 0;
    int ok=fwrite(data,1,size,f)==size;
    return banana_save_finish(f,tmp,path,ok);
}
#endif
