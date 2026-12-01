/*
  PS22 Accessible Mixer
  An accessible control panel for the Maono PS22, PS22 Lite and PS22 Live,
  for people who use a screen reader (JAWS, NVDA, Narrator). It uses only
  standard Windows controls, and talks to the interface through the driver
  that Maono's own software installs (MaonoProStudio2x2api_x64.dll).

  Not made by or affiliated with Maono.
*/
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <commctrl.h>
#include <shlobj.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
#include "ids.h"

/* ---------------------------------------------------------------- driver */

typedef unsigned (*F_void)(void);
typedef unsigned (*F_u_pu)(unsigned, unsigned*);
typedef unsigned (*F_u)(unsigned);
typedef unsigned (*F_u_p)(unsigned, void*);
typedef unsigned (*F_pu)(unsigned*);
typedef unsigned (*F_u_u)(unsigned, unsigned);
typedef unsigned (*F_u_u_p_pu)(unsigned, unsigned, void*, unsigned*);
typedef unsigned (*F_asiobuf)(unsigned, unsigned, unsigned, unsigned);
typedef unsigned (*F_dsp)(unsigned, void*, unsigned);
typedef unsigned (*F_vreq)(unsigned, unsigned, unsigned char, unsigned char, unsigned short,
                           unsigned short, unsigned short, void*, unsigned*, unsigned);
typedef const char* (*F_str)(unsigned);

static struct {
    HMODULE dll;
    F_void enumerate, count;
    F_u_pu open, curRate;
    F_u close;
    F_u_p props, asioInfo;
    F_u_u setRate;
    F_u_u_p_pu rates;
    F_pu asioCount;
    F_asiobuf asioBuf;
    F_dsp getDsp, setDsp;
    F_vreq vin, vout;
    F_str text;
} api;

static unsigned dev = 0;        /* open device handle */
static int haveDev = 0;
static int havePhone = 0;       /* the model has the phone (OTG) connection */
static wchar_t devName[128];

#define FULL 0x01000000u        /* 100% in the mixer */

static int loadDriver(void)
{
    const wchar_t* dir = L"C:\\Program Files (x86)\\Maono\\MaonoProStudio2x2";
    wchar_t path[MAX_PATH];
    SetDllDirectoryW(dir);
    swprintf(path, MAX_PATH, L"%ls\\MaonoProStudio2x2api_x64.dll", dir);
    api.dll = LoadLibraryW(path);
    if (!api.dll) api.dll = LoadLibraryW(L"MaonoProStudio2x2api_x64.dll");   /* next to this program */
    if (!api.dll) return 0;
#define GET(field, type, name) api.field = (type) (void*) GetProcAddress(api.dll, name)
    GET(enumerate, F_void, "TUSBAUDIO_EnumerateDevices");
    GET(count, F_void, "TUSBAUDIO_GetDeviceCount");
    GET(open, F_u_pu, "TUSBAUDIO_OpenDeviceByIndex");
    GET(close, F_u, "TUSBAUDIO_CloseDevice");
    GET(props, F_u_p, "TUSBAUDIO_GetDeviceProperties");
    GET(curRate, F_u_pu, "TUSBAUDIO_GetCurrentSampleRate");
    GET(setRate, F_u_u, "TUSBAUDIO_SetSampleRate");
    GET(rates, F_u_u_p_pu, "TUSBAUDIO_GetSupportedSampleRates");
    GET(asioCount, F_pu, "TUSBAUDIO_GetASIOInstanceCount");
    GET(asioInfo, F_u_p, "TUSBAUDIO_GetASIOInstanceInfo");
    GET(asioBuf, F_asiobuf, "TUSBAUDIO_SetASIOBufferPreferredSize");
    GET(getDsp, F_dsp, "TUSBAUDIO_GetDspProperty");
    GET(setDsp, F_dsp, "TUSBAUDIO_SetDspProperty");
    GET(vin, F_vreq, "TUSBAUDIO_ClassVendorRequestIn");
    GET(vout, F_vreq, "TUSBAUDIO_ClassVendorRequestOut");
    GET(text, F_str, "TUSBAUDIO_StatusCodeStringA");
#undef GET
    return api.enumerate && api.count && api.open && api.getDsp && api.setDsp;
}

