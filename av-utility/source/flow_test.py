"""Checks downloading, the MP3 question, cancelling and errors, with a stand-in for YouTube."""
import faulthandler,sys,os,subprocess,tempfile,time,types
faulthandler.dump_traceback_later(200,exit=True)
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
os.environ['APPDATA']=tempfile.mkdtemp()
import wx, av_utility as S
out=tempfile.mkdtemp(); spoken=[]; asked=[]; answers=[]; optslog=[]
S.speak=lambda t,interrupt=False: spoken.append(t)
class Y:
    def __init__(s,o): s.o=o; optslog.append(o)
    def __enter__(s): return s
    def __exit__(s,*a): pass
    def extract_info(s,u,download):
        secs,name=u.split('|'); p=os.path.join(out,name+'.m4a')
        subprocess.run([S.find_ffmpeg(),'-loglevel','error','-y','-f','lavfi','-i','sine=440','-t',secs,'-c:a','aac',p],check=True)
        return {'requested_downloads':[{'filepath':p}],'duration':int(secs)}
S.yt_dlp.YoutubeDL=Y
opened=[]; S.show_in_folder=opened.append
real_choose=S.MainFrame.choose; mp3_choices=[]
def choose(self,title,question,choices,last,default=0):
    if 'MP3' not in title: return 0
    asked.append(question); mp3_choices[:]=choices
    return answers.pop(0)
S.MainFrame.choose=choose
YES=1; NO=4
app=wx.App(False); f=S.MainFrame(); f.Show()
f.settings['download_folder']=out
def dl(*items,audio=True):
    f.results=[dict(title=n,channel='c',duration=1,views=1,live=False,url=f'{s}|{n}') for s,n in items]
    f.results_list.Set([n for _,n in items])
    for i in range(len(items)): f.results_list.SetSelection(i); f.download_selected(audio)
idle=lambda: not f.downloading and not f.queue and not f.mp3_candidates
def steps():
    answers[:]=[YES]; dl((2,'one')); yield (idle); assert sorted(os.listdir(out))==['one.m4a','one.mp3'] and len(asked)==1,(os.listdir(out),asked)
    seen=[]; real_show=S.ProgressWindow.show
    S.ProgressWindow.show=lambda w,*a:(seen.append(a),real_show(w,*a))
    t=time.time(); yield (lambda: time.time()-t>2.5); assert opened and opened[0].endswith('one.mp3'),opened
    assert len(mp3_choices)==5 and f.progress_window is None
    asked.clear(); answers[:]=[YES]; dl((2,'one')); yield (idle); assert 'one (2).mp3' in os.listdir(out)
    asked.clear(); answers[:]=[NO]; dl((1,'keep')); yield (idle); assert not os.path.exists(out+'/keep.mp3') and len(asked)==1
    asked.clear(); answers[:]=[YES]; dl((1,'a'),(1,'b'),(1,'c')); yield (idle); assert len(asked)==1 and '3 MP3' in spoken[-1],(asked,spoken[-1])
    asked.clear(); dl((1,'vid'),audio=False); yield (idle); assert not asked
    seen.clear(); answers[:]=[3]; dl((1500,'big')); yield (idle)
    assert 55e6<os.path.getsize(out+'/big.mp3')<65e6 and any('320' in a[0] and a[2] and 0<a[2]<100 for a in seen),(os.path.getsize(out+'/big.mp3'),seen[-5:])
    assert not S.MAC or not [x for x in spoken if x.endswith(' percent')],spoken
    answers[:]=[YES]; dl((2400,'long')); yield (lambda: 'Converting to MP3...'==spoken[-1]); t=time.time(); yield (lambda: time.time()-t>.4); f.on_cancel(); yield (idle); assert [x for x in os.listdir(out) if x.startswith('long')]==['long.m4a'] and 'cancelled' in spoken[-1],spoken[-1]
    f.ffmpeg_ok=f.ffmpeg; f.ffmpeg=sys.executable; answers[:]=[YES]; dl((1,'bad')); yield (idle); assert 'failed' in spoken[-1]
    f.ffmpeg=f.ffmpeg_ok; got={}
    def answer():
        d=[w for w in wx.GetTopLevelWindows() if isinstance(w,S.ChoiceDialog)][0]
        got['items']=d.list.GetStrings(); got['focus']=wx.Window.FindFocus()
        if S.MAC: got['label']=str(S.mac_support.native(d.list).accessibilityLabel())
        d.list.SetSelection(2); d.EndModal(wx.ID_OK)
    wx.CallLater(1500,answer)
    assert real_choose(f,'Audio quality','Choose:',['a','b','c'],1)==2
    assert got['items']==['a','b (last used)','c'] and got.get('label','Choose:')=='Choose:',got
    f.ffmpeg=None; asked.clear(); dl((1,'nof')); yield (idle); assert not asked and 'missing' in spoken[-1]

run=steps(); waiting=None
def tick():
    """Runs the steps inside the app's normal event loop."""
    global waiting
    try:
        if waiting is None or waiting():
            waiting=next(run)
    except StopIteration:
        print('All flow tests passed',flush=True); os._exit(0)
    except BaseException:
        import traceback; traceback.print_exc(); print(spoken[-5:],flush=True); os._exit(1)
    wx.CallLater(20,tick)
wx.CallLater(200,tick)
app.MainLoop()
