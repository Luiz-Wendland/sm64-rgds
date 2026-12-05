// Bottom panel of the Anbernic RG DS under bananaOS: shows an RGBA picture on DSI-1 through a DRM dumb buffer.
// (From uzdoom-bananaos, GPL-3.0-or-later; C version, top-down input.)
// The DRM device is the one SDL's KMSDRM video driver already holds open (found through /proc/self/fd), the
// panel gets its own free CRTC. Same idea as the ScummVM second-screen shim (GPL-3.0-or-later).
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <errno.h>
#include <unistd.h>
#include <xf86drm.h>
#include <xf86drmMode.h>
#include "banana_menu.h"

#define BLOG(...) do { fprintf(stderr, "BANANA-BOTTOM: " __VA_ARGS__); fputc('\n', stderr); fflush(stderr); } while (0)

static struct Bottom {
    uint32_t handle,fb,connector,crtc;
    int fd;uint32_t pitch;size_t size;uint8_t *px;
    int W,H,ok;
} B={.fd=-1};

/* Own a duplicate of SDL's existing file description, not another DRM
 * master. The duplicate prevents a recycled integer fd from destroying
 * objects belonging to a different client. Release it before SDL exits. */
void banana_bottom_close(void)
{
    struct Bottom old=B;B=(struct Bottom){.fd=-1};
    if(old.px)munmap(old.px,old.size);
    if(old.fd<0)return;
    if(old.fb&&drmModeRmFB(old.fd,old.fb))
        BLOG("remove owned FB %u failed: %s",old.fb,strerror(errno));
    if(old.handle){
        struct drm_mode_destroy_dumb dd={0};dd.handle=old.handle;
        if(drmIoctl(old.fd,DRM_IOCTL_MODE_DESTROY_DUMB,&dd))
            BLOG("destroy owned dumb buffer failed: %s",strerror(errno));
    }
    close(old.fd);
}
int banana_bottom_resume(void)
{
    if(!B.ok)return 0;
    drmModeConnector *conn=drmModeGetConnector(B.fd,B.connector);
    drmModeEncoder *enc=conn&&conn->encoder_id?drmModeGetEncoder(B.fd,conn->encoder_id):NULL;
    drmModeCrtc *crtc=drmModeGetCrtc(B.fd,B.crtc);
    int valid=conn&&conn->connection==DRM_MODE_CONNECTED&&enc&&enc->crtc_id==B.crtc&&
        crtc&&crtc->mode_valid&&crtc->buffer_id==B.fb&&
        crtc->mode.hdisplay==B.W&&crtc->mode.vdisplay==B.H;
    if(crtc)drmModeFreeCrtc(crtc);
    if(enc)drmModeFreeEncoder(enc);
    if(conn)drmModeFreeConnector(conn);
    if(!valid){BLOG("resume: lower scanout changed; releasing owned buffer");banana_bottom_close();}
    else BLOG("resume: lower scanout retained; force repaint");
    return valid;
}

/* Do not acquire DRM master or touch the upper connector. Try only card
 * descriptors already opened by the process, and clean up every failed
 * allocation before considering another descriptor or later retry. */