static void errorBox(HWND w, const wchar_t* what, unsigned st)
{
    wchar_t msg[512];
    const char* t = api.text ? api.text(st) : NULL;
    wchar_t wt[256] = L"unknown error";
    if (t) MultiByteToWideChar(CP_ACP, 0, t, -1, wt, 256);
    swprintf(msg, 512, L"%ls\n\nThe driver said: %ls (0x%08X)%ls", what, wt, st,
             st == 0xEE000049u ? L"\n\nTry unplugging the PS22, plugging it back in, and pressing Refresh." : L"");
    MessageBoxW(w, msg, L"PS22 Accessible Mixer", MB_ICONWARNING);
}

/* mixer commands: GetDspProperty / SetDspProperty with {0x4D, command, data} */
static unsigned getPoint(int it, int in, int ot, int on, unsigned* v)
{
    unsigned b[4] = { 0x4D, 0xC8, (unsigned) (it | (in << 8) | (ot << 16) | (on << 24)), 0 };
    unsigned st = api.getDsp(dev, b, 16);
    *v = st ? 0 : b[3];
    return st;
}
static unsigned setPoint(int it, int in, int ot, int on, unsigned v)
{
    unsigned b[4] = { 0x4D, 0xC8, (unsigned) (it | (in << 8) | (ot << 16) | (on << 24)), v };
    return api.setDsp(dev, b, 16);
}
static unsigned levelCmd(F_dsp f, int t, int n, unsigned* v)
{
    unsigned char b[16] = {0};
    unsigned hdr[2] = { 0x4D, 0xC9 };
    unsigned short node = (unsigned short) (t | (n << 8));
    memcpy(b, hdr, 8); memcpy(b + 8, &node, 2); memcpy(b + 10, v, 4);
    unsigned st = f(dev, b, 14);
    if (!st) memcpy(v, b + 10, 4);
    return st;
}
static unsigned getLevel(int t, int n, unsigned* v) { *v = 0; return levelCmd(api.getDsp, t, n, v); }
static unsigned setLevel(int t, int n, unsigned v) { return levelCmd(api.setDsp, t, n, &v); }

/* ------------------------------------------------------------ the mixer */

/* Channel types in the mixer: 0 = phone (OTG), 1 = the PS22's own inputs and
   headphone outputs, 2 = channels to and from the computer. Numbers are the
   left channel of a stereo pair; the right channel is the next number. */
typedef struct { const wchar_t* name; int type, ch, loopOut; int phone; } Source;
typedef struct { const wchar_t* name; const wchar_t* key; int type, ch; int phone; } Dest;

/* "VC Out" sound reaches "VC In" through two internal channels (8-11): the
   default routing is VC Out 1/2 -> internal 8/9 -> VC In 1/2. A source with
   loopOut >= 0 also counts as routed where its internal return is routed. */
static const Source sources[] = {
    { L"Microphones (MIC In 1/2)",                       1, 0, -1, 0 },
    { L"Computer sound played to Maono HP Out 1/2",       2, 4, -1, 0 },
    { L"Computer sound played to Maono VC Out 1/2",       2, 0,  8, 0 },
    { L"Computer sound played to Maono VC Out 3/4",       2, 2, 10, 0 },
    { L"Computer sound played to Maono Loopback 1/2",     2, 6, -1, 0 },
    { L"Phone (OTG In 1/2)",                              0, 0, -1, 1 },
};
static const Dest dests[] = {
    { L"Headphones (HP Out 1/2)",                         L"hp",   1, 0, 0 },
    { L"Computer recording from Maono MIC In 1/2",        L"mic",  2, 4, 0 },
    { L"Computer recording from Maono VC In 1/2",         L"vc12", 2, 0, 0 },
    { L"Computer recording from Maono VC In 3/4",         L"vc34", 2, 2, 0 },
    { L"Computer recording from Maono Loopback 1/2",      L"loop", 2, 6, 0 },
    { L"Phone (OTG Out 1/2)",                             L"otg",  0, 0, 1 },
};
#define NSRC 6
#define NDST 6

static int srcShown(int s) { return !sources[s].phone || havePhone; }
static int dstShown(int d) { return !dests[d].phone || havePhone; }

