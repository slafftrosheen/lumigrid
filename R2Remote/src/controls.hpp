#pragma once
#include <algorithm>
#include <array>
#include <cstdint>

struct Inputs {
    uint8_t level[2]{};
    unsigned selected=0, palette=0;
    bool muted=false;
    void turn(int detents) {
        auto &v=level[selected];
        v=std::clamp(int(v)+detents*2,0,100);
    }
    void press(){
        if(selected) muted=!muted;
        else palette=(palette+1)%4;
    }
    void clear(){ level[0]=level[1]=0; muted=false; }
    // Unicast ArtDMX. Universe 1, wash RGBW on slots 1..4 and PWM on 5.
    std::array<uint8_t,24> frame(uint8_t seq) const {
        constexpr uint8_t colors[][3]={{0,155,255},{255,112,30},{180,40,255},{255,255,255}};
        std::array<uint8_t,24> packet={'A','r','t','-','N','e','t',0,0,0x50,0,14,seq,0,1,0,0,6};
        for(int i=0;i<3;i++) packet[18+i]=colors[palette][i]*level[0]/100;
        packet[22]=muted?0:255*level[1]/100;
        return packet;
    }
};
