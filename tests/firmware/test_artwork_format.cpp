#include "ArtworkFormat.h"
#include <cassert>
#include <cstring>
#include <iostream>
int main() {
    using namespace ArtworkFormat;
    Header h{};
    uint8_t b[] = {'S','V','P','1',2,1,0xF4,1};
    assert(parse(b, 9612, h) && h.count==2 && h.boop && h.duration==500);
    assert(!parse(b, 9611, h));
    b[4]=1; assert(!parse(b,4812,h)); b[4]=2;
    b[5]=2; assert(!parse(b,9612,h)); b[5]=0;
    b[6]=0; b[7]=0; assert(!parse(b,9612,h));
    const char* vector="123456789";
    assert((update(0xffffffffu,reinterpret_cast<const uint8_t*>(vector),strlen(vector)) ^ 0xffffffffu)==0xcbf43926u);
    assert(rgb565(0)==0 && rgb565(255)==65535 && rgb565(0xe0)==0xf800 && rgb565(0x1c)==0x07e0 && rgb565(3)==0x001f);
    std::cout << "Artwork header, CRC and color tests passed\n";
}
