#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Compile actual source queue writer and encoder/decoder; compare original/candidate."""
from pathlib import Path
import subprocess,sys,tempfile
root=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
mode=sys.argv[2] if len(sys.argv)>2 else "candidate"
assert mode in ("baseline","candidate")
s=(root/"platform/bt.c").read_text()
a=s.index("static void bt_midi_out(")
b=s.index("\n}",a)+2
fn=s[a:b]
pre=r'''
#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
#include "ble_midi.h"
#define BQ 64u
#define RING_PUBLISH() do {} while(0)
static struct { uint32_t pkt; uint16_t ms; } bt_out[BQ];
static volatile uint32_t bo_w,bo_r;
static uint8_t bt_live=1;
'''
body=r'''
static uint16_t got;
static unsigned seen;
static uint32_t gotpkt;
static void sink(void *ctx,uint32_t pkt,uint16_t ts){(void)ctx;got=ts;gotpkt=pkt;++seen;}
static void event(uint32_t pkt,uint32_t ms,uint32_t expected) {
    assert(bo_w==bo_r);
    bt_midi_out(pkt,ms);
    assert(bo_w==bo_r+1);
    assert(bt_out[bo_r%BQ].pkt==pkt && bt_out[bo_r%BQ].ms==(uint16_t)expected);
    struct ble_midi_enc e={0};
    struct ble_midi_dec d={0};
    uint8_t buf[20];
    ble_midi_enc_begin(&e,buf,sizeof buf);
    assert(ble_midi_enc_add(&e,pkt,bt_out[bo_r%BQ].ms)==1);
    seen=0;
    assert(ble_midi_dec(&d,buf,ble_midi_enc_len(&e),sink,0)==1);
    assert(seen==1 && got==(expected&8191u) && (gotpkt&0xffffffu)==(pkt&0xffffffu));
    ++bo_r;
}
#define F8 0xf80fu
int main(int argc,char **argv){
    assert(argc==2);
    const char *which=argv[1];
    if(!strcmp(which,"first")){
        for(unsigned i=0;i<48;i++) {
            uint32_t t=40000+i*21;
            event(F8,t,CANDIDATE?t:0);
        }
        event(F8,65536,CANDIDATE?65536:0);
        event(F8,65557,65557);
    } else if(!strcmp(which,"idle")){
        event(F8,1000,1000);
        event(F8,33767,33767);
        event(F8,66535,CANDIDATE?66535:33767);
        event(F8,66556,CANDIDATE?66556:33767);
    } else if(!strcmp(which,"wrap16")){
        for(unsigned i=0;i<4096;i++){
            uint32_t t=32760+i*21;
            event(F8,t,t);
        }
    } else if(!strcmp(which,"wrap32")){
        uint32_t t=0xfffffff0u;
        event(F8,t,CANDIDATE?t:0);
        event(F8,t+21u,t+21u);
        event(F8,t+42u,t+42u);
    } else if(!strcmp(which,"mixed")){
        event(0xfa0fu,100,100);
        event(F8,100,100);
        event(0x003c9009u,105,105);
        event(F8,103,105);
        event(F8,128,128);
        event(0xfc0fu,149,149);
        bt_live=0;bt_midi_out(F8,170);assert(bo_w==bo_r);
        bt_live=1;event(F8,191,191);
    } else if(!strcmp(which,"full")){
        for(unsigned i=0;i<BQ;i++)bt_midi_out(F8,100+i);
        assert(bo_w-bo_r==BQ);
        bt_midi_out(F8,1000);assert(bo_w-bo_r==BQ);
        bo_r=bo_w;
        event(F8,999,1000);
    } else assert(0);
    printf("PASS: %s (%s)\n",which,CANDIDATE?"candidate":"baseline");
}
'''
with tempfile.TemporaryDirectory() as d:
    src=Path(d)/"test.c";exe=Path(d)/"test"
    src.write_text("#define CANDIDATE "+str(int(mode=="candidate"))+"\n"+pre+fn+body)
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror","-I",str(root/"platform/ble"),
                    str(src),str(root/"platform/ble/ble_midi.c"),"-o",str(exe)],check=True)
    for name in ("first","idle","wrap16","wrap32","mixed","full"):
        subprocess.run([str(exe),name],check=True)