static int pairOn(int it, int in, int ot, int on)
{
    unsigned l = 0, r = 0;
    getPoint(it, in, ot, on, &l);
    getPoint(it, in + 1, ot, on + 1, &r);
    return l != 0 || r != 0;
}

static int routeOn(int s, int d)
{
    const Source* S = &sources[s]; const Dest* D = &dests[d];
    if (pairOn(S->type, S->ch, D->type, D->ch)) return 1;
    if (S->loopOut >= 0 && pairOn(S->type, S->ch, 2, S->loopOut) && pairOn(2, S->loopOut, D->type, D->ch)) return 1;
    return 0;
}

static unsigned setRoute(int s, int d, int on)
{
    const Source* S = &sources[s]; const Dest* D = &dests[d];
    unsigned v = on ? FULL : 0, st = 0;
    st |= setPoint(S->type, S->ch, D->type, D->ch, v);
    st |= setPoint(S->type, S->ch + 1, D->type, D->ch + 1, v);
    if (!on && S->loopOut >= 0) {   /* also cut the internal return to this output */
        st |= setPoint(2, S->loopOut, D->type, D->ch, 0);
        st |= setPoint(2, S->loopOut + 1, D->type, D->ch + 1, 0);
    }
    return st;
}

/* Maono's own default routing */
static unsigned applyDefaults(void)
{
    static const int def[][4] = {   /* in type, in ch, out type, out ch (stereo pairs) */
        { 2, 4, 1, 0 },   /* computer HP Out -> headphones */
        { 1, 0, 2, 4 },   /* microphones -> MIC In recording */
        { 2, 0, 2, 8 },   /* VC Out 1/2 -> internal 8/9 */
        { 2, 8, 2, 0 },   /* internal 8/9 -> VC In 1/2 */
        { 2, 2, 2, 10 },  /* VC Out 3/4 -> internal 10/11 */
        { 2, 10, 2, 2 },  /* internal 10/11 -> VC In 3/4 */
    };
    static const int count[3] = { 2, 2, 12 };
    unsigned st = 0;
    for (int it = 0; it < 3; it++) for (int in = 0; in < count[it]; in++)
        for (int ot = 0; ot < 3; ot++) for (int on = 0; on < count[ot]; on++) {
            unsigned v = 0;
            for (unsigned k = 0; k < sizeof def / sizeof def[0]; k++)
                if (def[k][0] == it && def[k][2] == ot && in - def[k][1] == on - def[k][3]
                    && in - def[k][1] >= 0 && in - def[k][1] < 2) v = FULL;
            st |= setPoint(it, in, ot, on, v);
        }
    for (int t = 0; t < 3; t++) for (int n = 0; n < count[t]; n++) st |= setLevel(t, n, FULL);
    return st;
}

/* --------------------------------------------------------------- settings */

static wchar_t iniPath[MAX_PATH];

static void initIni(void)
{
    wchar_t dir[MAX_PATH];
    if (SHGetFolderPathW(NULL, CSIDL_APPDATA, NULL, 0, dir) != S_OK) wcscpy(dir, L".");
    wcscat(dir, L"\\PS22 Accessible Mixer");
    CreateDirectoryW(dir, NULL);
    swprintf(iniPath, MAX_PATH, L"%ls\\settings.ini", dir);
}
static int iniInt(const wchar_t* sec, const wchar_t* key, int def) { return GetPrivateProfileIntW(sec, key, def, iniPath); }
static void iniSetInt(const wchar_t* sec, const wchar_t* key, int v)
{
    wchar_t b[16]; swprintf(b, 16, L"%d", v); WritePrivateProfileStringW(sec, key, b, iniPath);
}

/* the volume an output goes back to when it's unmuted */
static int savedVolume(int d) { wchar_t k[32]; swprintf(k, 32, L"%ls", dests[d].key); return iniInt(L"Volumes", k, 100); }
static void saveVolume(int d, int v) { iniSetInt(L"Volumes", dests[d].key, v); }

static unsigned levelPercentToRaw(int p) { return (unsigned) (((unsigned long long) p * FULL) / 100); }
static int levelRawToPercent(unsigned v) { return (int) (((unsigned long long) v * 100 + FULL / 2) / FULL); }

