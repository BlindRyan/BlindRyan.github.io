// MP3 Video Maker: turns an audio file (MP3, WAV, M4A, FLAC, WMA) into an MP4
// video for YouTube, using a picture or a plain background with the song title.
// Standard Windows controls only, so JAWS, NVDA and Narrator can read everything.
// Encoding uses Windows Media Foundation (H.264 + AAC), so no ffmpeg is needed.

#ifndef UNICODE
#define UNICODE
#endif
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <commctrl.h>
#include <commdlg.h>
#include <shellapi.h>
#include <shlwapi.h>
#include <oleacc.h>
#include <initguid.h>
#include <wincodec.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <string>
#include <vector>
#include <algorithm>
using std::min; using std::max;
#include "art.hpp"

// UI Automation LiveSetting property, set through IAccPropServices
DEFINE_GUID(kLiveSettingProp, 0xc12bcd8e, 0x2a8e, 0x4950, 0x8a, 0xe7, 0x36, 0x25, 0x11, 0x1d, 0x58, 0xeb);
#define APP_NAME L"MP3 Video Maker"
#define VW 1920
#define VH 1080
#define FPS 2

enum {
    IDC_SONG = 101, IDC_SONG_BROWSE, IDC_ANALYZE, IDC_PICLIST, IDC_PICDESC, IDC_PIC_BROWSE, IDC_NEW_IDEAS, IDC_THUMB,
    IDC_TITLE, IDC_BG, IDC_OUT, IDC_OUT_BROWSE, IDC_MAKE, IDC_CANCEL,
    IDC_PROGRESS, IDC_STATUS, IDC_CLOSE
};
#define WM_APP_PROGRESS (WM_APP + 1)
#define WM_APP_DONE     (WM_APP + 2)
#define WM_APP_ANALYZED (WM_APP + 3)

static HWND g_hwnd, g_song, g_list, g_desc, g_title, g_bg, g_out, g_make, g_cancel, g_progress, g_status;
static HFONT g_font;
static HANDLE g_thread;
static volatile LONG g_cancelFlag;
static std::wstring g_lastTitleAuto;
static std::wstring g_picPath;          // the user's own picture, if any
static art::Analysis g_an;              // analysis of the current song
static uint32_t g_variation = 0;        // changes with "New picture ideas"
static volatile LONG g_analyzeGen = 0;
static std::wstring g_analyzedSong;   // song the picture ideas were made from

struct Job {
    std::wstring song, pic, title, out;
    COLORREF bg;
    int mode = 0;          // 0 plain background, 1 own picture file, 2 generated idea
    int idea = 0;
    uint32_t variation = 0;
    art::Analysis an;
};
struct Result {
    HRESULT hr;
    std::wstring message;
};

static const struct { const wchar_t* name; COLORREF c; } kColors[] = {
    {L"Black", RGB(0,0,0)}, {L"Dark blue", RGB(16,28,64)}, {L"Dark grey", RGB(40,40,44)},
    {L"Dark green", RGB(14,48,28)}, {L"Dark red", RGB(70,14,18)}, {L"Purple", RGB(52,22,72)},
};

static std::wstring GetText(HWND h) {
    int n = GetWindowTextLengthW(h);
    std::wstring s(n, L'\0');
    if (n) GetWindowTextW(h, &s[0], n + 1);
    // trim
    size_t a = s.find_first_not_of(L" \t\r\n\"");
    size_t b = s.find_last_not_of(L" \t\r\n\"");
    if (a == std::wstring::npos) return L"";
    return s.substr(a, b - a + 1);
}

#ifndef EVENT_OBJECT_LIVEREGIONCHANGED
#define EVENT_OBJECT_LIVEREGIONCHANGED 0x8019
#endif
// Status line: a "live region", so screen readers announce it when it changes.
static void SetStatus(const std::wstring& s) {
    SetWindowTextW(g_status, s.c_str());
    NotifyWinEvent(EVENT_OBJECT_LIVEREGIONCHANGED, g_status, OBJID_CLIENT, CHILDID_SELF);
}

static std::wstring TitleFromPath(const std::wstring& p) {
    std::wstring name = PathFindFileNameW(p.c_str());
    size_t dot = name.rfind(L'.');
    if (dot != std::wstring::npos) name = name.substr(0, dot);
    for (auto& ch : name) if (ch == L'_') ch = L' ';
    return name;
}

static std::wstring OutFromSong(const std::wstring& p) {
    std::wstring o = p;
    size_t dot = o.rfind(L'.');
    size_t slash = o.find_last_of(L"\\/");
    if (dot != std::wstring::npos && (slash == std::wstring::npos || dot > slash)) o = o.substr(0, dot);
    return o + L".mp4";
}

static void OnSongChosen(const std::wstring& path) {
    SetWindowTextW(g_song, path.c_str());
    std::wstring cur = GetText(g_title);
    if (cur.empty() || cur == g_lastTitleAuto) {
        g_lastTitleAuto = TitleFromPath(path);
        SetWindowTextW(g_title, g_lastTitleAuto.c_str());
    }
    SetWindowTextW(g_out, OutFromSong(path).c_str());
}
static void StartAnalysis(const std::wstring& song);

// ---------- picture building ----------

static HRESULT LoadPicture(const std::wstring& path, std::vector<BYTE>& px, UINT& w, UINT& h) {
    IWICImagingFactory* f = nullptr;
    HRESULT hr = CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&f));
    if (FAILED(hr)) return hr;
    IWICBitmapDecoder* dec = nullptr; IWICBitmapFrameDecode* fr = nullptr; IWICFormatConverter* conv = nullptr;
    hr = f->CreateDecoderFromFilename(path.c_str(), nullptr, GENERIC_READ, WICDecodeMetadataCacheOnDemand, &dec);
    if (SUCCEEDED(hr)) hr = dec->GetFrame(0, &fr);
    if (SUCCEEDED(hr)) hr = f->CreateFormatConverter(&conv);
    if (SUCCEEDED(hr)) hr = conv->Initialize(fr, GUID_WICPixelFormat32bppBGR, WICBitmapDitherTypeNone, nullptr, 0, WICBitmapPaletteTypeCustom);
    if (SUCCEEDED(hr)) hr = conv->GetSize(&w, &h);
    if (SUCCEEDED(hr)) { px.resize((size_t)w * h * 4); hr = conv->CopyPixels(nullptr, w * 4, (UINT)px.size(), px.data()); }
    if (conv) conv->Release(); if (fr) fr->Release(); if (dec) dec->Release(); f->Release();
    return hr;
}

