// R2 A0 engineering firmware. Empty local settings leave the radio disabled.
#include "controls.hpp"
#include <cstdio>
#include <cstring>
#include <atomic>
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_vendor.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "lwip/sockets.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#if __has_include("local.h")
#include "local.h"
#else
#define R2_SSID ""
#define R2_PASS ""
#define R2_IP ""
#endif
static std::atomic<bool> connected{false}, resetRequested{false};
static esp_lcd_panel_handle_t screen;
static esp_lcd_panel_io_handle_t bus;
static void link(void*,esp_event_base_t base,int32_t id,void*){
    if(base==IP_EVENT && id==IP_EVENT_STA_GOT_IP){connected=true;return;}
    if(base==WIFI_EVENT && (id==WIFI_EVENT_STA_START || id==WIFI_EVENT_STA_DISCONNECTED)){
        connected=false;
        resetRequested=true;
        esp_wifi_connect();
    }
}
static int network(sockaddr_in &dst){
    dst.sin_family=AF_INET;
    dst.sin_port=htons(6454);
    if(!strlen(R2_SSID) || strlen(R2_PASS)<8 || inet_pton(AF_INET,R2_IP,&dst.sin_addr)!=1) return -1;
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,link,nullptr));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,link,nullptr));
    wifi_config_t cfg{};
    static_assert(sizeof(R2_SSID)<=sizeof(cfg.sta.ssid) && sizeof(R2_PASS)<=sizeof(cfg.sta.password));
    memcpy(cfg.sta.ssid,R2_SSID,sizeof(R2_SSID));
    memcpy(cfg.sta.password,R2_PASS,sizeof(R2_PASS));
    cfg.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA,&cfg));
    ESP_ERROR_CHECK(esp_wifi_start());
    return socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
}
static void display(){
    spi_bus_config_t spi{};
    spi.mosi_io_num=23;spi.sclk_io_num=18;spi.miso_io_num=-1;
    spi.quadwp_io_num=-1;spi.quadhd_io_num=-1;spi.max_transfer_sz=6400;
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST,&spi,SPI_DMA_CH_AUTO));
    esp_lcd_panel_io_spi_config_t io{};
    io.dc_gpio_num=19;io.cs_gpio_num=21;io.pclk_hz=20000000;io.trans_queue_depth=1;
    io.lcd_cmd_bits=8;io.lcd_param_bits=8;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST,&io,&bus));
    esp_lcd_panel_dev_config_t panel{};
    panel.reset_gpio_num=22;panel.rgb_ele_order=LCD_RGB_ELEMENT_ORDER_RGB;panel.bits_per_pixel=16;
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(bus,&panel,&screen));
    ESP_ERROR_CHECK(esp_lcd_panel_reset(screen));
    ESP_ERROR_CHECK(esp_lcd_panel_init(screen));
    ESP_ERROR_CHECK(esp_lcd_panel_swap_xy(screen,true));
    ESP_ERROR_CHECK(esp_lcd_panel_mirror(screen,true,false));
    ESP_ERROR_CHECK(esp_lcd_panel_invert_color(screen,true));
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(screen,true));
}
// Small original 3x5 glyphs for status, channel and level.
static const char* alphabet="0123456789APFXMUTEDWLNIOR% ";
static const uint16_t glyphs[]={0x7b6f,0x2c97,0x73e7,0x73cf,0x5bc9,0x79cf,0x79ef,0x7249,0x7bef,0x7bcf,
    0x7bed,0x7be4,0x79e4,0x5aad,0x5fed,0x5b6f,0x7492,0x79e7,0x6b6e,0x5bfd,0x4927,0x5ffd,0x7497,0x7b6f,0x7bea,0x52a5,0};