/* ---------------------------------------------------------------- window */

static HWND win;
static int curDest = 0;
static int destIndex[NDST];     /* combo item -> dests[] */
static int destCount = 0;
static int updating = 0;
static int asioInstance = -1;
static unsigned asioRaw[128];   /* GetASIOInstanceInfo result */

static int selectedDest(void)
{
    int i = (int) SendDlgItemMessageW(win, IDC_DEST, CB_GETCURSEL, 0, 0);
    return (i >= 0 && i < destCount) ? destIndex[i] : 0;
}

static void showRouting(void)
{
    updating = 1;
    curDest = selectedDest();
    for (int s = 0; s < NSRC; s++) {
        HWND c = GetDlgItem(win, IDC_SRC0 + s);
        ShowWindow(c, srcShown(s) ? SW_SHOW : SW_HIDE);
        SetWindowTextW(c, sources[s].name);
        CheckDlgButton(win, IDC_SRC0 + s, haveDev && srcShown(s) && routeOn(s, curDest) ? BST_CHECKED : BST_UNCHECKED);
    }
    unsigned v = 0;
    int muted = 0, pct = savedVolume(curDest);
    if (haveDev && !getLevel(dests[curDest].type, dests[curDest].ch, &v)) {
        if (v == 0) muted = 1; else pct = levelRawToPercent(v);
    }
    SendDlgItemMessageW(win, IDC_VOL, TBM_SETPOS, TRUE, pct);
    CheckDlgButton(win, IDC_MUTE, muted ? BST_CHECKED : BST_UNCHECKED);
    updating = 0;
}

static void showPhone(void)
{
    HWND c = GetDlgItem(win, IDC_PHONE);
    ShowWindow(c, havePhone ? SW_SHOW : SW_HIDE);
    if (!havePhone) return;
    unsigned char b[4] = {0}; unsigned got = 0;
    if (!api.vin(dev, 1, 0, 1, 0x2200, 0x100, 1, b, &got, 1000))
        CheckDlgButton(win, IDC_PHONE, b[0] ? BST_CHECKED : BST_UNCHECKED);
}

static void showAudio(void)
{
    HWND rate = GetDlgItem(win, IDC_RATE), buf = GetDlgItem(win, IDC_BUF);
    SendMessageW(rate, CB_RESETCONTENT, 0, 0);
    SendMessageW(buf, CB_RESETCONTENT, 0, 0);
    SetDlgItemTextW(win, IDC_LATENCY, L"");
    if (!haveDev) return;
    unsigned cur = 0, list[32] = {0}, n = 0;
    if (api.curRate) api.curRate(dev, &cur);
    if (api.rates && !api.rates(dev, 32, list, &n)) {
        for (unsigned i = 0; i < n && i < 32; i++) {
            wchar_t t[32];
            if (list[i] % 1000) swprintf(t, 32, L"%.1f kHz", list[i] / 1000.0); else swprintf(t, 32, L"%u kHz", list[i] / 1000);
            int k = (int) SendMessageW(rate, CB_ADDSTRING, 0, (LPARAM) t);
            SendMessageW(rate, CB_SETITEMDATA, k, list[i]);
            if (list[i] == cur) SendMessageW(rate, CB_SETCURSEL, k, 0);
        }
    }
    /* ASIO: rate, rate, ?, ?, flags (0x10000 = safe mode), input latency, output latency,
       buffer size, number of sizes, sizes... */
    asioInstance = -1;
    unsigned instances = 0;
    if (api.asioCount && !api.asioCount(&instances) && instances > 0 && api.asioInfo) {
        memset(asioRaw, 0, sizeof asioRaw);
        if (!api.asioInfo(0, asioRaw)) asioInstance = 0;
    }
    if (asioInstance < 0) { SetDlgItemTextW(win, IDC_LATENCY, L"ASIO information isn't available"); return; }
    unsigned size = asioRaw[7], nsizes = asioRaw[8];
    for (unsigned i = 0; i < nsizes && i < 32; i++) {
        wchar_t t[32]; swprintf(t, 32, L"%u samples", asioRaw[9 + i]);
        int k = (int) SendMessageW(buf, CB_ADDSTRING, 0, (LPARAM) t);
        SendMessageW(buf, CB_SETITEMDATA, k, asioRaw[9 + i]);
        if (asioRaw[9 + i] == size) SendMessageW(buf, CB_SETCURSEL, k, 0);
    }
    CheckDlgButton(win, IDC_SAFE, (asioRaw[4] & 0x10000) ? BST_CHECKED : BST_UNCHECKED);
    unsigned r = asioRaw[1] ? asioRaw[1] : (cur ? cur : 48000);
    wchar_t t[128];
    swprintf(t, 128, L"input %.2f ms, output %.2f ms, at %u Hz with %u samples",
             asioRaw[5] * 1000.0 / r, asioRaw[6] * 1000.0 / r, r, size);
    SetDlgItemTextW(win, IDC_LATENCY, t);
}