// Builds the single 1920x1080 frame, top-down BGRX.
static HRESULT BuildFrame(const Job& job, std::vector<BYTE>& frame, std::wstring& err) {
    BITMAPINFO bi = {};
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = VW; bi.bmiHeader.biHeight = -VH;
    bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32; bi.bmiHeader.biCompression = BI_RGB;
    void* bits = nullptr;
    HDC dc = CreateCompatibleDC(nullptr);
    HBITMAP bmp = CreateDIBSection(dc, &bi, DIB_RGB_COLORS, &bits, nullptr, 0);
    if (!bmp) { DeleteDC(dc); err = L"Couldn't create the picture in memory."; return E_OUTOFMEMORY; }
    HGDIOBJ old = SelectObject(dc, bmp);
    HBRUSH br = CreateSolidBrush(job.bg);
    RECT all = {0, 0, VW, VH};
    FillRect(dc, &all, br);
    DeleteObject(br);

    bool havePic = false;
    if (job.mode == 2) {
        GdiFlush();
        std::string n, a;
        art::Render(job.idea, job.an, job.variation, VW, VH, (uint8_t*)bits, n, a);
        havePic = true;
    } else if (job.mode == 1 && !job.pic.empty()) {
        std::vector<BYTE> px; UINT w = 0, h = 0;
        HRESULT hr = LoadPicture(job.pic, px, w, h);
        if (FAILED(hr) || !w || !h) {
            SelectObject(dc, old); DeleteObject(bmp); DeleteDC(dc);
            err = L"Couldn't open the picture. Use a JPG, PNG, BMP or GIF file.";
            return FAILED(hr) ? hr : E_FAIL;
        }
        double s = min((double)VW / w, (double)VH / h);
        int dw = (int)(w * s + 0.5), dh = (int)(h * s + 0.5);
        BITMAPINFO pb = bi; pb.bmiHeader.biWidth = (LONG)w; pb.bmiHeader.biHeight = -(LONG)h;
        SetStretchBltMode(dc, HALFTONE); SetBrushOrgEx(dc, 0, 0, nullptr);
        StretchDIBits(dc, (VW - dw) / 2, (VH - dh) / 2, dw, dh, 0, 0, w, h, px.data(), &pb, DIB_RGB_COLORS, SRCCOPY);
        havePic = true;
    }

    if (!job.title.empty()) {
        SetBkMode(dc, TRANSPARENT);
        SetTextColor(dc, RGB(255, 255, 255));
        int size = havePic ? 64 : 96;
        HFONT f = CreateFontW(-size, 0, 0, 0, FW_SEMIBOLD, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
                              ANTIALIASED_QUALITY, 0, L"Segoe UI");
        HGDIOBJ of = SelectObject(dc, f);
        RECT r = {120, 0, VW - 120, VH};
        RECT m = r;
        DrawTextW(dc, job.title.c_str(), -1, &m, DT_CENTER | DT_WORDBREAK | DT_CALCRECT | DT_NOPREFIX);
        int th = m.bottom - m.top;
        if (havePic) {
            // dark band along the bottom so the title is readable over any picture
            int bandTop = VH - th - 80;
            BYTE* p = (BYTE*)bits;
            GdiFlush();
            for (int y = max(bandTop, 0); y < VH; y++)
                for (int x = 0; x < VW; x++) {
                    BYTE* q = p + ((size_t)y * VW + x) * 4;
                    q[0] = q[0] * 35 / 100; q[1] = q[1] * 35 / 100; q[2] = q[2] * 35 / 100;
                }
            r.top = bandTop + 40; r.bottom = r.top + th;
        } else {
            r.top = (VH - th) / 2; r.bottom = r.top + th;
        }
        DrawTextW(dc, job.title.c_str(), -1, &r, DT_CENTER | DT_WORDBREAK | DT_NOPREFIX);
        SelectObject(dc, of); DeleteObject(f);
    }
    GdiFlush();
    frame.assign((BYTE*)bits, (BYTE*)bits + (size_t)VW * VH * 4);
    for (size_t i = 3; i < frame.size(); i += 4) frame[i] = 255;
    SelectObject(dc, old); DeleteObject(bmp); DeleteDC(dc);
    return S_OK;
}

// ---------- encoding ----------

#define CHECK(x, msg) do { hr = (x); if (FAILED(hr)) { res->message = msg; goto done; } } while (0)

static HRESULT WriteVideoFrame(IMFSinkWriter* w, DWORD stream, const std::vector<BYTE>& frame, LONGLONG t, LONGLONG d) {
    IMFMediaBuffer* buf = nullptr; IMFSample* s = nullptr; BYTE* p = nullptr;
    HRESULT hr = MFCreateMemoryBuffer((DWORD)frame.size(), &buf);
    if (SUCCEEDED(hr)) hr = buf->Lock(&p, nullptr, nullptr);
    if (SUCCEEDED(hr)) { memcpy(p, frame.data(), frame.size()); buf->Unlock(); hr = buf->SetCurrentLength((DWORD)frame.size()); }
    if (SUCCEEDED(hr)) hr = MFCreateSample(&s);
    if (SUCCEEDED(hr)) hr = s->AddBuffer(buf);
    if (SUCCEEDED(hr)) hr = s->SetSampleTime(t);
    if (SUCCEEDED(hr)) hr = s->SetSampleDuration(d);
    if (SUCCEEDED(hr)) hr = w->WriteSample(stream, s);
    if (s) s->Release(); if (buf) buf->Release();
    return hr;
}

