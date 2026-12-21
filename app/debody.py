# -*- coding: utf-8 -*-
"""DEBUG bilingual setup + game. Requires pyserial, bleak, python-vlc and desktop VLC."""
import tkinter as tk
from tkinter import messagebox
from pathlib import Path
import json
import math
import serial
from serial.tools import list_ports
import asyncio, threading, queue
from bleak import BleakScanner, BleakClient
import time
import vlc

VIDEO_FOLDER = Path(__file__).resolve().parent / "video"
ACTION_THRESHOLD = 0.80
ACTION_WARMUP = 2.5  # discard windows started before this action phase

BG='#eff3cf'; INK='#435d35'; GREEN='#80a95a'; CREAM='#fffaf0'; PINK='#efa4bb'
ACTIONS=[('kaihetiao','开合跳','Jumping Jacks',True),('zhuanzhuan','转圈','Spin',True),('cross_jump','腿部交叉跳','Cross-leg Jumps',False),('vertical_jump','双脚垂直跳','Vertical Jumps',False)]
# First-time hardware mapping: scan the tag attached to each named Nano.
SAVE=Path(__file__).with_name('bindings.json')
IDENTITY=Path(__file__).with_name('devices.json')
NAMES=('MotionSense_01','MotionSense_02')
PRED='19b10001-e8f2-537e-4f6c-d104768a1214'
CMD='19b10002-e8f2-537e-4f6c-d104768a1214'
UNO_PORT='COM29' # change if needed; UI also lets you choose

class Hardware:
    def __init__(self):
        self.events=queue.Queue(); self.stop=threading.Event(); self.online=set(); self.latest={}; self.commands=queue.Queue(); self.serial=None
        threading.Thread(target=lambda:asyncio.run(self.ble()),daemon=True).start()
    def connect(self,port):
        if self.serial: self.serial.close()
        self.serial=serial.Serial(port,115200,timeout=0); self.buffer=b''
    def read(self):
        if not self.serial:return
        try:
            self.buffer+=self.serial.read(self.serial.in_waiting)
            while b'\n' in self.buffer:
                line,self.buffer=self.buffer.split(b'\n',1)
                line=line.decode(errors='replace').strip()
                if line.startswith('RFID,'):self.events.put(('rfid',line[5:].strip().upper()))
                elif line=='BUTTON':self.events.put(('button',None))
        except (OSError,serial.SerialException) as e:
            self.serial.close();self.serial=None;self.events.put(('error',str(e)))
    async def ble(self):
        tasks={}; clients={}
        async def session(name,device):
            try:
                async with BleakClient(device) as client:
                    def notify(_,data):
                        try:
                            prefix,label,score=data.decode().strip().split(',')
                            if prefix=='RESULT':self.events.put(('prediction',(name,label,float(score),time.monotonic())))
                        except (ValueError,UnicodeError):pass
                    await client.start_notify(PRED,notify);clients[name]=client;self.events.put(('online',name))
                    while client.is_connected and not self.stop.is_set():await asyncio.sleep(.1)
            except Exception as e: print(name,e)
            finally:clients.pop(name,None);self.events.put(('offline',name))
        next_scan=0; scan_task=None
        async def discover():
            for d in await BleakScanner.discover(timeout=3):
                if d.name in NAMES and d.name not in tasks:tasks[d.name]=asyncio.create_task(session(d.name,d))
        while not self.stop.is_set():
            for n,t in list(tasks.items()):
                if t.done():tasks.pop(n)
            if scan_task is not None and scan_task.done():
                try: scan_task.result()
                except Exception as e: print('BLE scan:',e)
                scan_task=None
            if len(tasks)<2 and scan_task is None and time.monotonic()>=next_scan:
                scan_task=asyncio.create_task(discover())
                next_scan=time.monotonic()+4
            while not self.commands.empty():
                name,command=self.commands.get_nowait()
                try:
                    if name not in clients: raise RuntimeError('Device offline')
                    await clients[name].write_gatt_char(CMD,command.encode(),response=True)
                    self.events.put(('vibration_ok',name))
                except Exception as e:
                    print('BLE command:',e);self.events.put(('vibration_error',(name,str(e))))
            await asyncio.sleep(.05)
        if scan_task is not None:
            scan_task.cancel(); await asyncio.gather(scan_task,return_exceptions=True)
        for t in tasks.values():t.cancel()
        await asyncio.gather(*tasks.values(),return_exceptions=True)