static void listPresets(const wchar_t* select)
{
    HWND c = GetDlgItem(win, IDC_PRESET);
    SendMessageW(c, CB_RESETCONTENT, 0, 0);
    static wchar_t names[16384];
    names[0] = 0;
    GetPrivateProfileSectionNamesW(names, 16384, iniPath);
    for (wchar_t* p = names; *p; p += wcslen(p) + 1)
        if (wcsncmp(p, L"Preset: ", 8) == 0) {
            int k = (int) SendMessageW(c, CB_ADDSTRING, 0, (LPARAM) (p + 8));
            if (select && wcscmp(p + 8, select) == 0) SendMessageW(c, CB_SETCURSEL, k, 0);
        }
    if (SendMessageW(c, CB_GETCURSEL, 0, 0) < 0) SendMessageW(c, CB_SETCURSEL, 0, 0);
}

static void enableAll(BOOL on)
{
    static const int ids[] = { IDC_DEST, IDC_SRC0, IDC_SRC1, IDC_SRC2, IDC_SRC3, IDC_SRC4, IDC_SRC5, IDC_VOL, IDC_MUTE,
                               IDC_PHONE, IDC_LOAD, IDC_SAVE, IDC_DEFAULTS, IDC_RATE, IDC_BUF, IDC_SAFE, IDC_APPLY };
    for (unsigned i = 0; i < sizeof ids / sizeof ids[0]; i++) EnableWindow(GetDlgItem(win, ids[i]), on);
}

static void closeDevice(void)
{
    if (haveDev && api.close) api.close(dev);
    haveDev = 0;
}

static void openDevice(void)
{
    closeDevice();
    havePhone = 0;
    if (api.dll) {
        api.enumerate();
        if (api.count() > 0 && !api.open(0, &dev)) haveDev = 1;
    }
    if (haveDev) {
        static unsigned char p[4096];
        memset(p, 0, sizeof p);
        wcscpy(devName, L"Maono PS22");
        if (api.props && !api.props(dev, p)) { wcsncpy(devName, (wchar_t*) (p + 0x10c), 127); devName[127] = 0; }
        /* USB product IDs (vendor 0x352F): 0x0004 = PS22 Lite, which has no phone (OTG)
           connection. Asking the Lite about it times out and can leave the driver
           refusing mixer changes, so decide from the model, never by asking. */
        unsigned pid = 0; memcpy(&pid, p + 4, 4);
        havePhone = (pid == 0x0002 || pid == 0x0005 || pid == 0x0009) && api.vin && api.vout;
        SetDlgItemTextW(win, IDC_DEVICE, devName);
    } else {
        SetDlgItemTextW(win, IDC_DEVICE, api.dll ? L"No Maono interface found. Plug it in, then press Refresh."
                                                 : L"The Maono driver isn't installed. Install Maono Pro Studio first.");
    }
    /* outputs list */
    HWND c = GetDlgItem(win, IDC_DEST);
    int keep = curDest;
    SendMessageW(c, CB_RESETCONTENT, 0, 0);
    destCount = 0;
    for (int d = 0; d < NDST; d++) if (dstShown(d)) {
        SendMessageW(c, CB_ADDSTRING, 0, (LPARAM) dests[d].name);
        if (d == keep) SendMessageW(c, CB_SETCURSEL, destCount, 0);
        destIndex[destCount++] = d;
    }
    if (SendMessageW(c, CB_GETCURSEL, 0, 0) < 0) SendMessageW(c, CB_SETCURSEL, 0, 0);
    enableAll(haveDev);
    showRouting();
    showPhone();
    showAudio();
}