static DWORD WINAPI EncodeThread(LPVOID param) {
    Job* job = (Job*)param;
    Result* res = new Result{S_OK, L""};
    HRESULT hr = S_OK;
    IMFSourceReader* reader = nullptr; IMFSinkWriter* writer = nullptr;
    IMFMediaType *pcm = nullptr, *cur = nullptr, *aOut = nullptr, *vOut = nullptr, *vIn = nullptr;
    IMFAttributes* wattr = nullptr;
    DWORD aStream = 0, vStream = 0;
    UINT32 rate = 0, ch = 0;
    LONGLONG duration = 0, nextFrame = 0, base = -1, lastEnd = 0;
    const LONGLONG frameDur = 10000000LL / FPS;
    std::vector<BYTE> frame;
    bool began = false;
    int lastPct = -1;

    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    MFStartup(MF_VERSION);

    PostMessageW(g_hwnd, WM_APP_PROGRESS, 0, (LPARAM)new std::wstring(L"Preparing the picture"));
    CHECK(BuildFrame(*job, frame, res->message), res->message.empty() ? L"Couldn't build the picture." : res->message);

    CHECK(MFCreateSourceReaderFromURL(job->song.c_str(), nullptr, &reader),
          L"Couldn't open the song. Check that it's an MP3, WAV, M4A, FLAC or WMA file.");
    reader->SetStreamSelection((DWORD)MF_SOURCE_READER_ALL_STREAMS, FALSE);
    CHECK(reader->SetStreamSelection((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, TRUE), L"The song file has no audio in it.");
    {
        PROPVARIANT v; PropVariantInit(&v);
        if (SUCCEEDED(reader->GetPresentationAttribute((DWORD)MF_SOURCE_READER_MEDIASOURCE, MF_PD_DURATION, &v)))
            duration = (LONGLONG)v.uhVal.QuadPart;
        PropVariantClear(&v);
    }
    CHECK(MFCreateMediaType(&pcm), L"Media Foundation error.");
    pcm->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
    pcm->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
    pcm->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
    CHECK(reader->SetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, nullptr, pcm),
          L"Windows can't decode this song file.");
    CHECK(reader->GetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, &cur), L"Windows can't decode this song file.");
    cur->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &rate);
    cur->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &ch);
    if ((rate != 44100 && rate != 48000) || ch < 1 || ch > 2) {
        // ask the reader to convert to 44.1 kHz stereo, which YouTube's AAC encoder accepts
        UINT32 want = (rate > 44100) ? 48000 : 44100;
        pcm->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, want);
        pcm->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, 2);
        pcm->SetUINT32(MF_MT_AUDIO_BLOCK_ALIGNMENT, 4);
        pcm->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, want * 4);
        cur->Release(); cur = nullptr;
        CHECK(reader->SetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, nullptr, pcm),
              L"This song's sample rate isn't supported. Save it at 44.1 kHz or 48 kHz and try again.");
        CHECK(reader->GetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, &cur), L"Windows can't decode this song file.");
        cur->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &rate);
        cur->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &ch);
    }

    DeleteFileW(job->out.c_str());
    MFCreateAttributes(&wattr, 2);
    wattr->SetUINT32(MF_READWRITE_ENABLE_HARDWARE_TRANSFORMS, FALSE);
    wattr->SetGUID(MF_TRANSCODE_CONTAINERTYPE, MFTranscodeContainerType_MPEG4);
    CHECK(MFCreateSinkWriterFromURL(job->out.c_str(), nullptr, wattr, &writer),
          L"Couldn't create the video file. Check the folder exists and you can save there.");

    // video: H.264 1920x1080
    MFCreateMediaType(&vOut);
    vOut->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    vOut->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_H264);
    vOut->SetUINT32(MF_MT_AVG_BITRATE, 2000000);
    vOut->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
    MFSetAttributeSize(vOut, MF_MT_FRAME_SIZE, VW, VH);
    MFSetAttributeRatio(vOut, MF_MT_FRAME_RATE, FPS, 1);
    MFSetAttributeRatio(vOut, MF_MT_PIXEL_ASPECT_RATIO, 1, 1);
    CHECK(writer->AddStream(vOut, &vStream), L"Windows' H.264 video encoder isn't available.");
    MFCreateMediaType(&vIn);
    vIn->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    vIn->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_RGB32);
    vIn->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
    vIn->SetUINT32(MF_MT_DEFAULT_STRIDE, (UINT32)(VW * 4)); // top-down rows
    MFSetAttributeSize(vIn, MF_MT_FRAME_SIZE, VW, VH);
    MFSetAttributeRatio(vIn, MF_MT_FRAME_RATE, FPS, 1);
    MFSetAttributeRatio(vIn, MF_MT_PIXEL_ASPECT_RATIO, 1, 1);
    CHECK(writer->SetInputMediaType(vStream, vIn, nullptr), L"Windows' video encoder refused the picture format.");

    // audio: AAC 192 kbps
    MFCreateMediaType(&aOut);
    aOut->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
    aOut->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_AAC);
    aOut->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
    aOut->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, rate);
    aOut->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, ch);
    aOut->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, 24000);
    CHECK(writer->AddStream(aOut, &aStream), L"Windows' AAC audio encoder isn't available.");
    CHECK(writer->SetInputMediaType(aStream, cur, nullptr), L"Windows' AAC encoder refused the song's audio format.");

    CHECK(writer->BeginWriting(), L"Couldn't start writing the video.");
    began = true;

    for (;;) {
        if (g_cancelFlag) { hr = E_ABORT; res->message = L"Cancelled."; goto done; }
        DWORD idx = 0, flags = 0; LONGLONG ts = 0; IMFSample* s = nullptr;
        CHECK(reader->ReadSample((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, 0, &idx, &flags, &ts, &s),
              L"Error while reading the song.");
        if (flags & MF_SOURCE_READERF_ENDOFSTREAM) { if (s) s->Release(); break; }
        if (!s) continue;
        if (base < 0) base = ts;
        LONGLONG t = ts - base, d = 0;
        s->GetSampleDuration(&d);
        s->SetSampleTime(t);
        while (nextFrame <= t) {
            hr = WriteVideoFrame(writer, vStream, frame, nextFrame, frameDur);
            if (FAILED(hr)) { s->Release(); res->message = L"Error while encoding the video."; goto done; }
            nextFrame += frameDur;
        }
        hr = writer->WriteSample(aStream, s);
        s->Release();
        if (FAILED(hr)) { res->message = L"Error while encoding the audio."; goto done; }
        if (t + d > lastEnd) lastEnd = t + d;
        if (duration > 0) {
            int pct = (int)min<LONGLONG>(99LL, (t * 100) / duration);
            if (pct != lastPct) { lastPct = pct; PostMessageW(g_hwnd, WM_APP_PROGRESS, pct + 1, 0); }
        }
    }
    while (nextFrame < lastEnd) {
        LONGLONG d = min<LONGLONG>(frameDur, lastEnd - nextFrame);
        CHECK(WriteVideoFrame(writer, vStream, frame, nextFrame, d), L"Error while encoding the video.");
        nextFrame += frameDur;
    }
    PostMessageW(g_hwnd, WM_APP_PROGRESS, 0, (LPARAM)new std::wstring(L"Finishing the video file"));
    CHECK(writer->Finalize(), L"Couldn't finish writing the video file.");
    began = false;

done:
    if (writer) writer->Release();
    if (FAILED(hr) && began) DeleteFileW(job->out.c_str());
    if (FAILED(hr)) DeleteFileW(job->out.c_str());
    if (reader) reader->Release();
    if (pcm) pcm->Release(); if (cur) cur->Release();
    if (aOut) aOut->Release(); if (vOut) vOut->Release(); if (vIn) vIn->Release();
    if (wattr) wattr->Release();
    MFShutdown();
    CoUninitialize();
    res->hr = hr;
    PostMessageW(g_hwnd, WM_APP_DONE, 0, (LPARAM)res);
    delete job;
    return 0;
}

