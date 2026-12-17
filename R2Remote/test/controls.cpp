#include "../src/controls.hpp"
#include <cassert>
#include <cstring>

int main(){
    Inputs r;
    auto frame=r.frame(1);
    assert(!memcmp(frame.data(),"Art-Net",8) && frame[8]==0 && frame[9]==0x50);
    assert(frame[11]==14 && frame[12]==1 && frame[14]==1 && frame[17]==6);
    for(int i=18;i<24;i++)assert(!frame[i]);
    r.turn(60);
    assert(r.frame(2)[20]==255);
    r.press();
    r.selected=1;
    r.turn(25);
    for(int i=0;i<1000;i++){
        frame=r.frame(1+i%255);
        assert(frame[18]==255 && frame[19]==112 && frame[20]==30);
        assert(!frame[21] && frame[22]==127 && !frame[23]);
    }
    r.press();assert(!r.frame(1)[22]);
    r.press();assert(r.frame(1)[22]==127);
    r.turn(-100);assert(!r.level[1]);
    r.clear();
    assert(!r.level[0] && !r.level[1] && !r.muted);
}