/* presets: routing on/off, volume and mute of every output */
static void savePreset(const wchar_t* name)
{
    wchar_t sec[64], key[32];
    swprintf(sec, 64, L"Preset: %ls", name);
    WritePrivateProfileStringW(sec, NULL, NULL, iniPath);
    for (int d = 0; d < NDST; d++) {
        if (!dstShown(d)) continue;
        for (int s = 0; s < NSRC; s++) if (srcShown(s)) {
            swprintf(key, 32, L"%ls from %d", dests[d].key, s);
            iniSetInt(sec, key, routeOn(s, d));
        }
        unsigned v = 0; getLevel(dests[d].type, dests[d].ch, &v);
        swprintf(key, 32, L"%ls volume", dests[d].key); iniSetInt(sec, key, v ? levelRawToPercent(v) : savedVolume(d));
        swprintf(key, 32, L"%ls mute", dests[d].key);   iniSetInt(sec, key, v == 0);
    }
}

static unsigned loadPreset(const wchar_t* name)
{
    wchar_t sec[64], key[32];
    unsigned st = 0;
    swprintf(sec, 64, L"Preset: %ls", name);
    for (int d = 0; d < NDST; d++) {
        if (!dstShown(d)) continue;
        for (int s = 0; s < NSRC; s++) if (srcShown(s)) {
            swprintf(key, 32, L"%ls from %d", dests[d].key, s);
            int want = iniInt(sec, key, -1);
            if (want >= 0 && want != routeOn(s, d)) st |= setRoute(s, d, want);
        }
        swprintf(key, 32, L"%ls volume", dests[d].key); int vol = iniInt(sec, key, 100);
        swprintf(key, 32, L"%ls mute", dests[d].key);   int mute = iniInt(sec, key, 0);
        saveVolume(d, vol);
        st |= setLevel(dests[d].type, dests[d].ch, mute ? 0 : levelPercentToRaw(vol));
        st |= setLevel(dests[d].type, dests[d].ch + 1, mute ? 0 : levelPercentToRaw(vol));
    }
    return st;
}

static INT_PTR CALLBACK nameProc(HWND w, UINT m, WPARAM wp, LPARAM lp)
{
    static wchar_t* out;
    switch (m) {
    case WM_INITDIALOG:
        out = (wchar_t*) lp;
        SendDlgItemMessageW(w, IDC_NAME, EM_LIMITTEXT, 20, 0);
        return TRUE;
    case WM_COMMAND:
        if (LOWORD(wp) == IDOK) {
            GetDlgItemTextW(w, IDC_NAME, out, 21);
            wchar_t* p = out; while (*p == L' ') p++;
            if (!*p) { MessageBoxW(w, L"Please type a name for the preset.", L"Save routing preset", MB_ICONINFORMATION); return TRUE; }
            for (wchar_t* q = out; *q; q++) if (*q == L'[' || *q == L']' || *q == L'=') *q = L'-';
            EndDialog(w, 1); return TRUE;
        }
        if (LOWORD(wp) == IDCANCEL) { EndDialog(w, 0); return TRUE; }
    }
    return FALSE;
}

static void setVolumeFromSlider(void)
{
    int pct = (int) SendDlgItemMessageW(win, IDC_VOL, TBM_GETPOS, 0, 0);
    saveVolume(curDest, pct);
    if (IsDlgButtonChecked(win, IDC_MUTE) == BST_CHECKED) return;   /* stays muted; used when unmuted */
    unsigned st = setLevel(dests[curDest].type, dests[curDest].ch, levelPercentToRaw(pct));
    st |= setLevel(dests[curDest].type, dests[curDest].ch + 1, levelPercentToRaw(pct));
    if (st) errorBox(win, L"The volume couldn't be changed.", st);
}