// ---------- song analysis (runs when a song is chosen) ----------

struct AnalyzeJob { std::wstring song; LONG gen; };
struct AnalyzeResult { art::Analysis an; LONG gen; };

static bool DecodeMono(const std::wstring& path, std::vector<float>& out, int& sr) {
    IMFSourceReader* rd = nullptr; IMFMediaType* t = nullptr; IMFMediaType* cur = nullptr;
    bool ok = false;
    if (FAILED(MFCreateSourceReaderFromURL(path.c_str(), nullptr, &rd))) return false;
    rd->SetStreamSelection((DWORD)MF_SOURCE_READER_ALL_STREAMS, FALSE);
    rd->SetStreamSelection((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, TRUE);
    MFCreateMediaType(&t);
    t->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
    t->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
    t->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
    UINT32 rate = 0, ch = 0;
    if (SUCCEEDED(rd->SetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, nullptr, t)) &&
        SUCCEEDED(rd->GetCurrentMediaType((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, &cur))) {
        cur->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &rate);
        cur->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &ch);
    }
    if (rate && ch) {
        int k = max(1, (int)(rate / 11025));
        sr = (int)rate / k;
        double acc = 0; int n = 0;
        for (;;) {
            DWORD idx, flags = 0; LONGLONG ts; IMFSample* smp = nullptr;
            if (FAILED(rd->ReadSample((DWORD)MF_SOURCE_READER_FIRST_AUDIO_STREAM, 0, &idx, &flags, &ts, &smp))) break;
            if (flags & MF_SOURCE_READERF_ENDOFSTREAM) { if (smp) smp->Release(); ok = true; break; }
            if (!smp) continue;
            IMFMediaBuffer* buf = nullptr;
            if (SUCCEEDED(smp->ConvertToContiguousBuffer(&buf))) {
                BYTE* p = nullptr; DWORD len = 0;
                if (SUCCEEDED(buf->Lock(&p, nullptr, &len))) {
                    const short* s16 = (const short*)p; size_t frames = len / (2 * ch);
                    for (size_t i = 0; i < frames; i++) {
                        double v = 0; for (UINT32 c = 0; c < ch; c++) v += s16[i * ch + c];
                        acc += v / ch / 32768.0;
                        if (++n == k) { out.push_back((float)(acc / k)); acc = 0; n = 0; }
                    }
                    buf->Unlock();
                }
                buf->Release();
            }
            smp->Release();
            if (out.size() > (size_t)sr * 60 * 20) { ok = true; break; } // 20 minutes is plenty
        }
    }
    if (cur) cur->Release(); if (t) t->Release(); rd->Release();
    return ok && !out.empty();
}

static DWORD WINAPI AnalyzeThread(LPVOID param) {
    AnalyzeJob* job = (AnalyzeJob*)param;
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    MFStartup(MF_VERSION);
    AnalyzeResult* r = new AnalyzeResult;
    r->gen = job->gen;
    std::vector<float> x; int sr = 11025;
    if (DecodeMono(job->song, x, sr)) r->an = art::Analyze(x, sr);
    MFShutdown();
    CoUninitialize();
    PostMessageW(g_hwnd, WM_APP_ANALYZED, 0, (LPARAM)r);
    delete job;
    return 0;
}

static std::wstring Widen(const std::string& s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0);
    std::wstring w(n > 0 ? n - 1 : 0, L'\0');
    if (n > 1) MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, &w[0], n);
    return w;
}

static std::wstring ColorName() {
    int sel = (int)SendMessageW(g_bg, CB_GETCURSEL, 0, 0);
    std::wstring n = kColors[sel < 0 ? 0 : sel].name;
    for (auto& ch : n) ch = towlower(ch);
    return n;
}

// Picture kinds: 0 plain background, 1 own file, 2.. generated idea (kind - 2).
// In the list, the ideas come first, then plain, then own file.
static int ListCount() { return 2 + (g_an.valid ? art::kDesigns : 0); }
static int KindAt(int pos) {
    if (pos < 0) pos = 0;
    if (!g_an.valid) return pos >= 1 ? 1 : 0;
    if (pos < art::kDesigns) return pos + 2;
    return pos == art::kDesigns ? 0 : 1;
}
static int PosOf(int kind) {
    if (!g_an.valid) return kind >= 2 ? 0 : kind;
    if (kind >= 2) return min(kind - 2, art::kDesigns - 1);
    return art::kDesigns + kind;
}
static int SelectedKind() { return KindAt((int)SendMessageW(g_list, LB_GETCURSEL, 0, 0)); }

// Text for a picture kind
static std::wstring PictureText(int i, bool full) {
    const wchar_t* titleNote = L" The title, if there is one, appears in white letters on a dark strip along the bottom.";
    if (i == 0) return L"Plain background: " + ColorName() + L", with the title in large white letters in the middle. Change the color with Background color.";
    if (i == 1) {
        if (g_picPath.empty()) return L"My own picture file: none chosen yet. Use Browse for picture to choose one.";
        return std::wstring(L"My own picture file: ") + PathFindFileNameW(g_picPath.c_str()) + L". It's fitted to the video without stretching." + (full ? titleNote : L"");
    }
    std::string name, alt;
    art::Render(i - 2, g_an, g_variation, VW, VH, nullptr, name, alt);
    return Widen(name) + L": " + Widen(alt) + (full ? titleNote : L"");
}