class Setup:
    def __init__(self,root):
        self.root=root; self.selected=None; self.bindings={}; self.finished=False; self.hw=Hardware(); self.devices={}; self.register=None; self.notice=''; self.notice_cn=''; self.test_action=None; self.test_started=0; self.last_prediction=None
        try:
            data=json.loads(IDENTITY.read_text(encoding='utf-8'))
            if isinstance(data,dict):self.devices={u:n for u,n in data.items() if n in NAMES}
        except (OSError,ValueError,AttributeError):pass
        try:
            for item in json.loads(SAVE.read_text(encoding='utf-8'))['bindings']:
                if item['action'] in ('kaihetiao','zhuanzhuan') and self.devices.get(item['rfid_uid'])==item['ble_name'] and item['rfid_uid'] not in self.bindings.values():self.bindings[item['action']]=item['rfid_uid']
        except (OSError,ValueError,KeyError,TypeError):pass
        root.title('DEBUG · Training Setup | 训练内容设置'); root.geometry('1080x740'); root.minsize(780,540); root.configure(bg=BG)
        self.canvas=tk.Canvas(root,bg=BG,highlightthickness=0); self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',lambda e:None if self.finished else self.draw());root.protocol('WM_DELETE_WINDOW',self.close)
        self.draw();root.after(80,self.poll);root.after(200,self.connect_port)
    def connect_port(self):
        from tkinter import simpledialog
        ports=[p.device for p in list_ports.comports()]
        port=simpledialog.askstring('UNO USB','Select UNO port / 输入UNO串口\n'+', '.join(ports),initialvalue=UNO_PORT if UNO_PORT in ports else (ports[0] if ports else UNO_PORT),parent=self.root)
        if port:
            try:self.hw.connect(port);self.notice='UNO connected';self.notice_cn='UNO 已连接'
            except (OSError,serial.SerialException) as e:messagebox.showerror('USB connection',str(e))
        self.draw()
    def register_device(self,name):
        if self.finished:return
        self.register=name;self.selected=None;self.notice='Scan the tag attached to '+name;self.notice_cn='扫描该设备上固定的标签';self.draw()
    def select(self,key):
        if not self.finished:
            self.register=None;self.selected=key;self.notice='';self.notice_cn='';self.draw()
    def scan(self,uid):
        if self.finished:return
        if self.register:
            name=self.register
            if uid in self.devices and self.devices[uid]!=name:
                self.notice='Tag already belongs to another device';self.notice_cn='该标签已注册到其他设备';self.draw();return
            updated={u:n for u,n in self.devices.items() if n!=name};updated[uid]=name
            try:IDENTITY.write_text(json.dumps(updated,indent=2),encoding='utf-8')
            except OSError as e:messagebox.showerror('Save error',str(e));return
            self.devices=updated;self.bindings={k:v for k,v in self.bindings.items() if v in updated};self.register=None;self.notice='Device registered: '+name;self.notice_cn='设备身份已注册';self.draw();return
        if self.selected is None:return
        if uid not in self.devices:
            self.notice='Unknown tag · Register device first';self.notice_cn='未知标签，请先注册设备';self.draw();return
        self.bindings={k:v for k,v in self.bindings.items() if v!=uid};self.bindings[self.selected]=uid;self.selected=None;self.notice='Device paired';self.notice_cn='绑定成功';self.draw()
    def reset(self):
        self.bindings={};self.selected=None;self.register=None;self.finished=False;self.test_action=None;self.notice='';self.notice_cn='';self.draw()
    def save(self):
        if len(self.bindings)!=2:return
        data={'simulation':False,'bindings':[{'action':k,'rfid_uid':v,'ble_name':self.devices[v]} for k,v in self.bindings.items()]}
        try:SAVE.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        except OSError as e:messagebox.showerror('Save Failed',str(e));return
        if not self.hw.serial or not set(NAMES).issubset(self.hw.online):
            messagebox.showwarning('Devices not ready','Connect UNO and both Nano devices first. / 请先连接全部设备。');return
        missing=[str(i)+'.mp4' for i in range(1,8) if not (VIDEO_FOLDER/f'{i}.mp4').is_file()]
        if missing:
            messagebox.showerror('Missing videos','Put these files in '+str(VIDEO_FOLDER)+': '+', '.join(missing));return
        try:
            self.game=Game(self)
        except Exception as e:
            messagebox.showerror('Video player',str(e));return
        self.finished=True;self.selected=None
        self.canvas.pack_forget();self.game.frame.pack(fill='both',expand=True)
        self.game.show_ready()
    def poll(self):
        self.hw.read();changed=False
        while not self.hw.events.empty():
            event,value=self.hw.events.get_nowait()
            if event=='online':self.hw.online.add(value);changed=True
            elif event=='offline':self.hw.online.discard(value);changed=True
            elif event=='error':self.notice='UNO disconnected';self.notice_cn='UNO 连接断开';changed=True
            if self.finished:
                self.game.event(event,value)
            elif event=='rfid':self.scan(value);changed=True
        if self.finished:self.game.tick()
        elif changed:self.draw()
        self.root.after(35,self.poll)
    def close(self):
        if self.finished:self.game.close()
        self.hw.stop.set()
        if self.hw.serial:self.hw.serial.close()
        self.root.destroy()
    def draw(self):
        c=self.canvas;c.delete('all'); w=c.winfo_width();h=c.winfo_height()
        if w<100 or h<100:return
        s=min(w/1080,h/740); ox=(w-1080*s)/2;oy=(h-740*s)/2
        def pts(*p):return [((ox if i%2==0 else oy)+v*s) for i,v in enumerate(p)]
        def oval(x,y,x2,y2,fill,outline='',width=1):return c.create_oval(*pts(x,y,x2,y2),fill=fill,outline=outline,width=max(1,width*s))
        def line(*p,fill=INK,width=2,**kw):return c.create_line(*pts(*p),fill=fill,width=max(1,width*s),capstyle='round',joinstyle='round',**kw)
        def poly(p,fill,outline=''):return c.create_polygon(*pts(*p),fill=fill,outline=outline,smooth=True)
        def rect(x,y,x2,y2,r,fill,outline=''):
            p=[x+r,y,x2-r,y,x2,y,x2,y+r,x2,y2-r,x2,y2,x2-r,y2,x+r,y2,x,y2,x,y2-r,x,y+r,x,y]
            return c.create_polygon(*pts(*p),smooth=True,splinesteps=24,fill=fill,outline=outline,width=max(1,2*s))
        def text(x,y,t,size=20,color=INK,bold=False):return c.create_text(*pts(x,y),text=t,fill=color,font=('Microsoft YaHei UI',max(9,round(size*s)),'bold' if bold else 'normal'))
        def button(x,y,x2,y2,t,fn,enabled=True):
            a=rect(x,y,x2,y2,18,GREEN if enabled else '#d7dfbd');b=text((x+x2)/2,(y+y2)/2,t,13 if '\n' in t else 16,'white' if enabled else '#879374',True)
            if enabled:
                for item in (a,b):c.tag_bind(item,'<Button-1>',lambda e:fn())
        for y in range(25,740,64):
            for x in range(25+(y//64%2)*30,1080,70):oval(x,y,x+5,y+5,'#d7e4ae')
        rect(300,22,780,105,32,GREEN);text(540,49,'Training Setup',25,'white',True);text(540,81,'训练内容设置',17,'white',True)
        text(540,127,'Select a movement, then scan its wearable device.',17);text(540,151,'选择动作，再扫描对应的可穿戴设备',13)
        def cat(cx,cy,pose,muted):
            pink='#dfc5ca' if muted else PINK; dark='#8c7278' if muted else '#784f63'; belly='#f8e1e3'
            def o(a,b,d,e,f):oval(cx+a,cy+b,cx+d,cy+e,f)
            def l(p,col,width):line(*[v+(cx if i%2==0 else cy) for i,v in enumerate(p)],fill=col,width=width,smooth=True)
            def p(q,f):poly([v+(cx if i%2==0 else cy) for i,v in enumerate(q)],f)
            o(-54,76,54,87,'#dce5bb');l([22,43,55,58,67,30],pink,14)
            limbs=[([-20,22,-55,-4],[20,22,55,-4],[-16,53,-37,79],[16,53,37,79]),([-20,22,-50,38],[20,22,48,5],[-14,53,-6,79],[15,53,22,74]),([-20,22,-47,12],[20,22,47,12],[-16,52,22,78],[16,52,-22,78]),([-20,22,-38,0],[20,22,38,0],[-12,52,-12,75],[12,52,12,75])][pose]
            for q in limbs:l(q,pink,17)
            o(-32,5,32,66,pink);o(-19,17,19,55,belly)
            p([-42,-22,-40,-65,-8,-43],pink);p([42,-22,40,-65,8,-43],pink)
            p([-35,-32,-33,-52,-18,-38],'#f9d7df');p([35,-32,33,-52,18,-38],'#f9d7df')
            o(-46,-46,46,20,pink)
            if pose==1:
                l([-27,-16,-18,-25,-9,-16],dark,3);l([9,-16,18,-25,27,-16],dark,3)
            else:
                o(-29,-27,-9,-2,'#fffaf4');o(9,-27,29,-2,'#fffaf4');o(-23,-23,-12,-6,'#46343c');o(12,-23,23,-6,'#46343c')
            o(-34,-2,-22,7,'#f6c8d4');o(22,-2,34,7,'#f6c8d4');o(-4,-4,4,2,'#779db6');l([-8,4,-4,8,0,3,4,8,8,4],dark,2)
            for sign in [-1,1]:
                l([sign*38,-9,sign*56,-14],dark,2);l([sign*38,0,sign*56,4],dark,2)
            if pose==1:l([-61,60,-77,42,-70,17], '#d4ae58',3);l([61,17,77,36,70,57],'#d4ae58',3)
            if pose==3:
                for dx in (-42,42):l([dx,62,dx,30], '#d4ae58',3);l([dx-6,38,dx,30,dx+6,38],'#d4ae58',3)
        for i,(key,cn,en,enabled) in enumerate(ACTIONS):
            x=44+i*250; y=173; active=self.selected==key; bound=key in self.bindings
            start=c.find_all()[-1] if c.find_all() else 0
            rect(x,y,x+242,y+290,25,'#e1edba' if active or bound else CREAM,GREEN if active or bound else '#d7dfbf')
            cat(x+121,y+95,i,False)
            text(x+121,y+200,en,16,INK,True)
            text(x+121,y+230,cn,13,INK)
            status_cn,status_en = (('已绑定','✓ '+self.devices[self.bindings[key]]) if bound else ('等待扫描…','Awaiting scan') if active else ('点击选择','Select') if enabled else ('暂未开放','Coming soon'))
            text(x+121,y+254,status_en,12,GREEN,True)
            text(x+121,y+276,status_cn,10,INK)
            if enabled and not self.finished:
                for item in c.find_all():
                    if item>start:c.tag_bind(item,'<Button-1>',lambda e,k=key:self.select(k))
        rect(44,490,1036,627,25,CREAM)
        text(185,514,'Paired Devices',16,INK,True);text(185,538,'已绑定设备',12);text(185,578,f'{len(self.bindings)} / 2',32,GREEN,True)
        line(315,512,315,605,fill='#dce4c5')
        status_en,status_cn=(self.notice,self.notice_cn) if self.notice else ('Scan wearable device','请扫描设备') if self.selected else ('Select a movement','请选择动作')
        text(676,510,status_en,15,INK,True);text(676,533,status_cn,12)
        for i,name in enumerate(NAMES):
            known=name in self.devices.values(); online=name in self.hw.online
            button(335+i*340,552,655+i*340,605,f'{"Registered" if known else "Register"} {i+1:02} · {"BLE online" if online else "Offline"}\n设备 {i+1:02}',lambda n=name:self.register_device(n),not self.finished)
        button(355,651,725,704,'Finish Setting' if not self.finished else '✓ Saved',self.save,len(self.bindings)==2 and not self.finished)
        button(760,651,910,704,'Reset / 重置',self.reset)
        button(44,651,280,704,'UNO USB / 串口',self.connect_port)
        text(540,725,f'UNO: {self.hw.serial.port if self.hw.serial else "Offline"}   |   BLE: {len(self.hw.online)}/2   |   Live hardware / 真实设备',11,'#788769')

class Game:
    """One player, one state machine. Setup bindings are defaults; each round rebinds in scan order."""
    def __init__(self,setup):
        self.setup=setup;self.root=setup.root;self.hw=setup.hw
        self.instance=vlc.Instance('--no-video-title-show','--quiet')
        self.player=self.instance.media_player_new();self.media=None
        self.frame=tk.Frame(self.root,bg=BG)
        self.video=tk.Frame(self.frame,bg='black');self.video.pack(fill='both',expand=True,padx=12,pady=(12,0))
        footer=tk.Frame(self.frame,bg=BG);footer.pack(fill='x',padx=16,pady=10)
        self.title=tk.Label(footer,bg=BG,fg=INK,font=('Microsoft YaHei UI',22,'bold'));self.title.pack()
        self.detail=tk.Label(footer,bg=BG,fg=INK,font=('Microsoft YaHei UI',12));self.detail.pack()
        self.conf=tk.Label(footer,bg=BG,fg=GREEN,font=('Microsoft YaHei UI',22,'bold'));self.conf.pack()
        self.bar=tk.Canvas(footer,height=12,bg=BG,highlightthickness=0);self.bar.pack(fill='x',padx=90,pady=4)
        self.link=tk.Label(footer,bg=BG,fg=INK,font=('Microsoft YaHei UI',10));self.link.pack()
        tk.Button(footer,text='Back to Settings / 返回设置',command=self.back,bg=CREAM,fg=INK).pack(side='right')
        self.state='ready';self.round={};self.number=None;self.started=0;self.seen_play=False;self.action_started=0;self.closed=False;self.feedback='';self.score=None
    def status(self,en,cn,score=None):
        self.title.config(text=en);self.detail.config(text=cn);self.score=score
        self.conf.config(text='' if score is None else f'Recognition confidence  {score:.0%}')
        self.bar.delete('all')
        if score is not None:
            w=max(1,self.bar.winfo_width());self.bar.create_rectangle(0,1,w,11,fill='#d7dfbd',outline='');self.bar.create_rectangle(0,1,w*max(0,min(1,score)),11,fill=GREEN,outline='');self.bar.create_line(w*.8,0,w*.8,12,fill=INK,width=2)
    def show_ready(self):
        self.state='ready';self.round={};self.feedback='';self.number=None
        self.status('Ready to play','按实体按钮开始游戏')
    def play(self,number,state):
        self.state=state;self.number=number;self.started=time.monotonic();self.seen_play=False
        self.player.stop()
        if self.media:self.media.release()
        self.media=self.instance.media_new(str(VIDEO_FOLDER/f'{number}.mp4'))
        self.player.set_media(self.media);self.root.update_idletasks()
        handle=self.video.winfo_id()
        import sys
        if sys.platform.startswith('win'):self.player.set_hwnd(handle)
        elif sys.platform.startswith('linux'):self.player.set_xwindow(handle)
        else:self.player.set_nsobject(handle)
        if self.player.play()==-1:self.fail('Cannot play video '+str(number))
    def fail(self,msg):
        self.state='error';self.status(msg,'视频播放失败，请返回设置检查文件')
    def start_action(self,action):
        self.action=action;self.action_started=time.monotonic();self.feedback=''
        self.play(5 if action=='kaihetiao' else 7,'action')
        if self.state!='error':self.action_status()
    def action_status(self,score=None):
        en,cn=('Jumping Jacks','开合跳') if self.action=='kaihetiao' else ('Spin','转圈')
        self.status(en,'请执行动作 · '+cn+'   |   Target > 80%',score)
    def event(self,event,value):
        if event=='vibration_error':self.feedback='Vibration command failed: '+value[0];print(self.feedback,value[1])
        if event=='vibration_ok':self.feedback='Vibration command sent: '+value
        if event=='button':
            if self.state in ('ready','complete'):
                if not self.hw.serial or not set(NAMES).issubset(self.hw.online):
                    self.status('Connect all devices','请先连接 UNO 和两个 Nano');return
                self.round={};self.feedback='';self.play(1,'video1');self.status('Find the problem','发现问题')
            elif self.state=='wait_button2':self.play(2,'video2');self.status('Choose the tool','选择工具')
            elif self.state=='wait_training':
                if not set(self.round.values()).issubset(self.hw.online):self.status('Waiting for BLE','等待设备重新连接');return
                self.start_action('kaihetiao')
        elif event=='rfid' and self.state in ('wait_scan1','wait_scan2'):
            name=self.setup.devices.get(value)
            if name is None:self.status('Unknown RFID · Try again','未知标签，请扫描已注册设备');return
            if name in self.round.values():self.status('Use a different wearable','请扫描另一个可穿戴设备');return
            if name not in self.hw.online:self.status('Wearable offline · Try again','设备未连接，请重新扫描');return
            first=self.state=='wait_scan1';action='kaihetiao' if first else 'zhuanzhuan'
            self.round[action]=name
            self.play(3 if first else 4,'video3' if first else 'video4')
            self.status('Tool connected · '+name,'工具绑定成功 · '+('开合跳' if first else '转圈'))
        elif event=='prediction' and self.state=='action':
            name,label,score,received=value
            if name!=self.round.get(self.action) or name not in self.hw.online:return
            if received<self.action_started+ACTION_WARMUP:return
            if label==self.action:
                self.action_status(score)
                if score>ACTION_THRESHOLD:
                    first=self.action=='kaihetiao'
                    self.play(6,'success1' if first else 'success2')
                    self.hw.commands.put((name,'VIB_SUCCESS'))
                    self.status('Well done!','动作识别成功',score)
            else:
                self.status('Keep going!','继续尝试 · '+('开合跳' if self.action=='kaihetiao' else '转圈'))
    def tick(self):
        if self.closed:return
        self.link.config(text=f'UNO: {"Online" if self.hw.serial else "Offline"}  |  BLE: {len(self.hw.online)}/2  |  '+self.feedback)
        if self.state not in ('video1','video2','video3','video4','action','success1','success2'):return
        p=self.player;state=p.get_state();now=time.monotonic()
        if state==vlc.State.Error:self.fail('Video playback error');return
        if state==vlc.State.Playing:self.seen_play=True
        if not self.seen_play and state!=vlc.State.Ended and now-self.started>12:self.fail('Video did not start');return
        # Wait screens retain the last decoded frame by pausing just before EOF.
        hold=self.state in ('video1','video2','video3','video4','success2')
        length=p.get_length();pos=p.get_time()
        near_end=hold and self.seen_play and length>0 and pos>=max(1,length-100)
        if not near_end and state!=vlc.State.Ended:return
        if near_end and state!=vlc.State.Ended:p.set_pause(1)
        current=self.state
        if current=='video1':self.state='wait_button2';self.status('Ready for the next step','按按钮继续')
        elif current=='video2':self.state='wait_scan1';self.status('Scan wearable 1','扫描第一个设备 · 开合跳')
        elif current=='video3':self.state='wait_scan2';self.status('Scan wearable 2','扫描第二个设备 · 转圈')
        elif current=='video4':self.state='wait_training';self.status('Ready for training','按按钮开始训练')
        elif current=='action':
            # Restart video without resetting recognition time or bindings.
            self.play(5 if self.action=='kaihetiao' else 7,'action')
        elif current=='success1':self.start_action('zhuanzhuan')
        elif current=='success2':self.state='complete';self.status('Task Complete!','全部完成 · 按按钮开启下一轮')
    def back(self):
        self.close();self.frame.destroy();self.setup.finished=False;self.setup.notice='';self.setup.notice_cn='';self.setup.canvas.pack(fill='both',expand=True);self.setup.draw()
    def close(self):
        if self.closed:return
        self.closed=True;self.player.stop();self.player.release()
        if self.media:self.media.release()
        self.instance.release()

if __name__=='__main__':
    root=tk.Tk(); Setup(root); root.mainloop()
