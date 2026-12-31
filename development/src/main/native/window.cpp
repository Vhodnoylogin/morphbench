#define NOMINMAX
#include <windows.h>
#include <commdlg.h>
#include <thread>
#include <array>
#include "session.hpp"

namespace mb {
namespace {
using std::wstring;
using std::filesystem::path;
constexpr UINT ready=WM_APP+1,finished=WM_APP+2;
struct Window {
    path assets,probe;
    HWND hwnd{},inputs[5]{},status{},start{},stop{};
    std::jthread worker;
    bool closing=false,ru=false;
    unsigned successes=0;
    unsigned short port=0;
    const wchar_t* label(const wchar_t* en,const wchar_t* russian) const {return ru?russian:en;}
    HWND add(const wchar_t* type,const wchar_t* title,int x,int y,int width,int id,DWORD style=0) {
        HWND item=CreateWindowExW(0,type,title,WS_CHILD|WS_VISIBLE|style,x,y,width,25,hwnd,
            reinterpret_cast<HMENU>(INT_PTR(id)),GetModuleHandleW(nullptr),nullptr);
        if(!item) throw std::runtime_error("control");
        SendMessageW(item,WM_SETFONT,reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)),TRUE);
        return item;
    }
    void init() {
        std::array labels{L"NIF",L"TRI",label(L"Skeleton",L"Скелет"),label(L"Slots",L"Слоты"),label(L"Port",L"Порт")};
        for(int i=0;i<5;++i) {
            int y=15+34*i;
            add(L"STATIC",labels[i],12,y+4,84,0);
            inputs[i]=add(L"EDIT",i==4?L"0":L"",98,y,i==4?90:418,30+i,WS_BORDER|WS_TABSTOP|ES_AUTOHSCROLL);
            if(i<4) add(L"BUTTON",L"...",522,y,45,10+i,WS_TABSTOP);
        }
        start=add(L"BUTTON",label(L"Start",L"Запустить"),210,151,168,1,WS_TABSTOP);
        stop=add(L"BUTTON",label(L"Stop",L"Остановить"),395,151,172,2,WS_TABSTOP);
        EnableWindow(stop,FALSE);
        status=add(L"EDIT",label(L"Select a model. Port 0 selects a free port.",L"Выберите модель. Порт 0 выбирает свободный порт."),
                   12,194,555,0,ES_READONLY|WS_BORDER|WS_TABSTOP|ES_AUTOHSCROLL);
        if(!probe.empty()) {
            SetWindowTextW(inputs[0],probe.c_str());
            SetTimer(hwnd,1,30000,nullptr);
            PostMessageW(hwnd,WM_COMMAND,1,0);
        }
    }
    void choose(int index) {
        wchar_t file[32768]{};
        OPENFILENAMEW dialog{sizeof dialog};
        dialog.hwndOwner=hwnd;
        dialog.lpstrFile=file;
        dialog.nMaxFile=32768;
        dialog.lpstrFilter=index==1?L"TRI\0*.tri\0":index==3?L"JSON\0*.json\0":L"NIF\0*.nif\0";
        dialog.Flags=OFN_FILEMUSTEXIST|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR;
        if(GetOpenFileNameW(&dialog)) SetWindowTextW(inputs[index],file);
    }
    wstring value(int index) {
        wchar_t buf[32768]{};
        GetWindowTextW(inputs[index],buf,32768);
        return buf;
    }
    void launch() {
        if(worker.joinable() || closing) return;
        auto number=value(4);
        if(value(0).empty() || number.empty() || number.size()>5 ||
           number.find_first_not_of(L"0123456789")!=wstring::npos || std::stoi(number)>65535) {
            SetWindowTextW(status,label(L"Check NIF and port",L"Проверьте NIF и порт"));
            return;
        }
        port=static_cast<unsigned short>(std::stoi(number));
        Model model{"",value(0),value(1),value(2),value(3),{}};
        auto name=model.nif.filename().u8string();
        model.name.assign(name.begin(),name.end());
        EnableWindow(start,FALSE);
        EnableWindow(stop,TRUE);
        SetWindowTextW(status,label(L"Loading...",L"Загрузка..."));
        worker=std::jthread([this,model](std::stop_token token){
            try {
                serve(assets/(ru?"ru.json":"en.json"),{model},port,token,
                    [this](unsigned short p){PostMessageW(hwnd,ready,p,0);});
                PostMessageW(hwnd,finished,0,0);
            } catch(...) {PostMessageW(hwnd,finished,1,0);}
        });
    }
    LRESULT handle(UINT msg,WPARAM w,LPARAM l) {
        if(msg==WM_CREATE) {init(); return 0;}
        if(msg==WM_COMMAND && HIWORD(w)==BN_CLICKED) {
            auto id=LOWORD(w);
            if(id>=10 && id<=13) choose(id-10);
            if(id==1) launch();
            if(id==2) worker.request_stop();
            return 0;
        }
        if(msg==ready) {
            auto url=L"http://127.0.0.1:"+std::to_wstring(w)+L"/";
            SetWindowTextW(status,url.c_str());
            SendMessageW(status,EM_SETSEL,0,-1);
            if(!probe.empty()) {
                ++successes;
                SetWindowTextW(inputs[4],std::to_wstring(w).c_str());
                worker.request_stop();
            }
            return 0;
        }
        if(msg==finished) {
            worker.join();
            EnableWindow(start,TRUE);
            EnableWindow(stop,FALSE);
            SetWindowTextW(status,w?label(L"Check files and port",L"Проверьте файлы и порт"):label(L"Stopped",L"Остановлено"));
            if(!probe.empty() && !closing && !w && successes==1) launch();
            else if(closing || !probe.empty()) DestroyWindow(hwnd);
            return 0;
        }
        if(msg==WM_CLOSE || msg==WM_TIMER) {
            closing=true;
            if(worker.joinable()) worker.request_stop();
            else DestroyWindow(hwnd);
            return 0;
        }
        if(msg==WM_DESTROY) {PostQuitMessage(probe.empty()||successes==2?0:1); return 0;}
        return DefWindowProcW(hwnd,msg,w,l);
    }
    static LRESULT CALLBACK dispatch(HWND h,UINT msg,WPARAM w,LPARAM l) {
        auto* self=reinterpret_cast<Window*>(GetWindowLongPtrW(h,GWLP_USERDATA));
        if(msg==WM_NCCREATE) {
            self=static_cast<Window*>(reinterpret_cast<CREATESTRUCTW*>(l)->lpCreateParams);
            self->hwnd=h;
            SetWindowLongPtrW(h,GWLP_USERDATA,reinterpret_cast<LONG_PTR>(self));
        }
        if(!self) return DefWindowProcW(h,msg,w,l);
        try {return self->handle(msg,w,l);}
        catch(...) {if(msg==WM_CREATE) return -1; PostMessageW(h,WM_CLOSE,0,0); return 0;}
    }
};
}
int window(const path& viewer,const path& probe) {
    Window state;
    state.assets=viewer;
    state.probe=probe;
    state.ru=PRIMARYLANGID(GetUserDefaultUILanguage())==LANG_RUSSIAN;
    WNDCLASSW wc{};
    wc.lpfnWndProc=Window::dispatch;
    wc.hInstance=GetModuleHandleW(nullptr);
    wc.hCursor=LoadCursorW(nullptr,MAKEINTRESOURCEW(32512));
    wc.hbrBackground=GetSysColorBrush(COLOR_BTNFACE);
    wc.lpszClassName=L"MorphBench.Native";
    if(!RegisterClassW(&wc)) return 1;
    DWORD style=WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;
    RECT rect{0,0,580,236};
    AdjustWindowRect(&rect,style,FALSE);
    auto h=CreateWindowW(wc.lpszClassName,L"MorphBench",style,CW_USEDEFAULT,CW_USEDEFAULT,
        rect.right-rect.left,rect.bottom-rect.top,nullptr,nullptr,wc.hInstance,&state);
    if(!h) return 1;
    if(probe.empty()) ShowWindow(h,SW_SHOW);
    MSG msg{};
    while(GetMessageW(&msg,nullptr,0,0)>0) if(!IsDialogMessageW(h,&msg)) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return int(msg.wParam);
}
}