static void UpdateDescription() {
    SetWindowTextW(g_desc, PictureText(SelectedKind(), true).c_str());
}

static void FillPictureList(int kind) {
    SendMessageW(g_list, LB_RESETCONTENT, 0, 0);
    int n = ListCount();
    for (int pos = 0; pos < n; pos++) SendMessageW(g_list, LB_ADDSTRING, 0, (LPARAM)PictureText(KindAt(pos), false).c_str());
    int sel = PosOf(kind);
    SendMessageW(g_list, LB_SETCURSEL, sel, 0);
    UpdateDescription();
    // tell screen readers the list changed under them
    NotifyWinEvent(EVENT_OBJECT_REORDER, g_list, OBJID_CLIENT, CHILDID_SELF);
    if (GetFocus() == g_list) {
        NotifyWinEvent(EVENT_OBJECT_SELECTION, g_list, OBJID_CLIENT, sel + 1);
        NotifyWinEvent(EVENT_OBJECT_FOCUS, g_list, OBJID_CLIENT, sel + 1);
    }
}

static void StartAnalysis(const std::wstring& song) {
    g_analyzedSong = song;
    g_an = art::Analysis();
    int k = SelectedKind();
    FillPictureList(k >= 2 ? 0 : k);
    AnalyzeJob* j = new AnalyzeJob{song, InterlockedIncrement(&g_analyzeGen)};
    HANDLE th = CreateThread(nullptr, 0, AnalyzeThread, j, 0, nullptr);
    if (th) CloseHandle(th);
    SetStatus(L"Analyzing your song for picture ideas. This takes a few seconds.");
}

// ---------- thumbnail ----------

static HRESULT SaveJpeg(const std::vector<BYTE>& frame, const std::wstring& path) {
    IWICImagingFactory* f = nullptr; IWICBitmap* bmp = nullptr; IWICBitmapScaler* sc = nullptr;
    IWICStream* st = nullptr; IWICBitmapEncoder* enc = nullptr; IWICBitmapFrameEncode* fe = nullptr; IPropertyBag2* props = nullptr;
    HRESULT hr = CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&f));
    if (SUCCEEDED(hr)) hr = f->CreateBitmapFromMemory(VW, VH, GUID_WICPixelFormat32bppBGR, VW * 4, (UINT)frame.size(), (BYTE*)frame.data(), &bmp);
    if (SUCCEEDED(hr)) hr = f->CreateBitmapScaler(&sc);
    if (SUCCEEDED(hr)) hr = sc->Initialize(bmp, 1280, 720, WICBitmapInterpolationModeFant);
    if (SUCCEEDED(hr)) hr = f->CreateStream(&st);
    if (SUCCEEDED(hr)) hr = st->InitializeFromFilename(path.c_str(), GENERIC_WRITE);
    if (SUCCEEDED(hr)) hr = f->CreateEncoder(GUID_ContainerFormatJpeg, nullptr, &enc);
    if (SUCCEEDED(hr)) hr = enc->Initialize(st, WICBitmapEncoderNoCache);
    if (SUCCEEDED(hr)) hr = enc->CreateNewFrame(&fe, &props);
    if (SUCCEEDED(hr)) {
        PROPBAG2 opt = {}; opt.pstrName = (LPOLESTR)L"ImageQuality";
        VARIANT v; VariantInit(&v); v.vt = VT_R4; v.fltVal = 0.92f;
        props->Write(1, &opt, &v);
        hr = fe->Initialize(props);
    }
    if (SUCCEEDED(hr)) hr = fe->SetSize(1280, 720);
    WICPixelFormatGUID pf = GUID_WICPixelFormat24bppBGR;
    if (SUCCEEDED(hr)) hr = fe->SetPixelFormat(&pf);
    IWICFormatConverter* conv = nullptr;
    if (SUCCEEDED(hr)) hr = f->CreateFormatConverter(&conv);
    if (SUCCEEDED(hr)) hr = conv->Initialize(sc, pf, WICBitmapDitherTypeNone, nullptr, 0, WICBitmapPaletteTypeCustom);
    if (SUCCEEDED(hr)) hr = fe->WriteSource(conv, nullptr);
    if (SUCCEEDED(hr)) hr = fe->Commit();
    if (SUCCEEDED(hr)) hr = enc->Commit();
    if (conv) conv->Release(); if (props) props->Release(); if (fe) fe->Release(); if (enc) enc->Release();
    if (st) st->Release(); if (sc) sc->Release(); if (bmp) bmp->Release(); if (f) f->Release();
    return hr;
}

// ---------- UI ----------

static bool AskFile(HWND owner, bool save, const wchar_t* filter, const wchar_t* title, std::wstring& path, const wchar_t* defExt = nullptr) {
    wchar_t buf[MAX_PATH * 4] = {};
    if (!path.empty()) lstrcpynW(buf, path.c_str(), MAX_PATH * 4);
    OPENFILENAMEW of = {sizeof(of)};
    of.hwndOwner = owner; of.lpstrFilter = filter; of.lpstrFile = buf; of.nMaxFile = MAX_PATH * 4;
    of.lpstrTitle = title; of.lpstrDefExt = defExt;
    of.Flags = OFN_EXPLORER | OFN_HIDEREADONLY | (save ? OFN_OVERWRITEPROMPT : OFN_FILEMUSTEXIST);
    BOOL ok = save ? GetSaveFileNameW(&of) : GetOpenFileNameW(&of);
    if (ok) path = buf;
    return ok != 0;
}

static void SetBusy(bool busy) {
    int ids[] = {IDC_SONG, IDC_SONG_BROWSE, IDC_ANALYZE, IDC_PICLIST, IDC_PIC_BROWSE, IDC_NEW_IDEAS, IDC_THUMB, IDC_TITLE, IDC_BG, IDC_OUT, IDC_OUT_BROWSE, IDC_MAKE};
    for (int id : ids) EnableWindow(GetDlgItem(g_hwnd, id), !busy);
    EnableWindow(g_cancel, busy);
    if (busy) SetFocus(g_cancel);
}

