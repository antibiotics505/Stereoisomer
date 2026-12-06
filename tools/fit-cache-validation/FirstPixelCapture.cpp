// Windows QA consumer of the compositor. Run outside the game with a fixed pawn ROI.
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0A00
#endif
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <dwmapi.h>
#include <wrl/client.h>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
using Microsoft::WRL::ComPtr;
namespace fs=std::filesystem;
static void check(HRESULT hr,const char* where){
    if(FAILED(hr))throw std::runtime_error(std::string(where)+" HRESULT="+std::to_string(static_cast<unsigned long>(hr)));
}
static long long ticks(){LARGE_INTEGER v{};QueryPerformanceCounter(&v);return v.QuadPart;}
static HWND activeGame(DWORD pid){
    HWND h=GetForegroundWindow();DWORD found=0;GetWindowThreadProcessId(h,&found);
    return found==pid?h:nullptr;
}
static bool unobscured(HWND game,DWORD pid,RECT region){
    if(!game||activeGame(pid)!=game||!IsWindowVisible(game)||IsIconic(game))return false;
    RECT client{};if(!GetClientRect(game,&client))return false;
    POINT corners[2]={{client.left,client.top},{client.right,client.bottom}};
    if(!ClientToScreen(game,&corners[0])||!ClientToScreen(game,&corners[1]))return false;
    if(region.left<corners[0].x||region.top<corners[0].y||region.right>corners[1].x||region.bottom>corners[1].y)return false;
    for(HWND h=GetTopWindow(nullptr);h;h=GetWindow(h,GW_HWNDNEXT)){
        if(h==game)return true;
        if(!IsWindowVisible(h)||IsIconic(h))continue;
        DWORD cloaked=0;
        if(SUCCEEDED(DwmGetWindowAttribute(h,DWMWA_CLOAKED,&cloaked,sizeof cloaked))&&cloaked)continue;
        RECT frame{},overlap{};
        if(FAILED(DwmGetWindowAttribute(h,DWMWA_EXTENDED_FRAME_BOUNDS,&frame,sizeof frame))&&!GetWindowRect(h,&frame))return false;
        if(IntersectRect(&overlap,&region,&frame))return false;
    }
    return false;
}
int wmain(int argc,wchar_t** argv){
    try{
        if(argc!=10)throw std::runtime_error("Expected folder adapter output x y width height seconds gamePid");
        fs::path dir(argv[1]);
        int adapterIndex=std::stoi(argv[2]),outputIndex=std::stoi(argv[3]),x=std::stoi(argv[4]),y=std::stoi(argv[5]);
        int width=std::stoi(argv[6]),height=std::stoi(argv[7]),seconds=std::stoi(argv[8]);
        DWORD pid=std::stoul(argv[9]);if(!pid)throw std::runtime_error("Invalid game PID");
        if(!SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)&&
            !AreDpiAwarenessContextsEqual(GetThreadDpiAwarenessContext(),DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2))
            throw std::runtime_error("Cannot enter physical per-monitor coordinate space");
        if(adapterIndex<0||outputIndex<0||x<0||y<0||width<1||height<1||seconds<1)
            throw std::runtime_error("Invalid monitor, ROI or duration");
        if(fs::exists(dir))throw std::runtime_error("Choose a new capture folder");
        ComPtr<IDXGIFactory1> factory;check(CreateDXGIFactory1(IID_PPV_ARGS(&factory)),"factory");
        ComPtr<IDXGIAdapter1> adapter;check(factory->EnumAdapters1(adapterIndex,&adapter),"adapter");
        ComPtr<IDXGIOutput> output;check(adapter->EnumOutputs(outputIndex,&output),"output");
        ComPtr<IDXGIOutput1> output1;check(output.As(&output1),"output1");
        ComPtr<ID3D11Device> device;ComPtr<ID3D11DeviceContext> ctx;
        check(D3D11CreateDevice(adapter.Get(),D3D_DRIVER_TYPE_UNKNOWN,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&device,nullptr,&ctx),"device");
        ComPtr<IDXGIOutputDuplication> duplication;check(output1->DuplicateOutput(device.Get(),&duplication),"duplicate");
        DXGI_OUTDUPL_DESC desc{};duplication->GetDesc(&desc);
        if(desc.ModeDesc.Format!=DXGI_FORMAT_B8G8R8A8_UNORM||desc.Rotation!=DXGI_MODE_ROTATION_IDENTITY||
           uint64_t(x)+width>desc.ModeDesc.Width||uint64_t(y)+height>desc.ModeDesc.Height)
            throw std::runtime_error("Use unrotated BGRA display and an ROI inside its physical coordinates");
        D3D11_TEXTURE2D_DESC tex{};tex.Width=width;tex.Height=height;tex.MipLevels=tex.ArraySize=1;
        tex.Format=desc.ModeDesc.Format;tex.SampleDesc.Count=1;tex.Usage=D3D11_USAGE_STAGING;tex.CPUAccessFlags=D3D11_CPU_ACCESS_READ;
        ComPtr<ID3D11Texture2D> staging;check(device->CreateTexture2D(&tex,nullptr,&staging),"staging");
        DXGI_OUTPUT_DESC monitor{};check(output->GetDesc(&monitor),"output coordinates");
        const LONG left=monitor.DesktopCoordinates.left+x,top=monitor.DesktopCoordinates.top+y;
        RECT region{left,top,left+width,top+height};
        std::cout<<"Focus the game. Waiting up to 30 seconds for an unobscured client ROI."<<std::endl;
        HWND game=nullptr;ULONGLONG until=GetTickCount64()+30000;
        while(GetTickCount64()<until){
            game=activeGame(pid);if(unobscured(game,pid,region))break;
            game=nullptr;Sleep(25);
        }
        if(!game)throw std::runtime_error("Could not validate game window and ROI");
        fs::create_directories(dir);
        LARGE_INTEGER frequency{};QueryPerformanceFrequency(&frequency);
        std::ofstream meta(dir/"capture.json");meta<<"{\"width\":"<<width<<",\"gamePid\":"<<pid<<",\"height\":"<<height<<",\"frequency\":"<<frequency.QuadPart<<"}\n";meta.close();
        std::ofstream file(dir/"pixels.bgra",std::ios::binary),log(dir/"frames.csv"),markers(dir/"markers.csv");
        file.exceptions(std::ios::failbit|std::ios::badbit);log.exceptions(std::ios::failbit|std::ios::badbit);
        log<<"frame,presentQpc,receivedQpc,accumulated,protected,unobscured\n";markers<<"observedQpc\n";
        std::vector<char> packed(size_t(width)*height*4);
        D3D11_BOX box{UINT(x),UINT(y),0,UINT(x+width),UINT(y+height),1};
        long long deadline=ticks()+frequency.QuadPart*seconds;int frames=0;bool wasDown=false;
        while(ticks()<deadline){
            bool down=(GetAsyncKeyState(VK_F8)&0x8000)!=0;
            if(down&&!wasDown)markers<<ticks()<<"\n";wasDown=down;
            bool visibleBefore=unobscured(game,pid,region);
            DXGI_OUTDUPL_FRAME_INFO info{};ComPtr<IDXGIResource> resource;
            HRESULT acquired=duplication->AcquireNextFrame(12,&info,&resource);
            if(acquired==DXGI_ERROR_WAIT_TIMEOUT)continue;
            check(acquired,"acquire");
            // The API also wakes for pointer-only updates, which do not represent a presented desktop image.
            if(!info.LastPresentTime.QuadPart){check(duplication->ReleaseFrame(),"release pointer");continue;}
            auto received=ticks();bool visibleAfter=unobscured(game,pid,region);
            ComPtr<ID3D11Texture2D> desktop;check(resource.As(&desktop),"desktop");
            ctx->CopySubresourceRegion(staging.Get(),0,0,0,0,desktop.Get(),0,&box);
            check(duplication->ReleaseFrame(),"release");
            D3D11_MAPPED_SUBRESOURCE mapping{};check(ctx->Map(staging.Get(),0,D3D11_MAP_READ,0,&mapping),"map");
            for(int row=0;row<height;row++)std::memcpy(packed.data()+size_t(row)*width*4,
                static_cast<const char*>(mapping.pData)+size_t(row)*mapping.RowPitch,size_t(width)*4);
            ctx->Unmap(staging.Get(),0);
            file.write(packed.data(),static_cast<std::streamsize>(packed.size()));
            log<<frames++<<','<<info.LastPresentTime.QuadPart<<','<<received<<','<<info.AccumulatedFrames<<','<<info.ProtectedContentMaskedOut<<','<<(visibleBefore&&visibleAfter&&unobscured(game,pid,region))<<"\n";
        }
        if(frames==0)throw std::runtime_error("No desktop presents");
        file.flush();log.flush();markers.flush();
        std::ofstream done(dir/"complete");done<<frames<<"\n";
        std::cout<<frames<<" compositor presents\n";
        return 0;
    }catch(const std::exception& ex){std::cerr<<ex.what()<<"\n";return 2;}
}