static int bottom_try_fd(int borrowed,int want,int *w,int *h)
{
    int fd=fcntl(borrowed,F_DUPFD_CLOEXEC,3);
    if(fd<0)return 0;
    drmModeRes *res=drmModeGetResources(fd);
    if(!res){close(fd);return 0;}
    drmModeConnector *conn=NULL;
    struct drm_mode_create_dumb cd={0};
    uint32_t fb=0;
    void *m=MAP_FAILED;
    int success=0;
    if(res->count_crtcs<=0||res->count_crtcs>32)goto out;
    for(int i=0;i<res->count_connectors;i++){
        drmModeConnector *c=drmModeGetConnector(fd,res->connectors[i]);
        if(!c)continue;
        if(c->connector_type==16&&(int)c->connector_type_id==want&&
           c->connection==DRM_MODE_CONNECTED&&c->count_modes>0){conn=c;break;}
        drmModeFreeConnector(c);
    }
    if(!conn)goto out;
    drmModeModeInfo mode=conn->modes[0];
    int W=mode.hdisplay,H=mode.vdisplay;
    if(W<=0||H<=0||W>8192||H>8192)goto out;
    uint32_t conn_id=conn->connector_id,busy=0,possible=0,cur=0;
    for(int i=0;i<res->count_connectors;i++){
        if(res->connectors[i]==conn_id)continue;
        drmModeConnector *c=drmModeGetConnector(fd,res->connectors[i]);
        if(!c)continue;
        if(c->encoder_id){
            drmModeEncoder *en=drmModeGetEncoder(fd,c->encoder_id);
            if(en){
                for(int k=0;k<res->count_crtcs;k++)
                    if(res->crtcs[k]==en->crtc_id)busy|=1u<<k;
                drmModeFreeEncoder(en);
            }
        }
        drmModeFreeConnector(c);
    }
    for(int i=0;i<conn->count_encoders;i++){
        drmModeEncoder *en=drmModeGetEncoder(fd,conn->encoders[i]);
        if(!en)continue;
        possible|=en->possible_crtcs;
        if(conn->encoder_id==en->encoder_id)cur=en->crtc_id;
        drmModeFreeEncoder(en);
    }
    uint32_t crtc=0;
    for(int k=0;k<res->count_crtcs&&!crtc;k++)
        if((possible&(1u<<k))&&!(busy&(1u<<k))&&cur==res->crtcs[k])crtc=res->crtcs[k];
    for(int k=0;k<res->count_crtcs&&!crtc;k++)
        if((possible&(1u<<k))&&!(busy&(1u<<k)))crtc=res->crtcs[k];
    if(!crtc){BLOG("no free CRTC for DSI-%d",want);goto out;}
    BLOG("fd %d connector %u crtc %u mode %dx%d",fd,conn_id,crtc,W,H);
    cd.width=W;cd.height=H;cd.bpp=32;
    if(drmIoctl(fd,DRM_IOCTL_MODE_CREATE_DUMB,&cd)){BLOG("create dumb failed");goto out;}
    if(cd.pitch<(uint32_t)W*4||cd.pitch%4||cd.size<(uint64_t)cd.pitch*(unsigned)H||cd.size>128u*1024u*1024u){
        BLOG("invalid dumb buffer extent");goto out;
    }
    uint32_t handles[4]={cd.handle,0,0,0},pitches[4]={cd.pitch,0,0,0},offsets[4]={0,0,0,0};
    if(drmModeAddFB2(fd,W,H,0x34324258,handles,pitches,offsets,&fb,0)&&
       drmModeAddFB2(fd,W,H,0x34324241,handles,pitches,offsets,&fb,0)){
        BLOG("addfb2 failed");goto out;
    }
    struct drm_mode_map_dumb md={0};md.handle=cd.handle;
    if(drmIoctl(fd,DRM_IOCTL_MODE_MAP_DUMB,&md)){BLOG("map dumb failed");goto out;}
    m=mmap(NULL,(size_t)cd.size,PROT_READ|PROT_WRITE,MAP_SHARED,fd,md.offset);
    if(m==MAP_FAILED){BLOG("mmap failed");goto out;}
    memset(m,0,(size_t)cd.size);
    uint32_t cids[1]={conn_id};
    if(drmModeSetCrtc(fd,crtc,fb,0,0,cids,1,&mode)){BLOG("setcrtc failed");goto out;}
    B.handle=cd.handle;B.fb=fb;B.connector=conn_id;B.crtc=crtc;
    B.fd=fd;B.pitch=cd.pitch;B.size=(size_t)cd.size;
    B.px=m;B.W=W;B.H=H;B.ok=1;
    *w=W;*h=H;success=1;
    BLOG("running: %dx%d pitch %u",W,H,B.pitch);
out:
    if(!success){
        if(m!=MAP_FAILED)munmap(m,(size_t)cd.size);
        if(fb)drmModeRmFB(fd,fb);
        if(cd.handle){struct drm_mode_destroy_dumb dd={0};dd.handle=cd.handle;
            drmIoctl(fd,DRM_IOCTL_MODE_DESTROY_DUMB,&dd);}
        close(fd);
    }
    if(conn)drmModeFreeConnector(conn);
    drmModeFreeResources(res);
    return success;
}

int banana_bottom_open(int *w,int *h)
{
    if(B.ok){*w=B.W;*h=B.H;return 1;}
    const char *top=getenv("SDL_KMSDRM_FIRST"),*e=getenv("BANANA_PANEL_ID");
    int want=top&&!strcmp(top,"DSI-1")?2:1;
    if(e){
        if(!strcmp(e,"1"))want=1;
        else if(!strcmp(e,"2"))want=2;
        else{BLOG("invalid BANANA_PANEL_ID");return 0;}
    }
    if(top&&((want==1&&!strcmp(top,"DSI-1"))||(want==2&&!strcmp(top,"DSI-2")))){
        BLOG("refusing to use the upper panel DSI-%d",want);return 0;
    }
    char path[64],buf[256];
    for(int fd=3;fd<256;fd++){
        snprintf(path,sizeof path,"/proc/self/fd/%d",fd);
        ssize_t n=readlink(path,buf,sizeof buf-1);
        if(n<=0)continue;
        buf[n]=0;
        if(!strncmp(buf,"/dev/dri/card",13)&&bottom_try_fd(fd,want,w,h))return 1;
    }
    BLOG("no usable DSI-%d on existing DRM descriptors",want);
    return 0;
}

/* Pure scaling helper, separately tested with pitched buffers. */
uint64_t banana_scale_delta(uint8_t *dst,int dw,int dh,uint32_t pitch,
                            const uint8_t *src,int sw,int sh,const uint8_t *previous);

/* No new DRM master, page-flip events, or synchronous vblank waits. Write
 * only changed source spans mapped to physical rows. This reduces writes
 * to the live scanout buffer but does not guarantee tear-free scanout. */
uint64_t banana_bottom_present(const uint8_t *rgba,int w,int h,const uint8_t *previous)
{
    if(!B.ok)return 0;
    uint64_t bytes=banana_scale_delta(B.px,B.W,B.H,B.pitch,rgba,w,h,previous);
    if(bytes&&banana_profile_enabled)banana_profile_bottom_write(bytes);
    return bytes;
}
