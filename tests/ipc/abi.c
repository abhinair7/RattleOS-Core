#include <stdio.h>
#include <assert.h>
#include "../../x86_bindings/abi.h"
int main(void) {
    uint8_t packet[112];
    uint64_t args[]={7,100},result=0;
    assert(!ros_request(packet,111,1,7,64,args,2));
    assert(ros_request(packet,112,1,7,64,args,2)==112);
    if(fwrite(packet,1,112,stdout)!=112) return 1;
    packet[6]=4;
    packet[32]=8;
    assert(ros_reply(packet,48,1,7,&result)&&result==64);
    assert(!ros_reply(packet,47,1,7,&result));
    assert(!ros_reply(packet,48,2,7,&result));
    return 0;
}