// Reads the window into a job. Returns null (after telling the user) if something's missing.
static Job* ReadJob(bool needSong) {
    Job* job = new Job;
    job->song = GetText(g_song);
    job->pic = g_picPath;
    job->title = GetText(g_title);
    job->out = GetText(g_out);
    int sel = (int)SendMessageW(g_bg, CB_GETCURSEL, 0, 0);
    job->bg = kColors[sel < 0 ? 0 : sel].c;
    int p = SelectedKind();
    job->mode = p <= 0 ? 0 : (p == 1 ? 1 : 2);
    job->idea = p - 2;
    job->variation = g_variation;
    job->an = g_an;
    if (needSong && (job->song.empty() || !PathFileExistsW(job->song.c_str()))) {
        delete job;
        MessageBoxW(g_hwnd, L"Choose a song file first.", APP_NAME, MB_ICONWARNING);
        SetFocus(g_song); return nullptr;
    }
    if (job->mode == 1 && (job->pic.empty() || !PathFileExistsW(job->pic.c_str()))) {
        delete job;
        MessageBoxW(g_hwnd, L"No picture file is chosen. Use Browse for picture, or choose another item in the Picture list.", APP_NAME, MB_ICONWARNING);
        SetFocus(g_list); return nullptr;
    }
    return job;
}

static void SaveThumbnail() {
    Job* job = ReadJob(false);
    if (!job) return;
    std::wstring path = job->song.empty() ? L"thumbnail.jpg" : OutFromSong(job->song);
    if (!job->song.empty()) path = path.substr(0, path.size() - 4) + L" thumbnail.jpg";
    if (!AskFile(g_hwnd, true, L"JPEG picture\0*.jpg\0", L"Save thumbnail as", path, L"jpg")) { delete job; return; }
    std::vector<BYTE> frame; std::wstring err;
    HRESULT hr = BuildFrame(*job, frame, err);
    if (SUCCEEDED(hr)) hr = SaveJpeg(frame, path);
    delete job;
    if (SUCCEEDED(hr)) {
        SetStatus(L"Thumbnail saved as " + path);
        MessageBoxW(g_hwnd, (L"Thumbnail saved, 1280 by 720, ready for YouTube's custom thumbnail:\n" + path).c_str(), APP_NAME, MB_ICONINFORMATION);
    } else {
        MessageBoxW(g_hwnd, (err.empty() ? std::wstring(L"Couldn't save the thumbnail.") : err).c_str(), APP_NAME, MB_ICONERROR);
    }
}

static void StartJob() {
    Job* job = ReadJob(true);
    if (!job) return;
    if (job->out.empty()) job->out = OutFromSong(job->song);
    if (_wcsicmp(PathFindExtensionW(job->out.c_str()), L".mp4") != 0) job->out += L".mp4";
    SetWindowTextW(g_out, job->out.c_str());
    if (PathFileExistsW(job->out.c_str())) {
        std::wstring q = L"This video already exists:\n" + job->out + L"\n\nReplace it?";
        if (MessageBoxW(g_hwnd, q.c_str(), APP_NAME, MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2) != IDYES) {
            delete job; SetFocus(g_out); return;
        }
    }
    g_cancelFlag = 0;
    SendMessageW(g_progress, PBM_SETPOS, 0, 0);
    SetStatus(L"Making video, 0 percent");
    SetBusy(true);
    g_thread = CreateThread(nullptr, 0, EncodeThread, job, 0, nullptr);
}

// A multi-line edit normally keeps Tab and Enter for itself, which traps keyboard users.
// This makes the read-only description box hand Tab, Shift+Tab and Enter back to the window.
static LRESULT CALLBACK DescProc(HWND h, UINT m, WPARAM w, LPARAM l, UINT_PTR, DWORD_PTR) {
    if (m == WM_GETDLGCODE) {
        LRESULT r = DefSubclassProc(h, m, w, l);
        r &= ~(DLGC_WANTALLKEYS | DLGC_WANTTAB | DLGC_WANTMESSAGE);
        if (l) {
            MSG* msg = (MSG*)l;
            if (msg->message == WM_KEYDOWN && (msg->wParam == VK_TAB || msg->wParam == VK_RETURN || msg->wParam == VK_ESCAPE))
                r &= ~DLGC_WANTMESSAGE;
        }
        return r;
    }
    return DefSubclassProc(h, m, w, l);
}

static HWND MakeCtl(const wchar_t* cls, const wchar_t* text, DWORD style, int x, int y, int w, int h, int id, DWORD ex = 0) {
    HWND c = CreateWindowExW(ex, cls, text, WS_CHILD | WS_VISIBLE | style, x, y, w, h, g_hwnd, (HMENU)(INT_PTR)id, GetModuleHandleW(nullptr), nullptr);
    SendMessageW(c, WM_SETFONT, (WPARAM)g_font, TRUE);
    return c;
}