static void draw(const Inputs& v,bool online){
    char label[16];snprintf(label,sizeof(label),"%u%%",unsigned(v.level[v.selected]));
    char mode[]="FX 1";mode[3]+=v.palette;
    static uint16_t pixels[320*8];
    const uint16_t accent=v.selected?0xfda5:0x47db;
    for(int y=0;y<240;y+=8){
        std::fill_n(pixels,320*8,__builtin_bswap16(0x0862));
        auto text=[&](int x,int top,int scale,const char* s,uint16_t color){
            for(;*s;s++,x+=scale*4){
                auto p=strchr(alphabet,*s);if(!p)continue;
                auto bits=glyphs[p-alphabet];
                for(int j=0;j<8;j++){
                    int dy=y+j-top;if(dy<0||dy>=5*scale)continue;
                    for(int i=0;i<scale*3 && x+i<320;i++)
                        if(bits&(1<<(14-3*(dy/scale)-i/scale)))pixels[j*320+x+i]=__builtin_bswap16(color);
                }
            }
        };
        text(21,20,6,v.selected?"P1":"A1",accent);
        text(175,26,4,online?"WLAN":"OFFLINE",0xffff);
        text(22,72,16,label,0xffff);
        text(22,199,5,v.selected?(v.muted?"MUTED":"PWM"):mode,accent);
        if(y==176)for(int j=0;j<8;j++)for(int x=20;x<300;x++)
            pixels[j*320+x]=__builtin_bswap16((x-20)*100<280*v.level[v.selected]?accent:0x31a6);
        ESP_ERROR_CHECK(esp_lcd_panel_draw_bitmap(screen,0,y,320,y+8,pixels));
        // Synchronous NOP drains the queued transfer before reusing pixels.
        ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(bus,0,nullptr,0));
    }
}
extern "C" void app_main(){
    gpio_config_t input{};
    input.mode=GPIO_MODE_INPUT;
    for(int n:{36,39,32,33,27})input.pin_bit_mask|=1ULL<<n;
    ESP_ERROR_CHECK(gpio_config(&input));
    gpio_set_direction(GPIO_NUM_25,GPIO_MODE_OUTPUT);gpio_set_level(GPIO_NUM_25,1);
    gpio_set_direction(GPIO_NUM_26,GPIO_MODE_OUTPUT);gpio_set_level(GPIO_NUM_26,0);
    display();
    Inputs state;draw(state,false);
    gpio_set_level(GPIO_NUM_26,1);
    sockaddr_in dest{};
    int fd=network(dest);
    const gpio_num_t keys[]={GPIO_NUM_33,GPIO_NUM_27,GPIO_NUM_32};
    uint8_t history[3]={255,255,255},seq=1;
    bool held[3]={},live=false,dirty=false;
    auto read=[](){return 2*gpio_get_level(GPIO_NUM_36)+gpio_get_level(GPIO_NUM_39);};
    int old=read(),change=0;
    int64_t nextTx=0,nextDraw=0;
    for(;;){
        auto now=esp_timer_get_time();
        bool ready=fd>=0 && connected.load();
        if(resetRequested.exchange(false)||ready!=live){
            live=ready;state.clear();change=0;dirty=true;
        }
        for(unsigned i=0;i<3;i++){
            history[i]=(history[i]<<1)|gpio_get_level(keys[i]);
            if(history[i]==255)held[i]=false;
            if(history[i]==0 && !held[i]){
                held[i]=true;
                if(i==2)state.press();else state.selected=i;
                dirty=true;
            }
        }
        constexpr int step[]={0,-1,1,0,1,0,0,-1,-1,0,0,1,0,1,-1,0};
        int cur=read();
        change+=step[old*4+cur];old=cur;
        if(change>=2||change<=-2){state.turn(change/2);change=0;dirty=true;}
        if(held[0]&&held[1]){state.clear();change=0;dirty=true;}
        if(live && now>=nextTx){
            auto msg=state.frame(seq);
            if(++seq==0)seq=1;
            if(sendto(fd,msg.data(),msg.size(),0,(sockaddr*)&dest,sizeof(dest))<0){
                state.clear();dirty=true;
            }
            nextTx=now+50000;
        }
        if(dirty && now>=nextDraw){draw(state,live);nextDraw=now+90000;dirty=false;}
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}