static INT_PTR CALLBACK mainProc(HWND w, UINT m, WPARAM wp, LPARAM lp)
{
    switch (m) {
    case WM_INITDIALOG: {
        win = w;
        SendDlgItemMessageW(w, IDC_VOL, TBM_SETRANGE, TRUE, MAKELPARAM(0, 100));
        SendDlgItemMessageW(w, IDC_VOL, TBM_SETTICFREQ, 10, 0);
        SendDlgItemMessageW(w, IDC_VOL, TBM_SETLINESIZE, 0, 1);
        SendDlgItemMessageW(w, IDC_VOL, TBM_SETPAGESIZE, 0, 10);
        openDevice();
        listPresets(NULL);
        SetFocus(GetDlgItem(w, haveDev ? IDC_DEST : IDC_REFRESH));
        return FALSE;
    }
    case WM_HSCROLL:
        if ((HWND) lp == GetDlgItem(w, IDC_VOL) && !updating && haveDev) {
            int code = LOWORD(wp);
            if (code != TB_THUMBTRACK) setVolumeFromSlider();
        }
        return TRUE;
    case WM_COMMAND: {
        int id = LOWORD(wp), code = HIWORD(wp);
        if (id == IDC_DEST && code == CBN_SELCHANGE) { showRouting(); return TRUE; }
        if (id >= IDC_SRC0 && id <= IDC_SRC5 && code == BN_CLICKED && !updating) {
            int s = id - IDC_SRC0, on = IsDlgButtonChecked(w, id) == BST_CHECKED;
            unsigned st = setRoute(s, curDest, on);
            if (st) errorBox(w, L"The routing couldn't be changed.", st);
            updating = 1;
            CheckDlgButton(w, id, routeOn(s, curDest) ? BST_CHECKED : BST_UNCHECKED);   /* what the device says now */
            updating = 0;
            return TRUE;
        }
        if (id == IDC_MUTE && code == BN_CLICKED && !updating) {
            int mute = IsDlgButtonChecked(w, IDC_MUTE) == BST_CHECKED;
            unsigned v = mute ? 0 : levelPercentToRaw((int) SendDlgItemMessageW(w, IDC_VOL, TBM_GETPOS, 0, 0));
            unsigned st = setLevel(dests[curDest].type, dests[curDest].ch, v);
            st |= setLevel(dests[curDest].type, dests[curDest].ch + 1, v);
            if (st) errorBox(w, L"The output couldn't be muted or unmuted.", st);
            return TRUE;
        }
        if (id == IDC_PHONE && code == BN_CLICKED) {
            unsigned char b[4] = { (unsigned char) (IsDlgButtonChecked(w, IDC_PHONE) == BST_CHECKED) };
            unsigned st = api.vout(dev, 1, 0, 1, 0x2200, 0x100, 1, b, NULL, 1000);
            if (st) errorBox(w, L"Routing the headphones to the phone couldn't be changed.", st);
            showPhone();
            return TRUE;
        }
        if (id == IDC_REFRESH) { openDevice(); return TRUE; }
        if (id == IDC_DEFAULTS) {
            if (MessageBoxW(w, L"Set the routing and all output volumes back to Maono's defaults?",
                            L"PS22 Accessible Mixer", MB_YESNO | MB_ICONQUESTION) != IDYES) return TRUE;
            unsigned st = applyDefaults();
            for (int d = 0; d < NDST; d++) saveVolume(d, 100);
            if (st) errorBox(w, L"Some of the defaults couldn't be set.", st);
            showRouting();
            return TRUE;
        }
        if (id == IDC_SAVE) {
            wchar_t name[32] = L"";
            if (DialogBoxParamW(GetModuleHandleW(NULL), MAKEINTRESOURCEW(IDD_NAME), w, nameProc, (LPARAM) name) == 1) {
                wchar_t sec[64], probe[4];
                swprintf(sec, 64, L"Preset: %ls", name);
                if (GetPrivateProfileSectionW(sec, probe, 4, iniPath) > 0 &&
                    MessageBoxW(w, L"A preset with this name already exists. Replace it?", L"Save routing preset",
                                MB_YESNO | MB_ICONQUESTION) != IDYES) return TRUE;
                savePreset(name);
                listPresets(name);
                MessageBoxW(w, L"The preset was saved.", L"Save routing preset", MB_ICONINFORMATION);
            }
            return TRUE;
        }
        if (id == IDC_LOAD || id == IDC_DELETE) {
            wchar_t name[64] = L"";
            int k = (int) SendDlgItemMessageW(w, IDC_PRESET, CB_GETCURSEL, 0, 0);
            if (k < 0 || SendDlgItemMessageW(w, IDC_PRESET, CB_GETLBTEXT, k, (LPARAM) name) <= 0) {
                MessageBoxW(w, L"There are no saved presets yet.", L"PS22 Accessible Mixer", MB_ICONINFORMATION);
                return TRUE;
            }
            if (id == IDC_LOAD) {
                unsigned st = loadPreset(name);
                if (st) errorBox(w, L"Some of the preset couldn't be set.", st);
                showRouting();
                wchar_t msg[96]; swprintf(msg, 96, L"Loaded the preset %ls.", name);
                MessageBoxW(w, msg, L"PS22 Accessible Mixer", MB_ICONINFORMATION);
            } else {
                wchar_t msg[128]; swprintf(msg, 128, L"Delete the preset %ls?", name);
                if (MessageBoxW(w, msg, L"PS22 Accessible Mixer", MB_YESNO | MB_ICONQUESTION) == IDYES) {
                    wchar_t sec[64]; swprintf(sec, 64, L"Preset: %ls", name);
                    WritePrivateProfileStringW(sec, NULL, NULL, iniPath);
                    listPresets(NULL);
                }
            }
            return TRUE;
        }
        if (id == IDC_APPLY) {
            unsigned st = 0;
            int k = (int) SendDlgItemMessageW(w, IDC_RATE, CB_GETCURSEL, 0, 0);
            unsigned rate = k >= 0 ? (unsigned) SendDlgItemMessageW(w, IDC_RATE, CB_GETITEMDATA, k, 0) : 0, cur = 0;
            if (api.curRate) api.curRate(dev, &cur);
            if (rate && rate != cur && api.setRate) {
                st = api.setRate(dev, rate);
                if (st) { errorBox(w, L"The sample rate couldn't be changed. If a program is using the PS22 for audio, close it and try again.", st); showAudio(); return TRUE; }
            }
            if (asioInstance >= 0 && api.asioBuf) {
                memset(asioRaw, 0, sizeof asioRaw);
                api.asioInfo(asioInstance, asioRaw);
                k = (int) SendDlgItemMessageW(w, IDC_BUF, CB_GETCURSEL, 0, 0);
                unsigned size = k >= 0 ? (unsigned) SendDlgItemMessageW(w, IDC_BUF, CB_GETITEMDATA, k, 0) : asioRaw[7];
                unsigned flags = asioRaw[4];
                if (IsDlgButtonChecked(w, IDC_SAFE) == BST_CHECKED) flags |= 0x10000; else flags &= ~0x10000u;
                st = api.asioBuf(asioInstance, asioRaw[1], size, flags);
                if (st) errorBox(w, L"The ASIO buffer size or safe mode couldn't be changed.", st);
            }
            showAudio();
            if (!st) MessageBoxW(w, L"The audio settings were applied.", L"PS22 Accessible Mixer", MB_ICONINFORMATION);
            SetFocus(GetDlgItem(w, IDC_LATENCY));
            return TRUE;
        }
        if (id == IDCANCEL) { closeDevice(); EndDialog(w, 0); return TRUE; }
        return FALSE;
    }
    case WM_CLOSE:
        closeDevice(); EndDialog(w, 0); return TRUE;
    }
    return FALSE;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmd, int show)
{
    (void) prev; (void) cmd; (void) show;
    INITCOMMONCONTROLSEX icc = { sizeof icc, ICC_BAR_CLASSES | ICC_STANDARD_CLASSES };
    InitCommonControlsEx(&icc);
    HANDLE one = CreateMutexW(NULL, TRUE, L"PS22AccessibleMixer.Running");
    if (GetLastError() == ERROR_ALREADY_EXISTS) {
        HWND other = FindWindowW(NULL, L"PS22 Accessible Mixer");
        if (other) { ShowWindow(other, SW_RESTORE); SetForegroundWindow(other); }
        return 0;
    }
    initIni();
    loadDriver();
    DialogBoxParamW(inst, MAKEINTRESOURCEW(IDD_MAIN), NULL, mainProc, 0);
    if (one) CloseHandle(one);
    return 0;
}
