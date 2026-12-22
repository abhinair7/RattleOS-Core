#ifndef RATTLEOS_ABI_H
#define RATTLEOS_ABI_H
#include <stdint.h>
#include <stddef.h>
enum { ROS_HEADER_BYTES=40, ROS_REQUEST=1, ROS_REPLY=4 };
static inline void ros_store(uint8_t *p, uint64_t value, size_t width) {
    for (size_t i=0; i<width; ++i) { p[i]=(uint8_t)value; value>>=8; }
}
static inline uint64_t ros_load(const uint8_t *p, size_t width) {
    uint64_t value=0;
    while (width) value=(value<<8)|p[--width];
    return value;
}
static inline int ros_request(uint8_t *out,size_t cap,uint64_t id,uint64_t boot,
                              uint64_t op,const uint64_t *args,size_t count) {
    if (!out || cap<112 || !boot || !id || count>8 || (!args && count)) return 0;
    ros_store(out,0x0001000131534f52ULL,8);
    ros_store(out+8,id,8);
    ros_store(out+16,0,8);
    ros_store(out+24,boot,8);
    ros_store(out+32,72,8);
    ros_store(out+40,op,8);
    for (size_t i=0;i<8;++i) ros_store(out+48+i*8,i<count?args[i]:0,8);
    return 112;
}
static inline int ros_reply(const uint8_t *in,size_t n,uint64_t id,uint64_t boot,uint64_t *out){
    if(!in || !out || n!=48 || id==0 || boot==0 || ros_load(in,8)!=0x0004000131534f52ULL ||
       ros_load(in+8,8)!=id || ros_load(in+16,8)!=0 || ros_load(in+24,8)!=boot ||
       ros_load(in+32,8)!=8) return 0;
    *out=ros_load(in+40,8);
    return 1;
}
#endif