static LRESULT CALLBACK WndProc(HWND h, UINT m, WPARAM w, LPARAM l) {
    switch (m) {
    case WM_CREATE: {
        g_hwnd = h;
        NONCLIENTMETRICSW ncm = {sizeof(ncm)};
        SystemParametersInfoW(SPI_GETNONCLIENTMETRICS, sizeof(ncm), &ncm, 0);
        g_font = CreateFontIndirectW(&ncm.lfMessageFont);
        int y = 14, L = 14, W = 600;
        // Each label comes right before its control, so screen readers use it as the control's name.
        MakeCtl(L"STATIC", L"&Song file (MP3, WAV, M4A, FLAC or WMA):", 0, L, y, W, 20, -1); y += 22;
        g_song = MakeCtl(L"EDIT", L"", WS_TABSTOP | WS_BORDER | ES_AUTOHSCROLL, L, y, 470, 26, IDC_SONG);
        MakeCtl(L"BUTTON", L"&Browse for song...", WS_TABSTOP | BS_PUSHBUTTON, L + 480, y - 1, 140, 28, IDC_SONG_BROWSE); y += 32;
        MakeCtl(L"BUTTON", L"Analy&ze song for picture ideas", WS_TABSTOP | BS_PUSHBUTTON, L + 380, y - 1, 240, 28, IDC_ANALYZE); y += 40;

        MakeCtl(L"STATIC", L"&Picture (picture ideas appear here after a song is chosen):", 0, L, y, W + 20, 20, -1); y += 22;
        g_list = MakeCtl(L"LISTBOX", L"", WS_TABSTOP | WS_BORDER | WS_VSCROLL | LBS_NOTIFY | LBS_NOINTEGRALHEIGHT, L, y, 620, 120, IDC_PICLIST); y += 128;
        MakeCtl(L"STATIC", L"Picture &description:", 0, L, y, W, 20, -1); y += 22;
        g_desc = MakeCtl(L"EDIT", L"", WS_TABSTOP | WS_BORDER | WS_VSCROLL | ES_MULTILINE | ES_READONLY | ES_AUTOVSCROLL, L, y, 620, 84, IDC_PICDESC);
        SetWindowSubclass(g_desc, DescProc, 1, 0); y += 92;
        MakeCtl(L"BUTTON", L"Browse for p&icture...", WS_TABSTOP | BS_PUSHBUTTON, L, y, 190, 30, IDC_PIC_BROWSE);
        MakeCtl(L"BUTTON", L"&New picture ideas", WS_TABSTOP | BS_PUSHBUTTON, L + 200, y, 190, 30, IDC_NEW_IDEAS);
        MakeCtl(L"BUTTON", L"Save t&humbnail...", WS_TABSTOP | BS_PUSHBUTTON, L + 400, y, 220, 30, IDC_THUMB); y += 44;

        MakeCtl(L"STATIC", L"&Title shown on the video (leave empty for none):", 0, L, y, W, 20, -1); y += 22;
        g_title = MakeCtl(L"EDIT", L"", WS_TABSTOP | WS_BORDER | ES_AUTOHSCROLL, L, y, 620, 26, IDC_TITLE); y += 40;

        MakeCtl(L"STATIC", L"Back&ground color:", 0, L, y, W, 20, -1); y += 22;
        g_bg = MakeCtl(L"COMBOBOX", L"", WS_TABSTOP | CBS_DROPDOWNLIST | WS_VSCROLL, L, y, 240, 200, IDC_BG);
        for (auto& c : kColors) SendMessageW(g_bg, CB_ADDSTRING, 0, (LPARAM)c.name);
        SendMessageW(g_bg, CB_SETCURSEL, 0, 0); y += 42;
        FillPictureList(0);

        MakeCtl(L"STATIC", L"Save video &as (MP4):", 0, L, y, W, 20, -1); y += 22;
        g_out = MakeCtl(L"EDIT", L"", WS_TABSTOP | WS_BORDER | ES_AUTOHSCROLL, L, y, 470, 26, IDC_OUT);
        MakeCtl(L"BUTTON", L"Choose &where...", WS_TABSTOP | BS_PUSHBUTTON, L + 480, y - 1, 140, 28, IDC_OUT_BROWSE); y += 46;

        g_make = MakeCtl(L"BUTTON", L"&Make video", WS_TABSTOP | BS_DEFPUSHBUTTON, L, y, 160, 32, IDC_MAKE);
        g_cancel = MakeCtl(L"BUTTON", L"&Cancel", WS_TABSTOP | BS_PUSHBUTTON, L + 170, y, 120, 32, IDC_CANCEL);
        MakeCtl(L"BUTTON", L"Cl&ose", WS_TABSTOP | BS_PUSHBUTTON, L + 500, y, 120, 32, IDC_CLOSE);
        EnableWindow(g_cancel, FALSE); y += 46;

        MakeCtl(L"STATIC", L"Progress:", 0, L, y, W, 20, -1); y += 22;
        g_progress = MakeCtl(PROGRESS_CLASSW, L"", WS_TABSTOP, L, y, 620, 22, IDC_PROGRESS);
        SendMessageW(g_progress, PBM_SETRANGE, 0, MAKELPARAM(0, 100)); y += 32;
        MakeCtl(L"STATIC", L"Status:", 0, L, y, 60, 20, -1);
        g_status = MakeCtl(L"EDIT", L"Ready. Choose a song file.", WS_TABSTOP | ES_READONLY | ES_AUTOHSCROLL | WS_BORDER, L + 60, y - 2, 560, 26, IDC_STATUS);

        {
            IAccPropServices* ps = nullptr;
            if (SUCCEEDED(CoCreateInstance(CLSID_AccPropServices, nullptr, CLSCTX_INPROC_SERVER, IID_IAccPropServices, (void**)&ps))) {
                VARIANT v; VariantInit(&v); v.vt = VT_I4; v.lVal = 1; // Polite
                ps->SetHwndProp(g_status, (DWORD)OBJID_CLIENT, CHILDID_SELF, kLiveSettingProp, v);
                ps->Release();
            }
        }
        int argc = 0; LPWSTR* argv = CommandLineToArgvW(GetCommandLineW(), &argc);
        if (argv && argc > 1 && PathFileExistsW(argv[1])) { OnSongChosen(argv[1]); StartAnalysis(argv[1]); }
        if (argv) LocalFree(argv);
        SetFocus(g_song);
        return 0;
    }
    case WM_COMMAND:
        switch (LOWORD(w)) {
        case IDC_SONG_BROWSE: {
            std::wstring p = GetText(g_song);
            if (AskFile(h, false, L"Audio files\0*.mp3;*.wav;*.m4a;*.aac;*.flac;*.wma\0All files\0*.*\0", L"Choose the song", p)) {
                OnSongChosen(p); StartAnalysis(p); SetFocus(g_song);
            }
            return 0;
        }
        case IDC_PIC_BROWSE: {
            std::wstring p = g_picPath;
            if (AskFile(h, false, L"Pictures\0*.jpg;*.jpeg;*.png;*.bmp;*.gif\0All files\0*.*\0", L"Choose a picture", p)) {
                g_picPath = p; FillPictureList(1); SetFocus(g_list);
                SetStatus(L"Your picture is chosen in the Picture list.");
            }
            return 0;
        }
        case IDC_NEW_IDEAS:
            if (!g_an.valid) { MessageBoxW(h, L"Choose a song first. Picture ideas are made from the song.", APP_NAME, MB_ICONINFORMATION); return 0; }
            g_variation++;
            { int k = SelectedKind(); FillPictureList(k >= 2 ? k : 2); }
            SetStatus(L"New picture ideas are in the Picture list.");
            SetFocus(g_list);
            return 0;
        case IDC_THUMB: SaveThumbnail(); return 0;
        case IDC_ANALYZE: {
            std::wstring p = GetText(g_song);
            if (p.empty() || !PathFileExistsW(p.c_str())) { MessageBoxW(h, L"Choose a song file first.", APP_NAME, MB_ICONWARNING); SetFocus(g_song); return 0; }
            OnSongChosen(p); StartAnalysis(p);
            return 0;
        }
        case IDC_SONG:
            if (HIWORD(w) == EN_KILLFOCUS) {   // a path typed or pasted in
                std::wstring p = GetText(g_song);
                if (!p.empty() && _wcsicmp(p.c_str(), g_analyzedSong.c_str()) != 0 && PathFileExistsW(p.c_str()) && !PathIsDirectoryW(p.c_str())) {
                    OnSongChosen(p); StartAnalysis(p);
                }
            }
            return 0;
        case IDC_PICLIST: if (HIWORD(w) == LBN_SELCHANGE) UpdateDescription(); return 0;
        case IDC_BG:
            if (HIWORD(w) == CBN_SELCHANGE) {
                FillPictureList(SelectedKind());
            }
            return 0;
        case IDC_OUT_BROWSE: {
            std::wstring p = GetText(g_out);
            if (p.empty() && !GetText(g_song).empty()) p = OutFromSong(GetText(g_song));
            if (AskFile(h, true, L"MP4 video\0*.mp4\0", L"Save video as", p, L"mp4")) { SetWindowTextW(g_out, p.c_str()); SetFocus(g_out); }
            return 0;
        }
        case IDOK: case IDC_MAKE: if (!g_thread) StartJob(); return 0;
        case IDC_CANCEL: if (g_thread) { g_cancelFlag = 1; SetStatus(L"Cancelling"); } return 0;
        case IDC_CLOSE: case IDCANCEL: PostMessageW(h, WM_CLOSE, 0, 0); return 0;
        }
        break;
    case WM_APP_PROGRESS:
        if (l) { std::wstring* s = (std::wstring*)l; SetStatus(*s); delete s; }
        else {
            int pct = (int)w - 1;
            SendMessageW(g_progress, PBM_SETPOS, pct, 0);
            wchar_t b[64]; wsprintfW(b, L"Making video, %d percent", pct); SetStatus(b);
        }
        return 0;
    case WM_APP_ANALYZED: {
        AnalyzeResult* r = (AnalyzeResult*)l;
        if (r->gen == g_analyzeGen) {
            g_an = r->an;
            if (g_an.valid) {
                HWND f = GetFocus();
                bool moveFocus = f == g_song || f == GetDlgItem(h, IDC_SONG_BROWSE) || f == GetDlgItem(h, IDC_ANALYZE) || f == g_list;
                int k = SelectedKind();
                FillPictureList(k == 1 ? 1 : 2);
                std::wstring msg = L"Song analysis done: " + Widen(art::Summary(g_an)) + L" " + std::to_wstring(art::kDesigns) +
                                   L" picture ideas are in the Picture list.";
                SetStatus(msg);
                MessageBeep(MB_OK);
                if (moveFocus) { SetFocus(nullptr); SetFocus(g_list); }
            } else {
                SetStatus(L"Couldn't analyze the song, so there are no picture ideas. You can still use a plain background or your own picture.");
            }
        }
        delete r;
        return 0;
    }
    case WM_APP_DONE: {
        Result* r = (Result*)l;
        WaitForSingleObject(g_thread, INFINITE); CloseHandle(g_thread); g_thread = nullptr;
        SetBusy(false);
        std::wstring out = GetText(g_out);
        if (SUCCEEDED(r->hr)) {
            SendMessageW(g_progress, PBM_SETPOS, 100, 0);
            SetStatus(L"Done. Video saved as " + out);
            std::wstring q = L"Your video is ready:\n" + out + L"\n\nOpen the folder it's in?";
            if (MessageBoxW(h, q.c_str(), APP_NAME, MB_YESNO | MB_ICONINFORMATION) == IDYES) {
                std::wstring a = L"/select,\"" + out + L"\"";
                ShellExecuteW(nullptr, L"open", L"explorer.exe", a.c_str(), nullptr, SW_SHOWNORMAL);
            }
            SetFocus(g_make);
        } else if (r->hr == E_ABORT) {
            SendMessageW(g_progress, PBM_SETPOS, 0, 0);
            SetStatus(L"Cancelled. No video was saved.");
            MessageBoxW(h, L"Cancelled. No video was saved.", APP_NAME, MB_ICONINFORMATION);
            SetFocus(g_make);
        } else {
            SendMessageW(g_progress, PBM_SETPOS, 0, 0);
            wchar_t code[32]; wsprintfW(code, L" (error 0x%08X)", (unsigned)r->hr);
            std::wstring msg = r->message + code;
            SetStatus(L"Failed: " + msg);
            MessageBoxW(h, msg.c_str(), APP_NAME, MB_ICONERROR);
            SetFocus(g_make);
        }
        delete r;
        return 0;
    }
    case WM_CLOSE:
        if (g_thread) {
            if (MessageBoxW(h, L"A video is still being made. Stop and close?", APP_NAME, MB_YESNO | MB_ICONQUESTION) != IDYES) return 0;
            g_cancelFlag = 1; WaitForSingleObject(g_thread, INFINITE);
        }
        DestroyWindow(h); return 0;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(h, m, w, l);
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE, PWSTR, int show) {
    CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    INITCOMMONCONTROLSEX icc = {sizeof(icc), ICC_PROGRESS_CLASS | ICC_STANDARD_CLASSES};
    InitCommonControlsEx(&icc);
    WNDCLASSW wc = {};
    wc.lpfnWndProc = WndProc; wc.hInstance = inst; wc.lpszClassName = L"MP3VideoMaker";
    wc.hCursor = LoadCursor(nullptr, IDC_ARROW); wc.hbrBackground = (HBRUSH)(COLOR_BTNFACE + 1);
    wc.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1));
    RegisterClassW(&wc);
    RECT r = {0, 0, 650, 822};
    AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW & ~(WS_THICKFRAME | WS_MAXIMIZEBOX), FALSE);
    HWND h = CreateWindowExW(0, wc.lpszClassName, APP_NAME L" - make YouTube videos from your songs",
        WS_OVERLAPPEDWINDOW & ~(WS_THICKFRAME | WS_MAXIMIZEBOX), CW_USEDEFAULT, CW_USEDEFAULT,
        r.right - r.left, r.bottom - r.top, nullptr, nullptr, inst, nullptr);
    ShowWindow(h, show); UpdateWindow(h);
    MSG msg;
    while (GetMessageW(&msg, nullptr, 0, 0)) {
        if (!IsDialogMessageW(h, &msg)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
    }
    CoUninitialize();
    return 0;
}
