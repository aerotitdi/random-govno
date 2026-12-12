import sys, os, json, time, threading, ctypes, ctypes.wintypes, math, struct, random
import pymem
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QPushButton, QColorDialog, QComboBox, QScrollArea, QFrame, QLineEdit)
from PyQt5.QtCore import (Qt, QTimer, QRectF, QPointF, QPropertyAnimation, pyqtProperty,
                          QEasingCurve)
from PyQt5.QtGui import (QPainter, QPen, QColor, QFont, QBrush, QLinearGradient,
                         QPainterPath, QPainterPathStroker, QRadialGradient)

try: ctypes.windll.winmm.timeBeginPeriod(1)
except: pass

OFF = {
    'fake_data_model': 0x9B1EF88, 'data_model': 0x1F8, 'workspace': 0x168,
    'camera': 0x4B0, 'camera_cframe': 0xC0, 'camera_pos': 0xE4, 'camera_fov': 0x128,
    'local_player': 0x118, 'player_character': 0x2D0, 'player_name': 0x68,
    'player_team': 0x300, 'player_id': 0xB8, 'children': 0x70, 'primitive': 0x178,
    'bone_pos': 0xD4, 'bone_cframe': 0xB0, 'health': 0x184, 'max_health': 0x1A0,
    'humanoid_state': 0x8A8, 'state_id': 0x20,
    'class_desc': 0x18, 'desc_name': 0x8, 'size': 0x1C4,
    'transparency': 0x118, 'flags': 0x1BE,
    'visual_engine': 0x8D17838, 'visual_fake_dm': 0xAF0,
    'visual_render_view': 0xC50, 'render_view_dm_holder': 0x250,
}
FLAG_CANCOLLIDE = 0x08
FLAG_ANCHORED   = 0x02

GAME_PRESETS = {'Flick': 1.0, 'RIVALS': 2.9}
SKIP_VIS = {'HumanoidRootPart'}   # всегда прозрачный, не считаем в видимости
SCOPE_FOV_MAX = 75.0
ADS_DEPTH_MAX = -2.0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(BASE_DIR, 'smoky_cfg.json')
CFG_STATE={'mtime':0.0}
MACRO_FILE = os.path.join(BASE_DIR, 'macro.json')
DEFAULT = {
    'accent': [0,210,255],
    'esp': {'on':True,'box':True,'box_style':'corners','skeleton':True,'name':True,'hp':True,
            'hp_style':'bar','distance':True,'glow':True,'snapline':False,'head_dot':True,
            'enemy_color':[255,60,70],'team_color':[60,255,120],'show_team':False,
            'max_dist':1000,'thickness':2,'box_fill':False,'box_outline':True,
            'corner_len':0.28,'name_scale':9,'blocked_color':[120,120,130],
            'highlight':True,'highlight_color':[0,210,255],'highlight_style':'both',
            'highlight_glow':True,'highlight_thickness':1,'head_box':True,
            'highlight_fill_trans':50,'highlight_outline_trans':0,
            'show_weapon':True,'grad_dist':False,'hp_side':'left'},
    'aim': {'on':False,'fov':150,'strength':0.30,'bone':'Auto','show_fov':True,
            'team_check':True,'max_dist':500,'predict':False,'predict_ms':250,
            'wall_check':False,'invisible_check':False,'target_filter':'both',
            'max_speed':80,'max_px_on':True,'absolute_mouse':True,
            'skip_katana':True,'skip_shield':True,'sens_mult':1.0,'game_mode':'Custom',
            'fov_style':'dashed','fov_color':[0,210,255],'fov_thickness':1,
            'fov_alpha':70,'fov_fill':False,'fov_dot':True,
            'fov_cross':False,'fov_ticks':True,'fov_pulse':False},
    'trigger': {'on':False,'bone':'Head','hold_ms':1,'max_dist':350,
                'wall_check':True,'skip_katana':True,'skip_shield':True,'scope_gate':True},
    'ui': {'show_status':True,'show_fps':True,'watermark':True,'brightness':0,'dim':0},
    'hotkeys': {'esp':0x61,'aim':0x62,'menu':0x2D,'macro_rec':0x68,
                'macro_click':0x67,'macro_run':0x63,'trigger':0x64,
                'exit':0x23},
}

ERR_STATE={'count':0,'last':{}}
def note_error(site,exc=None):
    ERR_STATE['count']+=1
    now=time.time(); previous=ERR_STATE['last'].get(site,0.0)
    if now-previous>=2.0:
        ERR_STATE['last'][site]=now
        print(f"[!] {site}: {exc}")

_FW={'t':0.0,'m':None}

def weapon_map_fresh(mem,ws):
    now=time.perf_counter()
    if _FW['m'] is not None and now-_FW['t']<0.001: return _FW['m']
    wm=mem.weapon_map(ws); _FW['t']=now; _FW['m']=wm
    return wm

def load_cfg():
    cfg=json.loads(json.dumps(DEFAULT))
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE,encoding='utf-8') as f: saved=json.load(f)
            def merge(d,s):
                for k,v in s.items():
                    if k in d and isinstance(d[k],dict) and isinstance(v,dict): merge(d[k],v)
                    else: d[k]=v
            merge(cfg,saved)
        except Exception as e: print(f"[!] config: {e}")
    try: CFG_STATE['mtime']=os.path.getmtime(CFG_FILE)
    except OSError: pass
    gm=cfg['aim'].get('game_mode','Custom')
    if gm in GAME_PRESETS: cfg['aim']['sens_mult']=GAME_PRESETS[gm]
    else: cfg['aim']['sens_mult']=max(0.1,min(100.0,round(float(cfg['aim'].get('sens_mult',1.0)),2)))
    return cfg

def save_cfg(c):
    try:
        c['aim']['sens_mult']=max(0.1,min(100.0,round(float(c['aim'].get('sens_mult',1.0)),2)))
        tmp=CFG_FILE+'.tmp'
        with open(tmp,'w',encoding='utf-8') as f: json.dump(c,f,indent=2)
        os.replace(tmp,CFG_FILE)
        try: CFG_STATE['mtime']=os.path.getmtime(CFG_FILE)
        except OSError: pass
    except Exception as e: print(f"[!] save config: {e}")

BONE_NAMES={'Head','UpperTorso','LowerTorso','Torso','HumanoidRootPart',
 'LeftUpperArm','LeftLowerArm','LeftHand','RightUpperArm','RightLowerArm','RightHand',
 'LeftUpperLeg','LeftLowerLeg','LeftFoot','RightUpperLeg','RightLowerLeg','RightFoot',
 'Left Arm','Right Arm','Left Leg','Right Leg'}
SKEL_R15=[('Head','UpperTorso'),('UpperTorso','LowerTorso'),
 ('UpperTorso','LeftUpperArm'),('LeftUpperArm','LeftLowerArm'),('LeftLowerArm','LeftHand'),
 ('UpperTorso','RightUpperArm'),('RightUpperArm','RightLowerArm'),('RightLowerArm','RightHand'),
 ('LowerTorso','LeftUpperLeg'),('LeftUpperLeg','LeftLowerLeg'),('LeftLowerLeg','LeftFoot'),
 ('LowerTorso','RightUpperLeg'),('RightUpperLeg','RightLowerLeg'),('RightLowerLeg','RightFoot')]
SKEL_R6=[('Head','Torso'),('Torso','Left Arm'),('Torso','Right Arm'),('Torso','Left Leg'),('Torso','Right Leg')]

def dot(a,b): return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]

def w2s(pos,cam,W,H):
    rel=(pos[0]-cam['pos'][0],pos[1]-cam['pos'][1],pos[2]-cam['pos'][2])
    z=dot(rel,cam['look'])
    if z<=0.15: return None
    x=dot(rel,cam['right']); y=dot(rel,cam['up'])
    scale=cam.get('scale')
    if not scale: scale=(H*0.5)/math.tan(cam['fov']*0.5)
    sx=W*0.5+(x/z)*scale; sy=H*0.5-(y/z)*scale
    if not(-2000<sx<W+2000 and -2000<sy<H+2000): return None
    return (sx,sy)

def convex_hull(points):
    pts=sorted(set((round(p[0],2),round(p[1],2)) for p in points))
    if len(pts)<3: return pts
    def cross(o,a,b): return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
    lower=[]
    for p in pts:
        while len(lower)>=2 and cross(lower[-2],lower[-1],p)<=0: lower.pop()
        lower.append(p)
    upper=[]
    for p in reversed(pts):
        while len(upper)>=2 and cross(upper[-2],upper[-1],p)<=0: upper.pop()
        upper.append(p)
    return lower[:-1]+upper[:-1]

def box_hull(box,cam,W,H):
    pos=box['pos']; size=box['size']; m=box['cframe']
    ax=(m[0],m[3],m[6]); ay=(m[1],m[4],m[7]); az=(m[2],m[5],m[8])
    hx=size[0]*0.5; hy=size[1]*0.5; hz=size[2]*0.5
    pts=[]
    for sx in (-1,1):
        for sy in (-1,1):
            for sz in (-1,1):
                p=(pos[0]+ax[0]*hx*sx+ay[0]*hy*sy+az[0]*hz*sz,
                   pos[1]+ax[1]*hx*sx+ay[1]*hy*sy+az[1]*hz*sz,
                   pos[2]+ax[2]*hx*sx+ay[2]*hy*sy+az[2]*hz*sz)
                s=w2s(p,cam,W,H)
                if s: pts.append(s)
    return convex_hull(pts) if len(pts)>=3 else []


def absolute_cursor_step(user32,tx,ty,factor,sens_mult,max_px,limit_on,accx,accy):
    point=ctypes.wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)): return accx,accy,float('inf')
    dx=(tx-point.x)*factor/sens_mult; dy=(ty-point.y)*factor/sens_mult
    distance=math.hypot(tx-point.x,ty-point.y)
    magnitude=math.hypot(dx,dy)
    if limit_on and magnitude>max_px:
        scale=max_px/magnitude; dx*=scale; dy*=scale
    accx+=dx; accy+=dy
    mx=int(accx); my=int(accy); accx-=mx; accy-=my
    if mx or my: user32.SetCursorPos(point.x+mx,point.y+my)
    return accx,accy,distance


# ══════ ТОЧНЫЙ РЕЙКАСТ: луч vs oriented box (Size + CFrame) ══════
def ray_obb(ox,oy,oz,dx,dy,dz,part):
    cx,cy,cz=part['pos']
    ocx,ocy,ocz=ox-cx,oy-cy,oz-cz
    tmin=0.0; tmax=1e9
    for ax,ay,az,h in part['axes']:
        d=dx*ax+dy*ay+dz*az
        o=ocx*ax+ocy*ay+ocz*az
        if abs(d)<1e-8:
            if abs(o)>h: return None
        else:
            t1=(-h-o)/d; t2=(h-o)/d
            if t1>t2: t1,t2=t2,t1
            if t1>tmin: tmin=t1
            if t2<tmax: tmax=t2
            if tmin>tmax: return None
    if tmin>0: return tmin
    if tmax>0: return tmax
    return None

def is_blocked(cam,target,parts):
    dx=target[0]-cam[0]; dy=target[1]-cam[1]; dz=target[2]-cam[2]
    dist=math.sqrt(dx*dx+dy*dy+dz*dz)
    if dist<1.0: return False
    inv=1.0/dist; dx*=inv; dy*=inv; dz*=inv
    for part in parts:
        cx,cy,cz=part['pos']; rx=cx-cam[0]; ry=cy-cam[1]; rz=cz-cam[2]
        along=rx*dx+ry*dy+rz*dz; radius=part.get('radius',0.0)
        if radius:
            if along<-radius or along>dist+radius: continue
            perpendicular2=rx*rx+ry*ry+rz*rz-along*along
            if perpendicular2>radius*radius: continue
        t=ray_obb(cam[0],cam[1],cam[2],dx,dy,dz,part)
        if t is not None and 0.4<t<dist-0.4:
            return True
    return False


def ray_hits_bone(cam,target,radius):
    rel=(target[0]-cam['pos'][0],target[1]-cam['pos'][1],target[2]-cam['pos'][2])
    along=dot(rel,cam['look'])
    if along<=0.3: return False
    perpendicular2=dot(rel,rel)-along*along
    return perpendicular2<=radius*radius


def virtual_back_shield(entity):
    root=entity['root']; right=entity['right']; up=entity['up']; forward=entity['forward']
    center=(root[0]-forward[0]*0.55+up[0]*0.65,
            root[1]-forward[1]*0.55+up[1]*0.65,
            root[2]-forward[2]*0.55+up[2]*0.65)
    axes=((right[0],right[1],right[2],3.119*0.5),
          (up[0],up[1],up[2],4.405*0.5),
          (forward[0],forward[1],forward[2],0.740*0.5))
    radius=math.sqrt(3.119*3.119+4.405*4.405+0.740*0.740)*0.5
    return {'pos':center,'axes':axes,'radius':radius}


def shield_protects(entity,cam,target):
    if entity.get('shield_state')=='attack': return False
    boxes=entity.get('shield_boxes') or []
    if not boxes:
        return bool(entity.get('shield_state'))
    origin=cam['pos'] if isinstance(cam,dict) else cam
    dx=target[0]-origin[0]; dy=target[1]-origin[1]; dz=target[2]-origin[2]
    dist=math.sqrt(dx*dx+dy*dy+dz*dz)
    if dist<0.5: return False
    inv=1.0/dist; dx*=inv; dy*=inv; dz*=inv
    for box in boxes:
        t=ray_obb(origin[0],origin[1],origin[2],dx,dy,dz,box)
        if t is not None and 0.2<t<dist-0.2: return True
    return False


def choose_bone(entity,mode='Auto'):
    available=entity['bones']; vel=entity.get('vel',(0.,0.,0.))
    speed=math.sqrt(vel[0]*vel[0]+vel[1]*vel[1]+vel[2]*vel[2])
    if mode=='Auto':
        prefs=('Head','UpperTorso','Torso','HumanoidRootPart')
    else:
        prefs=(mode,'Head','UpperTorso','Torso','HumanoidRootPart')
    return next((name for name in prefs if name in available),None)


def box_obb(box,margin=1.10):
    size=box['size']; m=box['cframe']; pos=box['pos']
    hx=size[0]*0.5*margin; hy=size[1]*0.5*margin; hz=size[2]*0.5*margin
    return {'pos':pos,
            'axes':((m[0],m[3],m[6],hx),(m[1],m[4],m[7],hy),(m[2],m[5],m[8],hz)),
            'radius':math.sqrt(size[0]**2+size[1]**2+size[2]**2)*0.5*margin}

def entity_blocked(cam,entity,parts):
    points=[]
    for name in ('Head','UpperTorso','Torso','HumanoidRootPart'):
        point=entity['bones'].get(name)
        if point is not None and point not in points: points.append(point)
    if not points: points=[entity['root']]
    origin=cam['pos'] if isinstance(cam,dict) else cam
    return all(is_blocked(origin,point,parts) for point in points)


class PartGrid:
    def __init__(self,parts,cell=24.0):
        import math as _math
        self.cell=cell; self.cells={}
        for index,part in enumerate(parts):
            pos=part['pos']; axes=part['axes']
            ex=sum(abs(ax)*h for ax,_,_,h in axes)
            ey=sum(abs(ay)*h for _,ay,_,h in axes)
            ez=sum(abs(az)*h for _,_,az,h in axes)
            x0=_math.floor((pos[0]-ex)/cell); x1=_math.floor((pos[0]+ex)/cell)
            y0=_math.floor((pos[1]-ey)/cell); y1=_math.floor((pos[1]+ey)/cell)
            z0=_math.floor((pos[2]-ez)/cell); z1=_math.floor((pos[2]+ez)/cell)
            for x in range(x0,x1+1):
                for y in range(y0,y1+1):
                    for z in range(z0,z1+1):
                        self.cells.setdefault((x,y,z),[]).append(index)
        self.parts=parts

    def ray_blocked(self,origin,target):
        dx=target[0]-origin[0]; dy=target[1]-origin[1]; dz=target[2]-origin[2]
        dist=math.sqrt(dx*dx+dy*dy+dz*dz)
        if dist<1.0: return False
        inv=1.0/dist; dx*=inv; dy*=inv; dz*=inv
        cell=self.cell
        ix=math.floor(origin[0]/cell); iy=math.floor(origin[1]/cell); iz=math.floor(origin[2]/cell)
        def bounds(value,direction,index):
            if direction>0: return ((index+1)*cell-value)/direction, cell/direction, 1
            if direction<0: return (index*cell-value)/direction, -cell/direction, -1
            return float('inf'),float('inf'),0
        tx,dtx,sx=bounds(origin[0],dx,ix); ty,dty,sy=bounds(origin[1],dy,iy); tz,dtz,sz=bounds(origin[2],dz,iz)
        checked=set(); travel=0.0
        while travel<=dist:
            for index in self.cells.get((ix,iy,iz),()):
                if index in checked: continue
                checked.add(index)
                t=ray_obb(origin[0],origin[1],origin[2],dx,dy,dz,self.parts[index])
                if t is not None and 0.4<t<dist-0.4: return True
            nxt=min(tx,ty,tz)
            if nxt>dist: break
            if tx==nxt: ix+=sx; tx+=dtx
            if ty==nxt: iy+=sy; ty+=dty
            if tz==nxt: iz+=sz; tz+=dtz
            travel=nxt
        return False


def katana_state(hist,ptr,held_katana,back_names,has_viewmodel):
    known=hist.get(ptr,set())|set(back_names)
    hist[ptr]=known
    in_back=any('katana' in n for n in back_names)
    inferred=bool((not has_viewmodel) and (not held_katana) and back_names
                  and any('katana' in n for n in known) and not in_back)
    return bool(held_katana or inferred), in_back

class Memory:
    def __init__(self):
        self._cc={}; self._children_cache={}; self._camera_cache={}; self._skeleton={}; self._dm=0
        self._prim={}; self._trans={}; self._names={}; self._wm=None; self._back=None
        if not self.connect():
            sys.exit(1)

    def connect(self):
        try:
            self.pm=pymem.Pymem("RobloxPlayerBeta.exe")
            self.base=self.pm.base_address; self.pid=self.pm.process_id
            self._cc.clear(); self._children_cache.clear(); self._camera_cache.clear()
            self._skeleton.clear(); self._prim.clear(); self._trans.clear(); self._dm=0
            self._names.clear(); self._wm=None; self._back=None
            print(f"[+] Roblox | base={hex(self.base)} pid={self.pid}")
            return True
        except Exception as e:
            print(f"[!] {e}")
            return False

    def alive(self):
        try:
            return self.pm.read_bytes(self.base,2)==b"MZ"
        except Exception:
            return False

    def reconnect(self):
        print("[*] reconnecting to Roblox...")
        return self.connect()

    def u64(self,a):
        try: return self.pm.read_ulonglong(a)
        except: return 0
    def u8(self,a):
        try: return self.pm.read_uchar(a)
        except: return 0
    def f32(self,a):
        try:
            value=self.pm.read_float(a)
            return value if math.isfinite(value) else 0.0
        except: return 0.0
    def f32_opt(self,a):
        try:
            value=self.pm.read_float(a)
            return value if math.isfinite(value) else None
        except: return None
    def vec3(self,a):
        try: return struct.unpack('<3f',self.pm.read_bytes(a,12))
        except: return (0.,0.,0.)
    def ok(self,p): return 0x10000<p<0x7FFFFFFFFFFF

    def rstring_obj(self,s):
        try:
            if not self.ok(s): return ""
            ln=self.u64(s+0x10); cap=self.u64(s+0x18)
            if ln==0: return ""
            if ln>128 or cap>0x100000 or cap<ln: return ""
            d=s if cap<=15 else self.u64(s)
            if not self.ok(d): return ""
            return self.pm.read_bytes(d,ln).decode('utf-8','ignore')
        except: return ""
    def rstring(self,addr): return self.rstring_obj(self.u64(addr))
    def class_name(self,i):
        if i in self._cc: return self._cc[i]
        n=""
        try:
            d=self.u64(i+OFF['class_desc'])
            if self.ok(d): n=self.rstring_obj(self.u64(d+OFF['desc_name']))
        except: pass
        if n:
            if len(self._cc)>4096: self._cc.clear()
            self._cc[i]=n
        return n
    def inst_name(self,i):
        now=time.perf_counter(); c=self._names.get(i)
        if c and now-c[0]<0.5: return c[1]
        s=self.rstring(i+OFF['player_name'])
        if len(self._names)>4096: self._names.clear()
        self._names[i]=(now,s)
        return s

    def children(self,i):
        now=time.perf_counter(); cached=self._children_cache.get(i)
        if cached and now-cached[0]<0.20: return cached[1]
        out=[]
        try:
            h=self.u64(i+OFF['children'])
            if not self.ok(h): return out
            b=self.u64(h); e=self.u64(h+0x8)
            if e==b:
                if len(self._children_cache)>2048: self._children_cache.clear()
                self._children_cache[i]=(now,out)
                return out
            size=e-b
            if not self.ok(b) or e<b or size%0x10 or size>0x40000: return out
            raw=self.pm.read_bytes(b,size)
            for (c,_) in struct.iter_unpack('<QQ',raw):
                if self.ok(c): out.append(c)
            if len(self._children_cache)>2048: self._children_cache.clear()
            self._children_cache[i]=(now,out)
        except: pass
        return out

    def data_model(self):
        candidates=[]
        visual=self.u64(self.base+OFF['visual_engine'])
        if self.ok(visual):
            fake=self.u64(visual+OFF['visual_fake_dm'])
            if self.ok(fake): candidates.append(self.u64(fake+OFF['data_model']))
            render=self.u64(visual+OFF['visual_render_view'])
            if self.ok(render):
                holder=self.u64(render+OFF['render_view_dm_holder'])
                if self.ok(holder): candidates.append(self.u64(holder+OFF['data_model']))
        fake=self.u64(self.base+OFF['fake_data_model'])
        if self.ok(fake): candidates.append(self.u64(fake+OFF['data_model']))
        chosen=0
        for dm in dict.fromkeys(candidates):
            if not self.ok(dm) or self.class_name(dm)!="DataModel": continue
            if self.children(dm):
                chosen=dm; break
        if not chosen: return 0
        if chosen!=self._dm:
            self._dm=chosen; self._cc.clear(); self._children_cache.clear(); self._camera_cache.clear(); self._skeleton.clear()
            self._prim.clear(); self._trans.clear(); self._names.clear(); self._wm=None; self._back=None
        return chosen

    def workspace(self,dm):
        ws=self.u64(dm+OFF['workspace'])
        if self.ok(ws) and self.class_name(ws)=="Workspace": return ws
        for child in self.children(dm):
            if self.class_name(child)=="Workspace": return child
        return 0

    def camera(self,ws):
        cam=self.u64(ws+OFF['camera'])
        if not self.ok(cam): return None
        try:
            raw=self.pm.read_bytes(cam+OFF['camera_cframe'],OFF['camera_fov']-OFF['camera_cframe']+4)
            m=struct.unpack_from('<12f',raw,0); fov=struct.unpack_from('<f',raw,OFF['camera_fov']-OFF['camera_cframe'])[0]
            if not all(math.isfinite(v) for v in m): raise ValueError("camera")
            if not (0.1<fov<3.0): fov=1.396
            result={'right':(m[0],m[3],m[6]),'up':(m[1],m[4],m[7]),
                    'look':(-m[2],-m[5],-m[8]),'pos':(m[9],m[10],m[11]),'fov':fov}
            self._camera_cache[cam]=result
            return result
        except: return self._camera_cache.get(cam)

    def players_service(self,dm):
        for c in self.children(dm):
            if self.class_name(c)=="Players": return c
        return 0

    def team_tag_game(self,ws,ttl=5.0):
        now=time.perf_counter(); cached=getattr(self,'_team_tag_game',None)
        if cached and cached[0]==ws and now-cached[1]<ttl: return cached[2]
        marker=False
        try:
            chars=next((c for c in self.children(ws)
                        if self.class_name(c)=='Folder' and self.inst_name(c)=='Characters'),0)
            if chars:
                names={self.inst_name(x) for x in self.children(chars)}
                marker='Terrorists' in names and 'Counter-Terrorists' in names
        except: pass
        self._team_tag_game=(ws,now,marker)
        return marker

    def _adornee_char(self,bg):
        ad=self.u64(bg+0x508)
        if not (self.ok(ad) and self.inst_name(ad)=='Head' and
                self.class_name(ad) in ('Part','MeshPart')):
            ad=0
            try:
                raw=self.pm.read_bytes(bg,0x800)
                for i in range(0,0x800,8):
                    v=struct.unpack_from('<Q',raw,i)[0]
                    if self.ok(v) and self.inst_name(v)=='Head' and self.class_name(v) in ('Part','MeshPart'):
                        ad=v; break
            except: pass
        if not self.ok(ad): return 0
        cur=ad
        for _ in range(6):
            if not self.ok(cur): return 0
            if self.class_name(cur)=='Model': return cur
            cur=self.u64(cur+0x60)
        return 0

    def teammate_chars(self,local,ttl=0.25):
        now=time.perf_counter(); cached=getattr(self,'_team_chars',None)
        if cached and now-cached[0]<ttl: return cached[1]
        out=set()
        try:
            pg=next((c for c in self.children(local) if self.class_name(c)=='PlayerGui'),0)
            if pg:
                for bg in self.children(pg):
                    if self.class_name(bg)!='BillboardGui': continue
                    if self.inst_name(bg) not in ('NameTag','Arrow'): continue
                    ch=self._adornee_char(bg)
                    if ch: out.add(ch)
        except: pass
        if not out:
            prev=getattr(self,'_team_chars_prev',None)
            if prev and now-prev[0]<5.0: out=prev[1]
        else:
            self._team_chars_prev=(now,out)
        self._team_chars=(now,out)
        return out

    def is_corpse(self,char):
        try:
            nm=(self.inst_name(char) or '').lower()
            if nm.startswith(('__preparedragdoll','__pooledragdoll','ragdoll','corpse','deadbody','dead_body')): return True
            par=self.u64(char+0x60)
            if (self.inst_name(par) or '').lower()=='debris': return True
            for c in self.children(char):
                cn=self.class_name(c)
                if cn=='Humanoid':
                    hv=self.f32_opt(c+OFF['health']); mv=self.f32_opt(c+OFF['max_health'])
                    if hv is not None and mv is not None and mv>0 and hv<=0: return True
                elif cn=='Folder' and self.inst_name(c) in ('RagdollJoints','RagdollColliders'):
                    return True
        except: pass
        return False

    def player_dead(self,p,char):
        if self.is_corpse(char): return True
        try:
            pg=next((c for c in self.children(p) if self.class_name(c)=='PlayerGui'),0)
            if pg:
                dcv=next((c for c in self.children(pg) if self.inst_name(c)=='DeathCamVignette'),0)
                if dcv and self.u8(dcv+0x260): return True
        except: pass
        return False

    def weapon_map(self,ws,ttl=0.2):
        now=time.perf_counter(); cached=self._wm
        if cached and cached[0]==ws and now-cached[1]<ttl: return cached[2]
        result={}; viewmodels=next((c for c in self.children(ws) if self.inst_name(c)=="ViewModels"),0)
        if viewmodels:
            first=next((c for c in self.children(viewmodels) if self.inst_name(c)=="FirstPerson"),0)
            for parent in (viewmodels,first):
                if not parent: continue
                for model in self.children(parent):
                    try:
                        parts=self.inst_name(model).split(" - ")
                        if len(parts)!=3: continue
                        owner,weapon=parts[0],parts[1]
                        lower=weapon.lower()
                        result[owner.lower()]={'owner':owner,'weapon':weapon,'model':model,
                                               'katana':'katana' in lower,'shield':'shield' in lower}
                    except Exception:
                        pass
        self._wm=(ws,now,result)
        return result

    def temp_viewmodels(self,dm):
        now=time.time(); cached=getattr(self,'_temp_vm',None)
        if cached and now-cached[1]<2.0 and self.ok(cached[0]): return cached[0]
        def child(parent,name):
            for c in self.children(parent):
                try:
                    if self.inst_name(c)==name: return c
                except Exception: pass
            return 0
        rs=next((c for c in self.children(dm) if self.class_name(c)=="ReplicatedStorage"),0)
        folder=0
        if rs:
            assets=child(rs,"Assets"); temp=child(assets,"Temp") if assets else 0
            folder=child(temp,"ViewModels") if temp else 0
        self._temp_vm=(folder,now)
        return folder

    def back_items(self,dm,ttl=1.0):
        now=time.perf_counter(); cached=self._back
        if cached and cached[0]==dm and now-cached[1]<ttl: return cached[2]
        folder=self.temp_viewmodels(dm); items={}
        if folder:
            for model in self.children(folder):
                try:
                    parts=(self.inst_name(model) or "").split(" - ")
                    if len(parts)!=3: continue
                    owner,weapon=parts[0],parts[1]; lower=weapon.lower()
                    items.setdefault(owner.lower(),[]).append({'owner':owner,'weapon':weapon,'model':model,
                        'katana':'katana' in lower,'shield':'shield' in lower})
                except Exception: pass
        self._back=(dm,now,items)
        return items

    def bone_obb(self,char,bone,margin=1.10):
        cached=self._skeleton.get(char)
        if not cached: return None
        part=cached['bones'].get(bone)
        if not part: return None
        pr=self.part_props(part,True)
        if not pr or not pr.get('cframe') or not pr.get('size'): return None
        size=pr['size']; mat=pr['cframe']; pos=pr['pos']
        hx=size[0]*0.5*margin; hy=size[1]*0.5*margin; hz=size[2]*0.5*margin
        axes=((mat[0],mat[3],mat[6],hx),(mat[1],mat[4],mat[7],hy),(mat[2],mat[5],mat[8],hz))
        radius=math.sqrt(size[0]**2+size[1]**2+size[2]**2)*0.5*margin
        return {'pos':pos,'axes':axes,'radius':radius}

    def bone_pos(self,char,bone):
        cached=self._skeleton.get(char)
        if not cached: return None
        part=cached['bones'].get(bone)
        if not part: return None
        pr=self.part_props(part)
        return pr['pos'] if pr else None

    def viewmodel_depth(self,model,cam):
        root=next((c for c in self.children(model) if self.inst_name(c)=="HumanoidRootPart"),0)
        if not root: return None
        props=self.part_props(root)
        if not props: return None
        look=cam['look']; length=math.sqrt(look[0]*look[0]+look[1]*look[1]+look[2]*look[2]) or 1.0
        rel=(props['pos'][0]-cam['pos'][0],props['pos'][1]-cam['pos'][1],props['pos'][2]-cam['pos'][2])
        return (rel[0]*look[0]+rel[1]*look[1]+rel[2]*look[2])/length

    def shield_geometry(self,model):
        item=next((c for c in self.children(model) if self.inst_name(c)=="ItemVisual"),0)
        if not item: return []
        boxes=[]; queue=[(item,0)]; seen=set()
        while queue and len(seen)<1000:
            instance,depth=queue.pop(0)
            if instance in seen or depth>6: continue
            seen.add(instance)
            try:
                cls=self.class_name(instance)
                if cls in ("Part","MeshPart"):
                    props=self.part_props(instance,True)
                    if props and props["trans"]<0.95:
                        size=props["size"]; volume=size[0]*size[1]*size[2]
                        if volume>=0.05 and min(size)>0.01 and max(size)<10:
                            mat=props["cframe"]
                            axes=((mat[0],mat[3],mat[6],size[0]*0.5),
                                  (mat[1],mat[4],mat[7],size[1]*0.5),
                                  (mat[2],mat[5],mat[8],size[2]*0.5))
                            radius=math.sqrt(sum(v*v for v in size))*0.5
                            boxes.append({'pos':props["pos"],'axes':axes,'radius':radius,
                                          'volume':volume,'normal':(mat[2],mat[5],mat[8])})
                for child in self.children(instance): queue.append((child,depth+1))
            except Exception:
                pass
        boxes.sort(key=lambda box:box["volume"],reverse=True)
        return boxes[:6]

    def prim_of(self,inst):
        return self.u64(inst+OFF['primitive'])

    def trans_of(self,inst):
        now=time.perf_counter(); cached=self._trans.get(inst)
        if cached and now-cached[1]<0.35: return cached[0]
        value=self.f32_opt(inst+OFF['transparency'])
        if value is not None:
            if len(self._trans)>6000: self._trans.clear()
            self._trans[inst]=(value,now)
        return value

    def part_props(self,inst,with_cframe=False):
        prim=self.prim_of(inst)
        if not self.ok(prim): return None
        try:
            raw=self.pm.read_bytes(prim+OFF['bone_cframe'],OFF['size']-OFF['bone_cframe']+12)
            size=struct.unpack_from('<3f',raw,OFF['size']-OFF['bone_cframe'])
            pos=struct.unpack_from('<3f',raw,OFF['bone_pos']-OFF['bone_cframe'])
            flags=raw[OFF['flags']-OFF['bone_cframe']]
            trans=self.trans_of(inst)
            result={'prim':prim,'size':size,'pos':pos,'trans':1.0 if trans is None else trans,
                    'collide':bool(flags&FLAG_CANCOLLIDE),'anchored':bool(flags&FLAG_ANCHORED)}
            if with_cframe: result['cframe']=struct.unpack_from('<12f',raw,0)
            return result
        except: return None

    def get_map_parts(self,ws,exclude,limit=1600,origin=None):
        """Только CanCollide=true части, исключая персонажей"""
        parts=[]; queue=[(ws,0)]; head=0; seen=set(); scan_cap=limit*2
        deadline=time.perf_counter()+1.5
        while head<len(queue) and len(parts)<scan_cap and time.perf_counter()<deadline:
            inst,depth=queue[head]; head+=1
            if depth>12: continue
            for ch in self.children(inst):
                if ch in exclude or ch in seen: continue
                seen.add(ch); cn=self.class_name(ch)
                low=(self.inst_name(ch) or '').lower()
                if cn in ('Part','MeshPart','WedgePart','UnionOperation'):
                    if low.startswith('smokevolumequery'): continue
                    pr=self.part_props(ch,True)
                    if not pr or not pr['collide']: continue
                    size=pr['size']; pos=pr['pos']; m=pr['cframe']
                    if not all(math.isfinite(v) for v in (*size,*pos,*m)): continue
                    if min(size)<0.0001 or max(size)>2000: continue
                    axes=[(m[0],m[3],m[6],size[0]*0.5),
                          (m[1],m[4],m[7],size[1]*0.5),
                          (m[2],m[5],m[8],size[2]*0.5)]
                    radius=math.sqrt(sum(v*v for v in size))*0.5
                    parts.append({'pos':pos,'axes':axes,'radius':radius})
                elif cn in ('Model','Folder'):
                    if low in ('debris','characters','_pvs_culledcharacters','viewmodels',
                               'firstperson','thirdpersonweaponstash'): continue
                    if low.startswith('__'): continue
                    if cn=='Model' and any(self.class_name(x)=='Humanoid' for x in self.children(ch)):
                        continue
                    if any(k in low for k in ('ragdoll','deadbody','dead_body','corpse')): continue
                    queue.append((ch,depth+1))
                if len(parts)>=scan_cap: break
        if origin is not None:
            parts.sort(key=lambda part:math.dist(part['pos'],origin))
        return parts[:limit]

    def _read_char(self,char,min_interval=0.0):
        cached=self._skeleton.get(char)
        now=time.perf_counter()
        if not cached:
            humanoid=0; bone_parts={}
            for part in self.children(char):
                nm=self.inst_name(part); cn=self.class_name(part)
                if cn=="Humanoid": humanoid=part
                elif nm in BONE_NAMES: bone_parts[nm]=part
            if len(bone_parts)<3: return None
            cached={'humanoid':humanoid,'bones':bone_parts,'last':{},'axes':None,
                    'check':now,'rescan':now}
            if len(self._skeleton)>512: self._skeleton.clear()
            self._skeleton[char]=cached
        if cached.get('snap') and min_interval>0 and now-cached.get('full_t',0.0)<min_interval:
            return dict(cached['snap'])
        if now-cached.get('check',0.0)>1.5:
            cached['check']=now
            bad=False
            for nm in ('Head','UpperTorso','HumanoidRootPart'):
                part=cached['bones'].get(nm)
                if part and self.inst_name(part)!=nm: bad=True; break
            if bad:
                self._skeleton.pop(char,None)
                return self._read_char(char)
        bones_map=cached['bones']
        need=('Head' not in bones_map or 'HumanoidRootPart' not in bones_map
              or ('UpperTorso' in bones_map and len(bones_map)<16)
              or ('Torso' in bones_map and len(bones_map)<6))
        if need and now-cached.get('rescan',0.0)>0.5:
            cached['rescan']=now
            for part in self.children(char):
                nm=self.inst_name(part)
                if nm in BONE_NAMES and nm not in bones_map: bones_map[nm]=part
        hp,maxhp,bones,trans,boxes=100.,100.,{}, {},{}
        state=None
        humanoid=cached['humanoid']; last=cached.setdefault('last',{})
        if humanoid:
            hv=self.f32_opt(humanoid+OFF['health']); mv=self.f32_opt(humanoid+OFF['max_health'])
            if hv is not None and mv is not None and mv>0 and 0<=hv<=mv: hp,maxhp=hv,mv
            state_ptr=self.u64(humanoid+OFF['humanoid_state'])
            if self.ok(state_ptr): state=self.u8(state_ptr+OFF['state_id'])
        for nm,part in bones_map.items():
            pr=self.part_props(part,True)
            if pr and all(math.isfinite(v) and abs(v)<1e7 for v in pr['pos']):
                last[nm]=(pr['pos'],pr['trans'],now)
                bones[nm]=pr['pos']; trans[nm]=pr['trans']
                if pr.get('cframe') and pr['size'] and min(pr['size'])>0.01 and max(pr['size'])<30:
                    boxes[nm]={'pos':pr['pos'],'size':pr['size'],'cframe':pr['cframe'],'trans':pr['trans']}
                if nm=="HumanoidRootPart" and pr.get('cframe'):
                    mat=pr['cframe']
                    cached['axes']=((mat[0],mat[3],mat[6]),(mat[1],mat[4],mat[7]),
                                     (-mat[2],-mat[5],-mat[8]))
            elif nm in last and now-last[nm][2]<0.6:
                bones[nm]=last[nm][0]; trans[nm]=last[nm][1]
        if not cached.get('axes') and now-cached.get('axes_scan',0)>1.0:
            cached['axes_scan']=now
            root_part=bones_map.get('HumanoidRootPart')
            if root_part:
                pr=self.part_props(root_part,True)
                if pr and pr.get('cframe'):
                    mat=pr['cframe']
                    cached['axes']=((mat[0],mat[3],mat[6]),(mat[1],mat[4],mat[7]),
                                     (-mat[2],-mat[5],-mat[8]))
        if len(bones)<3:
            self._skeleton.pop(char,None); return None
        root=bones.get('HumanoidRootPart') or bones.get('UpperTorso') or bones.get('Torso')
        if not root: return None
        vis=sum(1 for nm,tr in trans.items()
                if nm not in SKIP_VIS and not nm.startswith('Hitbox') and tr<0.6)
        axes=cached.get('axes') or ((1,0,0),(0,1,0),(0,0,-1))
        result={'hp':hp,'maxhp':maxhp,'bones':bones,'root':root,'trans':trans,
                'vis_count':vis,'state':state,'dead':state in (1,15,16),
                'right':axes[0],'up':axes[1],'forward':axes[2],'boxes':boxes}
        cached['snap']=result; cached['full_t']=now
        return dict(result)

    def probe_char(self,char):
        cached=self._skeleton.get(char)
        if not cached: return self._read_char(char)
        now=time.perf_counter()
        pc=cached.get('probe')
        if pc and now-pc[0]<0.05: return dict(pc[1])
        root_part=cached['bones'].get('HumanoidRootPart')
        if not root_part: return self._read_char(char)
        pr=self.part_props(root_part,True)
        if not pr: return self._read_char(char)
        humanoid=cached.get('humanoid') or 0
        hp,maxhp,state=100.,100.,None
        if humanoid:
            hv=self.f32_opt(humanoid+OFF['health']); mv=self.f32_opt(humanoid+OFF['max_health'])
            if hv is not None and mv is not None and mv>0 and 0<=hv<=mv: hp,maxhp=hv,mv
            sp=self.u64(humanoid+OFF['humanoid_state'])
            if self.ok(sp): state=self.u8(sp+OFF['state_id'])
        axes=cached.get('axes') or ((1,0,0),(0,1,0),(0,0,-1))
        if pr.get('cframe'):
            mat=pr['cframe']
            axes=((mat[0],mat[3],mat[6]),(mat[1],mat[4],mat[7]),(-mat[2],-mat[5],-mat[8]))
        result={'hp':hp,'maxhp':maxhp,'bones':{'HumanoidRootPart':pr['pos']},'root':pr['pos'],
                'trans':{},'vis_count':0,'state':state,'dead':state in (1,15,16),
                'right':axes[0],'up':axes[1],'forward':axes[2],'lod':True}
        cached['probe']=(now,result)
        return dict(result)

    def player_data(self,p,local,local_team=0,cam_pos=None,max_dist=None):
        try:
            if self.class_name(p)!='Player': return None
            name=self.rstring(p+OFF['player_name']); user_id=self.u64(p+OFF['player_id'])
            if not name or not (0<user_id<0x8000000000000000): return None
            char=self.u64(p+OFF['player_character'])
            if not self.ok(char) or self.class_name(char)!='Model': return None
            if self.player_dead(p,char): return None
            d=None
            if cam_pos is not None and max_dist is not None and p!=local:
                d=self.probe_char(char)
                if d and d.get('lod') and math.dist(d['root'],cam_pos)<=max_dist:
                    d=self._read_char(char,0.02)
            if not d: d=self._read_char(char,0.02 if p!=local else 0.0)
            if not d: return None
            if p!=local and not d.get('lod') and d.get('vis_count',0)==0: return None
            team=self.u64(p+OFF['player_team'])
            d.update({'name':name,'local':p==local,'ptr':p,'char':char,'is_npc':False,
                      'user_id':user_id,'team':team,'teammate':bool(team and team==local_team)})
            return d
        except: return None

    def find_npc_models(self,ws,exclude,limit=60):
        models=[]; queue=[(ws,0)]; seen=set()
        while queue and len(models)<limit:
            inst,depth=queue.pop(0)
            if depth>6: continue
            for child in self.children(inst):
                if child in exclude or child in seen: continue
                seen.add(child); cls=self.class_name(child)
                low=(self.inst_name(child) or '').lower()
                if low in ('debris','_pvs_culledcharacters','viewmodels','firstperson',
                           'thirdpersonweaponstash') or low.startswith('__'): continue
                if cls=='Model':
                    if any(self.class_name(x)=='Humanoid' for x in self.children(child)):
                        models.append(child)
                    queue.append((child,depth+1))
                elif cls=='Folder': queue.append((child,depth+1))
                if len(models)>=limit: break
        return models

    def get_npcs(self,ws,exclude,limit=60,models=None,cam_pos=None,max_dist=None):
        if models is None: models=self.find_npc_models(ws,exclude,limit)
        candidates=[]
        for child in models:
            d=self.probe_char(child)
            if not d: continue
            if cam_pos is not None and max_dist is not None:
                dist=math.dist(d['root'],cam_pos)
                if dist>max_dist: continue
                candidates.append((dist,child,d))
            else:
                candidates.append((0.0,child,d))
        candidates.sort(key=lambda item:item[0])
        npcs=[]
        for dist,child,probe in candidates[:limit]:
            d=self._read_char(child,0.05)
            if not d: continue
            name=self.inst_name(child) or 'NPC'; normalized=name.strip().lower().replace(' ','_').replace('-','_')
            dead_name=('deadbody' in normalized or 'dead_body' in normalized or
                       'corpse' in normalized or 'ragdoll' in normalized)
            d.update({'name':name,'local':False,'ptr':child,'char':child,'is_npc':True,
                      'team':0,'teammate':False,'dead':d.get('dead',False) or dead_name})
            npcs.append(d)
        return npcs

class Toggle(QWidget):
    def __init__(self,text,val,cb,acc):
        super().__init__(); self.text,self.cb,self.acc=text,cb,acc
        self._on=val; self._pos=1.0 if val else 0.0
        self.setFixedHeight(34); self.setCursor(Qt.PointingHandCursor)
        self.anim=QPropertyAnimation(self,b"knob"); self.anim.setDuration(180)
        self.anim.setEasingCurve(QEasingCurve.InOutCubic)
    def getKnob(self): return self._pos
    def setKnob(self,v): self._pos=v; self.update()
    knob=pyqtProperty(float,getKnob,setKnob)
    def mousePressEvent(self,e):
        self._on=not self._on; self.anim.stop(); self.anim.setStartValue(self._pos)
        self.anim.setEndValue(1.0 if self._on else 0.0); self.anim.start(); self.cb(self._on)
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont("Segoe UI",10))
        p.setPen(QColor(235,235,240) if self._on else QColor(150,150,160))
        p.drawText(QRectF(0,0,self.width()-60,self.height()),Qt.AlignVCenter|Qt.AlignLeft,self.text)
        w,h=42,22; x=self.width()-w-4; y=(self.height()-h)/2
        a=QColor(*self.acc); off=QColor(58,58,68)
        bg=QColor(int(off.red()+(a.red()-off.red())*self._pos),
                  int(off.green()+(a.green()-off.green())*self._pos),
                  int(off.blue()+(a.blue()-off.blue())*self._pos))
        p.setPen(Qt.NoPen); p.setBrush(bg); p.drawRoundedRect(QRectF(x,y,w,h),h/2,h/2)
        if self._pos>0.05:
            g=QRadialGradient(x+w-11,y+h/2,18); c=QColor(a); c.setAlpha(int(70*self._pos))
            g.setColorAt(0,c); g.setColorAt(1,Qt.transparent)
            p.setBrush(g); p.drawEllipse(QPointF(x+w-11,y+h/2),18,18)
        p.setBrush(QColor(255,255,255)); p.drawEllipse(QPointF(x+11+(w-22)*self._pos,y+h/2),8,8)

class Slider(QWidget):
    def __init__(self,text,val,mn,mx,cb,acc,fmt="{:.0f}",scale=1.0,locked=False,step=1.0,editable=False):
        super().__init__(); self.text,self.mn,self.mx,self.cb=text,mn,mx,cb
        self.acc,self.fmt,self.scale=acc,fmt,scale
        self.locked=locked; self.step=step; self.editable=editable; self.edit=None
        self.val=max(mn,min(mx,val))
        if self.step: self.val=max(mn,min(mx,round(self.val/self.step)*self.step))
        self.drag=False
        self.setFixedHeight(50)
        self.setCursor(Qt.ForbiddenCursor if locked else Qt.PointingHandCursor)
        if editable:
            self.edit=QLineEdit(self)
            self.edit.setAlignment(Qt.AlignRight)
            self.edit.setFrame(False)
            self.edit.setText(self.fmt.format(self.val/self.scale))
            self.edit.setReadOnly(locked)
            self.edit.setCursor(Qt.ForbiddenCursor if locked else Qt.IBeamCursor)
            ac='%02X%02X%02X'%tuple(acc)
            self.edit.setStyleSheet(
                f"QLineEdit{{background:transparent;border:none;padding:0 2px;"
                f"color:{'#73737F' if locked else '#'+ac};font:700 10pt 'Segoe UI';}}")
            self.edit.editingFinished.connect(self._commit_edit)
    def resizeEvent(self,e):
        if self.edit: self.edit.setGeometry(self.width()-70,0,66,26)
        super().resizeEvent(e)
    def _commit_edit(self):
        if not self.edit or self.locked: return
        txt=self.edit.text().strip().replace(',','.').replace('x','').replace('X','')
        try: v=float(txt)
        except:
            self.edit.setText(self.fmt.format(self.val/self.scale)); return
        raw=v*self.scale
        raw=max(self.mn,min(self.mx,raw))
        if self.step: raw=max(self.mn,min(self.mx,round(raw/self.step)*self.step))
        self.val=raw
        self.cb(raw/self.scale)
        self.edit.setText(self.fmt.format(raw/self.scale))
        self.update()
    def _track(self): return QRectF(4,32,self.width()-8,6)
    def _ratio(self): return (self.val-self.mn)/(self.mx-self.mn)
    def _set(self,x):
        if self.locked: return
        t=self._track(); r=max(0.,min(1.,(x-t.x())/t.width()))
        self.val=self.mn+r*(self.mx-self.mn)
        if self.step: self.val=max(self.mn,min(self.mx,round(self.val/self.step)*self.step))
        if self.edit: self.edit.setText(self.fmt.format(self.val/self.scale))
        self.cb(self.val/self.scale); self.update()
    def mousePressEvent(self,e):
        if self.locked: return
        self.drag=True; self._set(e.x())
    def mouseMoveEvent(self,e):
        if self.locked: return
        if self.drag: self._set(e.x())
    def mouseReleaseEvent(self,e): self.drag=False
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        dim=self.locked
        label=self.text+("  [пресет]" if dim else "")
        p.setFont(QFont("Segoe UI",10))
        p.setPen(QColor(115,115,128) if dim else QColor(200,200,210))
        p.drawText(QRectF(4,0,self.width()-70,26),Qt.AlignVCenter|Qt.AlignLeft,label)
        ac=QColor(110,110,122) if dim else QColor(*self.acc)
        p.setPen(ac); p.setFont(QFont("Segoe UI",10,QFont.Bold))
        if not self.edit:
            p.drawText(QRectF(self.width()-70,0,66,26),Qt.AlignVCenter|Qt.AlignRight,
                       self.fmt.format(self.val/self.scale))
        t=self._track(); p.setPen(Qt.NoPen)
        p.setBrush(QColor(38,38,46) if dim else QColor(48,48,58)); p.drawRoundedRect(t,3,3)
        fill=QRectF(t.x(),t.y(),t.width()*self._ratio(),t.height())
        g=QLinearGradient(fill.topLeft(),fill.topRight())
        d=QColor(ac); d.setAlpha(120); g.setColorAt(0,d); g.setColorAt(1,ac)
        p.setBrush(g); p.drawRoundedRect(fill,3,3)
        kx=t.x()+t.width()*self._ratio()
        if not dim:
            gl=QRadialGradient(kx,t.center().y(),14); c=QColor(ac); c.setAlpha(90)
            gl.setColorAt(0,c); gl.setColorAt(1,Qt.transparent)
            p.setBrush(gl); p.drawEllipse(QPointF(kx,t.center().y()),14,14)
        p.setBrush(QColor(190,190,200) if dim else QColor(255,255,255))
        p.drawEllipse(QPointF(kx,t.center().y()),7,7)
        p.setBrush(ac); p.drawEllipse(QPointF(kx,t.center().y()),4,4)

class ColorPick(QWidget):
    def __init__(self,text,rgb,cb):
        super().__init__(); self.text,self.rgb,self.cb=text,rgb,cb
        self.setFixedHeight(34); self.setCursor(Qt.PointingHandCursor)
    def mousePressEvent(self,e):
        c=QColorDialog.getColor(QColor(*self.rgb),self,"Цвет")
        if c.isValid(): self.rgb=[c.red(),c.green(),c.blue()]; self.cb(self.rgb); self.update()
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont("Segoe UI",10)); p.setPen(QColor(200,200,210))
        p.drawText(QRectF(4,0,self.width()-50,self.height()),Qt.AlignVCenter,self.text)
        r=QRectF(self.width()-40,6,32,22)
        p.setPen(QPen(QColor(255,255,255,50),1)); p.setBrush(QColor(*self.rgb)); p.drawRoundedRect(r,6,6)

class Combo(QWidget):
    def __init__(self,text,items,cur,cb,acc):
        super().__init__(); self.setFixedHeight(56)
        l=QVBoxLayout(self); l.setContentsMargins(4,0,4,0); l.setSpacing(3)
        lab=QLabel(text); lab.setStyleSheet("color:#C8C8D2;font:10pt 'Segoe UI';background:transparent;")
        l.addWidget(lab)
        self.box=QComboBox(); self.box.addItems(items)
        if cur in items: self.box.setCurrentText(cur)
        a='#%02X%02X%02X'%tuple(acc)
        self.box.setStyleSheet(f"QComboBox{{background:rgba(45,45,55,200);color:#E8E8F0;border:1px solid rgba(255,255,255,25);border-radius:8px;padding:6px 10px;font:10pt 'Segoe UI';}}QComboBox:hover{{border:1px solid {a};}}QComboBox::drop-down{{border:none;width:20px;}}QComboBox QAbstractItemView{{background:#1C1C24;color:#E8E8F0;border:1px solid {a};selection-background-color:{a};selection-color:#000;outline:none;}}")
        self.box.currentTextChanged.connect(cb); l.addWidget(self.box)

class Section(QLabel):
    def __init__(self,text,acc):
        super().__init__(text.upper())
        a='#%02X%02X%02X'%tuple(acc)
        self.setStyleSheet(f"color:{a};font:700 9pt 'Segoe UI';letter-spacing:2px;background:transparent;padding-top:8px;")

class KeyBind(QWidget):
    def __init__(self,text,vk,cb,acc):
        super().__init__(); self.text,self.vk,self.cb,self.acc=text,vk,cb,acc
        self.waiting=False; self.setFixedHeight(40); self.setCursor(Qt.PointingHandCursor)
        self.u=ctypes.windll.user32
    def mousePressEvent(self,e):
        self.waiting=True; self.update()
        self.timer=QTimer(); self.timer.timeout.connect(self.check_key); self.timer.start(10)
    def check_key(self):
        for vk in range(8,256):
            if self.u.GetAsyncKeyState(vk)&0x8000:
                self.vk=vk; self.cb(vk); self.waiting=False
                self.timer.stop(); self.update(); return
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont("Segoe UI",10)); p.setPen(QColor(200,200,210))
        p.drawText(QRectF(4,0,self.width()-100,self.height()),Qt.AlignVCenter,self.text)
        key_name=self.get_key_name(self.vk) if not self.waiting else "..."
        r=QRectF(self.width()-90,6,80,28)
        p.setPen(QPen(QColor(*self.acc),1)); p.setBrush(QColor(40,40,50)); p.drawRoundedRect(r,6,6)
        p.setPen(QColor(*self.acc)); p.drawText(r,Qt.AlignCenter,key_name)
    def get_key_name(self,vk):
        names={0x61:"NUM1",0x62:"NUM2",0x63:"NUM3",0x64:"NUM4",0x65:"NUM5",
               0x66:"NUM6",0x67:"NUM7",0x68:"NUM8",0x69:"NUM9",0x60:"NUM0",
               0x2D:"INSERT",0x23:"END",0x24:"HOME",0x21:"PAGEUP",0x22:"PAGEDOWN",
               0x70:"F1",0x71:"F2",0x72:"F3",0x73:"F4",0x74:"F5",0x75:"F6",
               0x76:"F7",0x77:"F8",0x78:"F9",0x79:"F10",0x7A:"F11",0x7B:"F12",
               0x01:"LMB",0x02:"RMB",0x04:"MMB",0x10:"SHIFT",0x11:"CTRL",0x12:"ALT",
               0x20:"SPACE",0x09:"TAB",0x0D:"ENTER",0x08:"BACKSPACE",
               0x41:"A",0x42:"B",0x43:"C",0x44:"D",0x45:"E",0x46:"F",0x47:"G",0x48:"H",
               0x49:"I",0x4A:"J",0x4B:"K",0x4C:"L",0x4D:"M",0x4E:"N",0x4F:"O",0x50:"P",
               0x51:"Q",0x52:"R",0x53:"S",0x54:"T",0x55:"U",0x56:"V",0x57:"W",0x58:"X",
               0x59:"Y",0x5A:"Z",0x30:"0",0x31:"1",0x32:"2",0x33:"3",0x34:"4",
               0x35:"5",0x36:"6",0x37:"7",0x38:"8",0x39:"9"}
        return names.get(vk,f"VK_{vk}")

class NavItem(QWidget):
    def __init__(self,icon,text,active,cb,acc):
        super().__init__(); self.icon,self.text,self.active,self.cb,self.acc=icon,text,active,cb,acc
        self.setFixedHeight(36); self.setCursor(Qt.PointingHandCursor)
    def mousePressEvent(self,e): self.cb()
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        a=QColor(*self.acc); r=QRectF(0,0,self.width(),self.height())
        if self.active:
            c=QColor(a); c.setAlpha(38); p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawRoundedRect(r,9,9)
            p.setBrush(a); p.drawRoundedRect(QRectF(0,9,3,18),2,2)
        p.setPen(a if self.active else QColor(130,130,145))
        p.setFont(QFont("Segoe UI",11))
        p.drawText(QRectF(16,0,24,self.height()),Qt.AlignVCenter|Qt.AlignLeft,self.icon)
        p.setFont(QFont("Segoe UI",9,QFont.Bold))
        p.setPen(QColor(238,238,246) if self.active else QColor(150,150,165))
        p.drawText(QRectF(44,0,self.width()-52,self.height()),Qt.AlignVCenter|Qt.AlignLeft,self.text)

class Card(QFrame):
    def __init__(self,title,acc):
        super().__init__(); self.setObjectName("Card")
        self.setAttribute(Qt.WA_StyledBackground,True)
        self.setStyleSheet("QFrame#Card{background:rgba(255,255,255,6);border:1px solid rgba(255,255,255,16);border-radius:12px;}")
        self.body=QVBoxLayout(self); self.body.setContentsMargins(12,10,12,10); self.body.setSpacing(2)
        if title:
            t=QLabel(title.upper())
            t.setStyleSheet("color:#%02X%02X%02X;font:700 8pt 'Segoe UI';letter-spacing:2px;background:transparent;padding:0 0 4px 2px;"%tuple(acc))
            self.body.addWidget(t)
    def add(self,w): self.body.addWidget(w)

class Menu(QMainWindow):
    PAGES=[('✦','AIM'),('◈','TRIGGER'),('▣','ESP'),('◎','FOV'),('⚙','MISC')]
    def __init__(self,cfg,ov):
        super().__init__(); self.cfg,self.ov=cfg,ov
        self.setFixedSize(900,640)
        self.setWindowFlags(Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.page=0; self._drag=None; self.live_lbl=None
        self._live=QTimer(self); self._live.timeout.connect(self._update_live); self._live.start(400)
        self._build()
    def _build(self):
        root=QWidget(); self.setCentralWidget(root)
        v=QVBoxLayout(root); v.setContentsMargins(0,0,0,0); v.setSpacing(0)
        v.addWidget(self._header())
        body=QWidget(); b=QHBoxLayout(body); b.setContentsMargins(0,0,0,0); b.setSpacing(0)
        b.addWidget(self._sidebar())
        self.scroll=QScrollArea(); self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}QScrollArea>QWidget>QWidget{background:transparent;}QScrollBar:vertical{background:transparent;width:6px;margin:4px 2px;}QScrollBar::handle:vertical{background:rgba(255,255,255,45);border-radius:3px;min-height:30px;}QScrollBar::add-line,QScrollBar::sub-line{height:0;}QScrollBar::add-page,QScrollBar::sub-page{background:none;}")
        b.addWidget(self.scroll,1)
        v.addWidget(body,1)
        self._page()
    def _header(self):
        head=QWidget(); head.setFixedHeight(58)
        h=QHBoxLayout(head); h.setContentsMargins(20,10,14,4); h.setSpacing(10)
        logo=QLabel("◈"); logo.setStyleSheet("color:#%02X%02X%02X;font:800 17pt 'Segoe UI';background:transparent;"%tuple(self.cfg['accent']))
        h.addWidget(logo)
        t=QLabel("SMOKY"); t.setStyleSheet("color:#F2F2F7;font:800 15pt 'Segoe UI';letter-spacing:3px;background:transparent;")
        h.addWidget(t)
        s=QLabel("PHANTOM"); s.setStyleSheet("color:#6E6E7E;font:700 8pt 'Segoe UI';letter-spacing:2px;background:transparent;padding-top:7px;")
        h.addWidget(s); h.addStretch()
        hint=QLabel("INSERT — меню   ·   END — выход")
        hint.setStyleSheet("color:#5C5C6C;font:8pt 'Segoe UI';background:transparent;")
        h.addWidget(hint)
        x=QPushButton("✕"); x.setFixedSize(28,28); x.setCursor(Qt.PointingHandCursor)
        x.setStyleSheet("QPushButton{background:rgba(255,255,255,12);color:#AAA;border:none;border-radius:14px;font:12pt;}QPushButton:hover{background:rgba(255,70,70,180);color:#fff;}")
        x.clicked.connect(lambda:(self.hide(),setattr(self.ov,'menu_open',False)))
        h.addWidget(x)
        return head
    def _sidebar(self):
        side=QWidget(); side.setFixedWidth(172)
        s=QVBoxLayout(side); s.setContentsMargins(12,10,8,14); s.setSpacing(4)
        self.nav_items=[]
        for i,(icon,name) in enumerate(self.PAGES):
            item=NavItem(icon,name,i==self.page,lambda idx=i:self._select(idx),self.cfg['accent'])
            self.nav_items.append(item); s.addWidget(item)
        s.addStretch()
        foot=QLabel("v1 · A.E. 2026")
        foot.setStyleSheet("color:#4E4E5E;font:7pt 'Segoe UI';background:transparent;padding-left:10px;")
        s.addWidget(foot)
        return side
    def _select(self,idx):
        if idx==self.page: return
        self.page=idx
        for i,item in enumerate(getattr(self,'nav_items',[])):
            item.active=(i==idx); item.update()
        self._page()
    def _refresh_nav(self):
        for item in getattr(self,'nav_items',[]):
            item.acc=self.cfg['accent']; item.update()
    def _update_live(self):
        lbl=getattr(self,'live_lbl',None)
        if not lbl: return
        try:
            ov=self.ov
            state='ВКЛ' if ov.local_scoped else 'выкл'
            lbl.setText(f"FOV {ov.local_fov:.1f}°   прицел: {state}   оружие: {ov.local_weapon or '—'}")
        except Exception:
            lbl.setText("—")
    def _hint(self,text):
        l=QLabel(text); l.setWordWrap(True)
        l.setStyleSheet("color:#7C7C90;font:9pt 'Segoe UI';background:transparent;padding:2px 2px 6px 2px;")
        return l
    def _page(self):
        try: self._page_impl()
        except Exception as e: note_error('menu',e)
    def _page_impl(self):
        self.live_lbl=None
        pg=QWidget()
        row=QHBoxLayout(pg); row.setContentsMargins(14,8,16,16); row.setSpacing(12)
        c1=QVBoxLayout(); c1.setSpacing(10)
        c2=QVBoxLayout(); c2.setSpacing(10)
        row.addLayout(c1); row.addLayout(c2)
        A=self.cfg['accent']; E,M,U,HK,T=self.cfg['esp'],self.cfg['aim'],self.cfg['ui'],self.cfg['hotkeys'],self.cfg['trigger']
        def upd(): save_cfg(self.cfg); self.ov.repaint(); self._refresh_nav()
        def tog(d,k):
            def f(v): d[k]=v; upd()
            return f
        def sld(d,k):
            def f(v): d[k]=v; upd()
            return f
        if self.page==0:
            aim=Card("Aim Assist",A); c1.addWidget(aim)
            aim.add(Toggle("Включить",M['on'],tog(M,'on'),A))
            aim.add(Toggle("Не целиться в своих",M['team_check'],tog(M,'team_check'),A))
            aim.add(Toggle("Игнорировать Katana",M.get('skip_katana',True),tog(M,'skip_katana'),A))
            aim.add(Toggle("Игнорировать Riot Shield",M.get('skip_shield',True),tog(M,'skip_shield'),A))
            vis=Card("Видимость",A); c1.addWidget(vis)
            vis.add(Toggle("Wall check",M.get('wall_check',False),tog(M,'wall_check'),A))
            vis.add(Toggle("Invisible check",M.get('invisible_check',False),tog(M,'invisible_check'),A))
            fmap={'players':'Только игроки','npc':'Только NPC','both':'Игроки и NPC'}
            cur=fmap.get(M.get('target_filter','players'),'Только игроки')
            def set_filter(v):
                M['target_filter']={'Только игроки':'players','Только NPC':'npc','Игроки и NPC':'both'}.get(v,'players')
                upd()
            vis.add(Combo("Цели",['Только игроки','Только NPC','Игроки и NPC'],cur,set_filter,A))
            c1.addStretch()
            par=Card("Параметры",A); c2.addWidget(par)
            par.add(Slider("Сила за кадр %",M['strength']*100,5,100,lambda v:(M.update(strength=v/100.0),upd()),A,"{:.0f}%"))
            par.add(Slider("Макс. дистанция",M['max_dist'],20,1000,sld(M,'max_dist'),A,"{:.0f} м"))
            par.add(Combo("Кость",['Auto','Head','UpperTorso','Torso','HumanoidRootPart','LowerTorso'],M.get('bone','Auto'),lambda v:(M.update(bone=v),upd()),A))
            pred=Card("Динамическое предсказание",A); c2.addWidget(pred)
            pred.add(Toggle("Dynamic Predict",M.get('predict',False),tog(M,'predict'),A))
            pred.add(Slider("Макс. предикт мс",M.get('predict_ms',250),1,1000,sld(M,'predict_ms'),A,"{:.0f} мс"))
            game=Card("Профиль игры",A); c2.addWidget(game)
            def set_mode(v):
                M['game_mode']=v
                if v in GAME_PRESETS: M['sens_mult']=GAME_PRESETS[v]
                save_cfg(self.cfg); QTimer.singleShot(0,self._page)
            mode=M.get('game_mode','Custom')
            game.add(Combo("Игра",['Flick','RIVALS','Custom'],mode,set_mode,A))
            locked=mode in GAME_PRESETS
            game.add(Slider("Множитель",M.get('sens_mult',1.0),0.1,100.0,
                            lambda v:(M.update(sens_mult=round(v,2)),upd()),A,"x{:.2f}",1.0,locked,0.01,True))
            game.add(Toggle("Лимит Max px / кадр",M.get('max_px_on',True),tog(M,'max_px_on'),A))
            game.add(Slider("Max px / кадр",M.get('max_speed',80),10,300,sld(M,'max_speed'),A,"{:.0f} px"))
            game.add(Toggle("Курсор прямо к цели",M.get('absolute_mouse',True),tog(M,'absolute_mouse'),A))
            game.add(self._hint("Wall check — точный OBB-рейкаст по Size+CFrame.\nInvisible — по Transparency частей."))
            c2.addStretch()
        elif self.page==1:
            trg=Card("Triggerbot",A); c1.addWidget(trg)
            trg.add(Toggle("Включить trigger",T.get('on',False),tog(T,'on'),A))
            trg.add(Toggle("Снайперка: только с прицелом",T.get('scope_gate',True),tog(T,'scope_gate'),A))
            trg.add(Toggle("Не стрелять через стену",T.get('wall_check',True),tog(T,'wall_check'),A))
            trg.add(Toggle("Игнорировать Katana",T.get('skip_katana',True),tog(T,'skip_katana'),A))
            trg.add(Toggle("Игнорировать Riot Shield",T.get('skip_shield',True),tog(T,'skip_shield'),A))
            trg.add(Combo("Кость триггера",['Auto','Head','UpperTorso','Torso','LowerTorso','HumanoidRootPart'],T.get('bone','Auto'),lambda v:(T.update(bone=v),upd()),A))
            trg.add(Slider("Задержка клика",T.get('hold_ms',1),1,50,lambda v:(T.update(hold_ms=v),upd()),A,"{:.0f} мс"))
            trg.add(Slider("Макс. дистанция",T.get('max_dist',350),20,1000,lambda v:(T.update(max_dist=v),upd()),A,"{:.0f} м"))
            c1.addStretch()
            how=Card("Как это работает",A); c2.addWidget(how)
            how.add(self._hint("Центральный луч должен пересечь голову, торс или корень цели. "
                               "Без радиуса и КД: решение принимается каждый кадр. "
                               "Стена проверяется тем же OBB-рейкастом, что и в Aim."))
            scope=Card("Снайперка / прицел",A); c2.addWidget(scope)
            scope.add(self._hint("Если в руках Sniper и прицел не включён — триггер не стреляет. "
                                 "Состояние определяется по FOV камеры + позе вьюмодели."))
            self.live_lbl=QLabel("—")
            self.live_lbl.setStyleSheet("color:#9A9AAE;font:9pt 'Consolas';background:transparent;padding:6px 2px 2px 2px;")
            scope.add(self.live_lbl)
            c2.addStretch()
        elif self.page==2:
            gen=Card("Общее",A); c1.addWidget(gen)
            gen.add(Toggle("Включить ESP",E['on'],tog(E,'on'),A))
            gen.add(Toggle("Показывать тиммейтов",E['show_team'],tog(E,'show_team'),A))
            gen.add(Slider("Макс. дистанция",E['max_dist'],50,2000,sld(E,'max_dist'),A,"{:.0f} м"))
            gen.add(Slider("Толщина линий",E['thickness'],1,5,sld(E,'thickness'),A,"{:.0f} px"))
            gen.add(Toggle("Градиент по дистанции",E.get('grad_dist',False),tog(E,'grad_dist'),A))
            box=Card("Боксы",A); c1.addWidget(box)
            box.add(Toggle("Боксы",E['box'],tog(E,'box'),A))
            box.add(Combo("Стиль",['corners','full','3d'],E['box_style'],lambda v:(E.update(box_style=v),upd()),A))
            box.add(Toggle("Заливка",E.get('box_fill',False),tog(E,'box_fill'),A))
            box.add(Toggle("Обводка",E.get('box_outline',True),tog(E,'box_outline'),A))
            box.add(Slider("Длина углов",E.get('corner_len',0.28)*100,10,60,lambda v:(E.update(corner_len=v/100.0),upd()),A,"{:.0f}%"))
            elem=Card("Элементы",A); c1.addWidget(elem)
            elem.add(Toggle("Скелет",E['skeleton'],tog(E,'skeleton'),A))
            elem.add(Toggle("Свечение",E['glow'],tog(E,'glow'),A))
            elem.add(Toggle("Линии к врагам",E['snapline'],tog(E,'snapline'),A))
            elem.add(Toggle("Точка на голове",E['head_dot'],tog(E,'head_dot'),A))
            c1.addStretch()
            info=Card("Информация",A); c2.addWidget(info)
            info.add(Toggle("Ники",E['name'],tog(E,'name'),A))
            info.add(Toggle("Здоровье",E['hp'],tog(E,'hp'),A))
            info.add(Combo("Стиль HP",['bar','text','both'],E['hp_style'],lambda v:(E.update(hp_style=v),upd()),A))
            info.add(Combo("HP сторона",['left','right'],E.get('hp_side','left'),lambda v:(E.update(hp_side=v),upd()),A))
            info.add(Toggle("Дистанция",E['distance'],tog(E,'distance'),A))
            info.add(Toggle("Оружие",E.get('show_weapon',True),tog(E,'show_weapon'),A))
            info.add(Slider("Размер ника",E.get('name_scale',9),6,16,sld(E,'name_scale'),A,"{:.0f} pt"))
            hl=Card("Модель (highlight)",A); c2.addWidget(hl)
            hl.add(Toggle("Подсветка модели",E.get('highlight',True),tog(E,'highlight'),A))
            hl.add(Combo("Стиль",['both','outline','fill'],E.get('highlight_style','both'),lambda v:(E.update(highlight_style=v),upd()),A))
            hl.add(Toggle("Свечение",E.get('highlight_glow',True),tog(E,'highlight_glow'),A))
            hl.add(Slider("Толщина",E.get('highlight_thickness',1),1,4,sld(E,'highlight_thickness'),A,"{:.0f} px"))
            hl.add(Slider("Прозрачность заливки",E.get('highlight_fill_trans',50),0,100,sld(E,'highlight_fill_trans'),A,"{:.0f}%"))
            hl.add(Slider("Прозрачность обводки",E.get('highlight_outline_trans',0),0,100,sld(E,'highlight_outline_trans'),A,"{:.0f}%"))
            hl.add(ColorPick("Цвет подсветки",E.get('highlight_color',A),lambda c:(E.update(highlight_color=c),upd())))
            hl.add(Toggle("Коробка головы",E.get('head_box',True),tog(E,'head_box'),A))
            colors=Card("Цвета",A); c2.addWidget(colors)
            colors.add(ColorPick("Враги",E['enemy_color'],lambda c:(E.update(enemy_color=c),upd())))
            colors.add(ColorPick("Тиммейты",E['team_color'],lambda c:(E.update(team_color=c),upd())))
            colors.add(ColorPick("За стеной",E.get('blocked_color',[120,120,130]),lambda c:(E.update(blocked_color=c),upd())))
            c2.addStretch()
        elif self.page==3:
            fov=Card("FOV аим-ассиста",A); c1.addWidget(fov)
            fov.add(Toggle("Показывать FOV",M['show_fov'],tog(M,'show_fov'),A))
            fov.add(Slider("Радиус",M['fov'],20,800,sld(M,'fov'),A,"{:.0f} px"))
            fov.add(Combo("Стиль",['dashed','solid','corners','glow','double'],M.get('fov_style','dashed'),lambda v:(M.update(fov_style=v),upd()),A))
            fov.add(Slider("Толщина",M.get('fov_thickness',1),1,6,sld(M,'fov_thickness'),A,"{:.0f} px"))
            fov.add(Slider("Прозрачность",M.get('fov_alpha',70),10,100,sld(M,'fov_alpha'),A,"{:.0f}%"))
            fov.add(Toggle("Заливка",M.get('fov_fill',False),tog(M,'fov_fill'),A))
            fov.add(Toggle("Точка в центре",M.get('fov_dot',True),tog(M,'fov_dot'),A))
            fov.add(Toggle("Перекрестие",M.get('fov_cross',False),tog(M,'fov_cross'),A))
            fov.add(Toggle("Метки на круге",M.get('fov_ticks',True),tog(M,'fov_ticks'),A))
            fov.add(Toggle("Пульсация",M.get('fov_pulse',False),tog(M,'fov_pulse'),A))
            fov.add(ColorPick("Цвет FOV",M.get('fov_color',A),lambda c:(M.update(fov_color=c),upd())))
            c1.addStretch()
            link=Card("Связь с аимом",A); c2.addWidget(link)
            link.add(self._hint("Круг FOV — зона выбора цели. Радиус считается от центра экрана в пикселях. "
                                "Цвет и стиль влияют только на отрисовку, хитбокс цели не меняют."))
            scope=Card("Снайперка",A); c2.addWidget(scope)
            scope.add(Toggle("Снайперка: только с прицелом",T.get('scope_gate',True),tog(T,'scope_gate'),A))
            self.live_lbl=QLabel("—")
            self.live_lbl.setStyleSheet("color:#9A9AAE;font:9pt 'Consolas';background:transparent;padding:6px 2px 2px 2px;")
            scope.add(self.live_lbl)
            c2.addStretch()
        else:
            mac=Card("Макро маршрута",A); c1.addWidget(mac)
            for txt,key in [("Записать / остановить путь","NUM 8"),("Сохранить точку клика","NUM 7"),("Запустить / остановить","NUM 3")]:
                row=QWidget(); row.setFixedHeight(38)
                rl=QHBoxLayout(row); rl.setContentsMargins(8,0,8,0)
                a1=QLabel(txt); a1.setStyleSheet("color:#D0D0DA;font:10pt 'Segoe UI';background:transparent;")
                a2=QLabel(key); a2.setStyleSheet("color:#%02X%02X%02X;font:700 9pt 'Consolas';background:rgba(0,0,0,60);border-radius:5px;padding:3px 8px;"%tuple(A))
                rl.addWidget(a1); rl.addStretch(); rl.addWidget(a2); mac.add(row)
            binds=Card("Бинды",A); c1.addWidget(binds)
            for key,name in [('esp','ESP вкл/выкл'),('aim','Aim вкл/выкл'),('menu','Меню'),
                             ('macro_rec','Запись пути'),('macro_click','Точка клика'),
                             ('macro_run','Запуск макро'),('trigger','Trigger вкл/выкл'),
                             ('exit','Выход')]:
                binds.add(KeyBind(name,HK[key],lambda v,k=key:(HK.update({k:v}),upd()),A))
            c1.addStretch()
            ui=Card("Интерфейс",A); c2.addWidget(ui)
            ui.add(Toggle("Статус-панель",U['show_status'],tog(U,'show_status'),A))
            ui.add(Toggle("Счётчик FPS",U['show_fps'],tog(U,'show_fps'),A))
            ui.add(Toggle("Водяной знак",U['watermark'],tog(U,'watermark'),A))
            ui.add(Slider("Яркость экрана",U.get('brightness',0),0,80,sld(U,'brightness'),A,"{:.0f}%"))
            ui.add(Slider("Затемнение",U.get('dim',0),0,80,sld(U,'dim'),A,"{:.0f}%"))
            acc=Card("Акцентный цвет",A); c2.addWidget(acc)
            bar=QWidget(); bl=QHBoxLayout(bar); bl.setContentsMargins(2,2,2,2); bl.setSpacing(8)
            for name,rgb in [("Cyan",[0,210,255]),("Purple",[160,90,255]),("Green",[0,255,140]),("Orange",[255,140,40]),("Pink",[255,70,160])]:
                b=QPushButton(name); b.setFixedHeight(30); b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(f"QPushButton{{background:rgba({rgb[0]},{rgb[1]},{rgb[2]},35);color:rgb({rgb[0]},{rgb[1]},{rgb[2]});border:1px solid rgba({rgb[0]},{rgb[1]},{rgb[2]},90);border-radius:8px;font:700 8pt 'Segoe UI';}}QPushButton:hover{{background:rgba({rgb[0]},{rgb[1]},{rgb[2]},70);}}")
                b.clicked.connect(lambda _,c=rgb:self._recolor(c)); bl.addWidget(b)
            acc.add(bar)
            c2.addStretch()
        self.scroll.setWidget(pg)
    def _recolor(self,rgb):
        self.cfg['accent']=rgb; save_cfg(self.cfg); self._page(); self.update()
        self._refresh_nav()
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r=QRectF(1,1,self.width()-2,self.height()-2)
        path=QPainterPath(); path.addRoundedRect(r,18,18)
        g=QLinearGradient(r.topLeft(),r.bottomRight())
        g.setColorAt(0,QColor(26,26,34,242)); g.setColorAt(0.5,QColor(18,18,25,246)); g.setColorAt(1,QColor(12,12,18,250))
        p.fillPath(path,g)
        a=QColor(*self.cfg['accent']); a.setAlpha(24)
        gl=QRadialGradient(r.width()*0.15,0,r.width()*0.7)
        gl.setColorAt(0,a); gl.setColorAt(1,Qt.transparent); p.fillPath(path,gl)
        bp=QLinearGradient(r.topLeft(),r.bottomLeft())
        bp.setColorAt(0,QColor(255,255,255,55)); bp.setColorAt(0.5,QColor(255,255,255,14)); bp.setColorAt(1,QColor(255,255,255,30))
        p.setPen(QPen(QBrush(bp),1.4)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(r,18,18)
    def mousePressEvent(self,e):
        if e.y()<58: self._drag=e.globalPos()-self.frameGeometry().topLeft()
    def mouseMoveEvent(self,e):
        if self._drag and e.buttons()&Qt.LeftButton: self.move(e.globalPos()-self._drag)
    def mouseReleaseEvent(self,e): self._drag=None

class Macro:
    VK={'W':0x57,'A':0x41,'S':0x53,'D':0x44,'SPACE':0x20}
    def __init__(self,mem):
        self.mem=mem; self.path=[]; self.click=None
        self.recording=False; self.running=False; self.u=ctypes.windll.user32
        if os.path.exists(MACRO_FILE):
            try:
                with open(MACRO_FILE,encoding='utf-8') as f: d=json.load(f)
                self.path=d.get('path',[]); self.click=d.get('click')
            except Exception as e: self.log(f"load: {e}")
    def log(self,m): print(f"[{time.strftime('%H:%M:%S')}] [MACRO] {m}")
    def save(self):
        try:
            tmp=MACRO_FILE+'.tmp'
            with open(tmp,'w',encoding='utf-8') as f: json.dump({'path':self.path,'click':self.click},f)
            os.replace(tmp,MACRO_FILE)
        except Exception as e: self.log(f"save: {e}")
    def toggle_rec(self):
        self.recording=not self.recording
        if self.recording: self.path=[]; self.log("▶ запись")
        else: self.save(); self.log(f"⏹ {len(self.path)} точек")
    def save_click(self):
        pt=ctypes.wintypes.POINT(); self.u.GetCursorPos(ctypes.byref(pt))
        self.click=(pt.x,pt.y); self.save(); self.log(f"клик @{self.click}")
    def step(self,pos):
        if not self.recording or not pos: return
        if not self.path or math.dist(pos,self.path[-1])>1.5: self.path.append(list(pos))
    def up(self,k): self.u.keybd_event(self.VK[k],0,2,0)
    def down(self,k): self.u.keybd_event(self.VK[k],0,0,0)
    def release(self):
        for k in self.VK: self.up(k)
    def _game_foreground(self):
        hwnd=self.u.GetForegroundWindow(); pid=ctypes.c_ulong()
        self.u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        return pid.value==self.mem.pid
    def run(self,get_pos,get_yaw):
        if self.running: self.running=False; self.release(); self.log("стоп"); return
        if not self.path: self.log("путь пуст"); return
        self.running=True; self.log(f"🚀 {len(self.path)} точек")
        for i,tgt in enumerate(self.path):
            if not self.running: break
            last_d,stuck,t0=999.,0.,time.time()
            while self.running and time.time()-t0<12:
                if not self._game_foreground():
                    self.release(); self.running=False; self.log("стоп: фокус не Roblox"); break
                cur=get_pos(); yaw=get_yaw()
                if not cur or yaw is None: time.sleep(0.05); continue
                dx,dz=tgt[0]-cur[0],tgt[2]-cur[2]; d=math.hypot(dx,dz)
                if d<2.0: break
                rel=math.atan2(dx,dz)-yaw
                while rel>math.pi: rel-=2*math.pi
                while rel<-math.pi: rel+=2*math.pi
                deg=math.degrees(rel); self.release()
                k='W' if -45<=deg<=45 else 'A' if 45<deg<=135 else 'D' if -135<=deg<-45 else 'S'
                self.down(k)
                if abs(d-last_d)<0.3:
                    stuck+=0.05
                    if stuck>1.2: self.down('SPACE'); time.sleep(0.06); self.up('SPACE'); stuck=0
                else: stuck=0
                last_d=d; time.sleep(0.05)
        self.release()
        if self.running and self.click and self._game_foreground():
            time.sleep(0.2); self.u.SetCursorPos(*self.click); time.sleep(0.05)
            self.u.mouse_event(2,0,0,0,0); time.sleep(0.05); self.u.mouse_event(4,0,0,0,0)
            self.log("✅ клик")
        self.running=False

class Overlay(QMainWindow):
    def __init__(self,mem,cfg):
        super().__init__(); self.mem,self.cfg=mem,cfg
        self.ents=[]; self.cam=None; self.local_pos=None; self.yaw=0.
        self.running=True; self.fps=0; self._fc=0; self._ft=time.time()
        self.status="init"; self.rect=None; self._hwnd=None; self.ws=None
        self.vels={}; self.menu_open=False; self.entity_cache={}
        self.shield_memory={}; self.shield_attack={}
        self.local_weapon=None; self.local_scoped=False; self.local_fov=0.0; self.local_rig_depth=None
        self.win_hidden=False; self.menu_restore=False; self._last_reconnect=0.0
        self.map_parts=[]; self.map_grid=None; self.map_t=0.; self.char_set=set()
        self.npcs=[]; self.npc_models=[]; self.npc_scan_t=0.; self._npc_scanning=False
        self.blocked_map={}; self.wall_t=0.; self.data_lock=threading.RLock()
        self.read_ms=0.0; self._paint_at=0.0; self._hl_cache={}; self._frame_no=0; self._hl_time={}; self._fonts={}
        self.back_hist={}
        self.setWindowFlags(Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|Qt.WindowTransparentForInput|Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setGeometry(QApplication.desktop().geometry())
        self.u=ctypes.windll.user32
        self.menu=Menu(cfg,self); self.menu.move(80,80)
        self.macro=Macro(mem)
        self.read_thread=threading.Thread(target=self.read_loop,daemon=True)
        self.aim_thread=threading.Thread(target=self.aim_loop,daemon=True)
        self.trigger_thread=threading.Thread(target=self.trigger_loop,daemon=True)
        self.wall_thread=threading.Thread(target=self.wall_loop,daemon=True)
        self.read_thread.start(); self.aim_thread.start(); self.trigger_thread.start()
        self.wall_thread.start()
        self.t=QTimer(); self.t.timeout.connect(self.tick); self.t.start(10)

    def _find_hwnd(self):
        res=[]
        @ctypes.WINFUNCTYPE(ctypes.c_bool,ctypes.c_void_p,ctypes.c_void_p)
        def cb(hwnd,lp):
            pid=ctypes.c_ulong()
            self.u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if pid.value==self.mem.pid and self.u.IsWindowVisible(hwnd):
                r=ctypes.wintypes.RECT(); self.u.GetClientRect(hwnd,ctypes.byref(r))
                res.append((r.right*r.bottom,hwnd))
            return True
        self.u.EnumWindows(cb,0)
        if not res: return None
        res.sort(reverse=True)
        return res[0][1]

    def _rect(self):
        if not self._hwnd or not self.u.IsWindow(self._hwnd):
            self._hwnd=self._find_hwnd()
        if not self._hwnd: return None
        r=ctypes.wintypes.RECT(); self.u.GetClientRect(self._hwnd,ctypes.byref(r))
        pt=ctypes.wintypes.POINT(0,0); self.u.ClientToScreen(self._hwnd,ctypes.byref(pt))
        return (pt.x,pt.y,r.right,r.bottom)

    def _npc_scan(self,ws,exclude):
        try: self.npc_models=self.mem.find_npc_models(ws,exclude,60)
        except Exception as e: note_error('npc',e)
        finally: self._npc_scanning=False

    def _font(self,size,bold=False):
        key=(int(size),bool(bold)); f=self._fonts.get(key)
        if f is None:
            f=QFont("Segoe UI",int(size),QFont.Bold if bold else QFont.Normal)
            self._fonts[key]=f
        return f

    def _screen_body(self,d,cam,rw,rh,rx,ry,recompute=True):
        sb={}
        for bn,bp in d['bones'].items():
            s=w2s(bp,cam,rw,rh)
            if s: sb[bn]=(s[0]+rx,s[1]+ry)
        hl=[]; hb=[]; E=self.cfg['esp']
        if recompute and sb:
            ys=[v[1] for v in sb.values()]
            if ys and max(ys)-min(ys)<8.0: recompute=False
        if recompute and (E.get('highlight',False) or E.get('head_box',False)):
            for bn,box in (d.get('boxes') or {}).items():
                if bn=='HumanoidRootPart' or box.get('trans',0)>=0.9: continue
                poly=box_hull(box,cam,rw,rh)
                if len(poly)<3: continue
                poly=[(x+rx,y+ry) for x,y in poly]
                if E.get('highlight',False): hl.append(poly)
                if bn=='Head' and E.get('head_box',False): hb.append(poly)
        return sb,hl,hb

    def _hl_paths(self,polys,thickness):
        shape=QPainterPath()
        for poly in polys:
            if len(poly)<3: continue
            shape.moveTo(poly[0][0],poly[0][1])
            for px,py in poly[1:]: shape.lineTo(px,py)
            shape.closeSubpath()
        shape.setFillRule(Qt.WindingFill)
        simple=shape.simplified()
        t=max(1,int(thickness))
        stroke=QPainterPathStroker(); stroke.setWidth(t*2.0)
        outline=stroke.createStroke(simple)
        glow_s=QPainterPathStroker(); glow_s.setWidth(t*6.0)
        glow=glow_s.createStroke(simple)
        return simple,outline,glow

    def read_loop(self):
        n=0; last_ok=time.perf_counter(); last_dm=0
        def fail(message):
            nonlocal last_ok,last_dm
            self.status=message
            if time.perf_counter()-last_ok>1.0:
                with self.data_lock: self.ents=[]
            now=time.time()
            if not self.mem.alive() and now-self._last_reconnect>2.0:
                self._last_reconnect=now
                if self.mem.reconnect():
                    self._hwnd=None; last_dm=0; last_ok=time.perf_counter()
                    with self.data_lock:
                        self.ents=[]; self.map_parts=[]; self.map_grid=None; self.blocked_map={}
            time.sleep(0.1)
        while self.running:
            frame_t=time.perf_counter()
            self._frame_no+=1
            try:
                dm=self.mem.data_model()
                if not dm: fail("no DataModel"); continue
                if dm!=last_dm:
                    last_dm=dm; self.map_t=self.npc_scan_t=0
                    self.vels.clear(); self.map_parts=[]; self.map_grid=None; self.char_set=set()
                    self.npcs=[]; self.npc_models=[]; self.blocked_map={}
                ws=self.mem.workspace(dm)
                if not ws: fail("waiting Workspace"); continue
                cam=self.mem.camera(ws)
                if not cam: fail("no Camera"); continue
                ps=self.mem.players_service(dm)
                if not ps: fail("no Players"); continue
                local=self.mem.u64(ps+OFF['local_player'])
                if not self.mem.ok(local): fail("no LocalPlayer"); continue
                rect=self._rect()
                if rect: rx,ry,rw,rh=rect
                else: rx,ry,rw,rh=0,0,self.width(),self.height()
                if cam.get('fov') and rh>0 and rw>0: cam['scale']=(rh*0.5)/math.tan(cam['fov']*0.5)

                A=self.cfg['aim']; flt=A.get('target_filter','players')
                wall=A.get('wall_check',False) or self.cfg['trigger'].get('wall_check',False)
                local_pos=None
                local_team=self.mem.u64(local+OFF['player_team'])
                team_chars=self.mem.teammate_chars(local) if self.mem.team_tag_game(ws) else set()
                local_name=None
                player_list=self.mem.children(ps)
                if not player_list:
                    self.mem._children_cache.pop(ps,None)
                    player_list=self.mem.children(ps)
                player_targets=[]; char_set=set(); player_ptrs=set(); read_players={}
                esp_cfg=self.cfg['esp']; aim_cfg=self.cfg['aim']; trg_cfg=self.cfg['trigger']
                range_max=esp_cfg['max_dist']
                if aim_cfg.get('on'): range_max=max(range_max,aim_cfg.get('max_dist',500))
                if trg_cfg.get('on'): range_max=max(range_max,trg_cfg.get('max_dist',350))
                lod_range=range_max+60
                for p in player_list:
                    if self.mem.class_name(p)!="Player": continue
                    player_ptrs.add(p)
                    d=self.mem.player_data(p,local,local_team,cam['pos'],lod_range)
                    if not d: continue
                    if team_chars and not d['local']:
                        d['teammate']=d['char'] in team_chars
                    par=self.mem.u64(d['char']+0x60)
                    if (self.mem.inst_name(par) or '')=='_PVS_CulledCharacters':
                        d['stale']=True
                    char_set.add(d['char'])
                    if d['local']: local_pos=d['root']; local_name=d['name']
                    elif self.cfg['esp']['show_team'] or not d['teammate']:
                        player_targets.append(d); read_players[p]=d

                now_s=time.time(); npcs=self.npcs
                if flt!='players':
                    if now_s-self.npc_scan_t>10.0 and not self._npc_scanning:
                        self.npc_scan_t=now_s; self._npc_scanning=True
                        threading.Thread(target=self._npc_scan,args=(ws,set(char_set)),daemon=True).start()
                    npcs=self.mem.get_npcs(ws,char_set,24,self.npc_models,cam['pos'],lod_range)
                weapons=self.mem.weapon_map(ws)
                local_info=weapons.get((local_name or '').lower())
                self.local_weapon=local_info['weapon'] if local_info else None
                self.local_fov=math.degrees(cam['fov']) if cam.get('fov') else 0.0
                depth=self.mem.viewmodel_depth(local_info['model'],cam) if local_info else None
                self.local_rig_depth=depth
                self.local_scoped=(0.0<self.local_fov<SCOPE_FOV_MAX
                                   and depth is not None and depth<ADS_DEPTH_MAX)
                backs=self.mem.back_items(dm)
                hist=getattr(self,'back_hist',None)
                if hist is None: hist=self.back_hist={}
                for d in player_targets+npcs:
                    key=d['name'].lower(); info=weapons.get(key); back=backs.get(key) or []
                    back_names=[(b.get('weapon') or '').lower() for b in back]
                    held_kat=bool(info and info['katana'])
                    d['katana'],in_back=katana_state(hist,d['ptr'],held_kat,back_names,bool(info))
                    d['weapon']=info['weapon'] if info else None
                    d['back_items']=[b['weapon'] for b in back]
                    d['katana_back']=in_back
                    d['shield']=bool((info and info['shield']) or any(b['shield'] for b in back))
                shield_now=time.perf_counter()
                for d in player_targets+npcs:
                    ptr=d['ptr']; info=weapons.get(d['name'].lower())
                    back=backs.get(d['name'].lower()) or []
                    back_shield=next((b for b in back if b['shield']),None)
                    boxes=[]; state=None
                    if info and info['shield']:
                        boxes=self.mem.shield_geometry(info['model']); state='held'
                        if boxes:
                            alignment=dot(boxes[0]['normal'],d['forward'])
                            if alignment>-0.65: self.shield_attack[ptr]=shield_now+0.45
                            if shield_now<self.shield_attack.get(ptr,0): state='attack'
                        self.shield_memory[ptr]=(d['char'],shield_now)
                    elif back_shield:
                        boxes=[virtual_back_shield(d)]
                        state='back'; self.shield_memory[ptr]=(d['char'],shield_now)
                    if not state:
                        history=self.shield_memory.get(ptr)
                        if history and history[0]==d['char'] and shield_now-history[1]<5.0:
                            state='back'; boxes=[virtual_back_shield(d)]
                        elif history:
                            self.shield_memory.pop(ptr,None)
                    d['shield_state']=state; d['shield_boxes']=boxes; d['shield']=bool(state)
                if player_list:
                    keep={d['ptr'] for d in player_targets+npcs}
                    self.shield_memory={ptr:value for ptr,value in self.shield_memory.items() if ptr in keep}
                    self.shield_attack={ptr:value for ptr,value in self.shield_attack.items() if ptr in keep}
                    if len(self._hl_cache)>256:
                        self._hl_cache={ptr:value for ptr,value in self._hl_cache.items() if ptr in keep}
                    if len(self._hl_time)>256:
                        self._hl_time={ptr:value for ptr,value in self._hl_time.items() if ptr in keep}
                    if len(self.back_hist)>256:
                        self.back_hist={ptr:v for ptr,v in self.back_hist.items() if ptr in keep}
                cache_now=time.perf_counter()
                for ptr,d in read_players.items(): self.entity_cache[ptr]=(cache_now,d)
                if player_list:
                    self.entity_cache={ptr:value for ptr,value in self.entity_cache.items() if ptr in player_ptrs}

                targets=[]
                hl_now=time.perf_counter(); hl_deadline=hl_now+0.0035
                if flt in ('players','both'): targets+=player_targets
                if flt in ('npc','both'): targets+=npcs
                targets=[d for d in targets if not d.get('dead',False) and (d.get('is_npc') or d['hp']>0)]
                blocked_map=self.blocked_map

                out=[]; now_t=time.perf_counter(); seen=set()
                for d in targets:
                    if d.get('dead',False) or d.get('lod'): continue
                    dist=math.dist(d['root'],cam['pos'])
                    if dist>range_max: continue
                    d['dist']=dist; d['blocked']=blocked_map.get(d['ptr'],False) if wall else False
                    ptr=d['ptr']; seen.add(ptr); prev=self.vels.get(ptr)
                    if prev is None:
                        self.vels[ptr]={'p':d['root'],'t':now_t,'v':None,'a':None}
                        vel=(0.,0.,0.); acc=(0.,0.,0.)
                    else:
                        dtv=now_t-prev['t']
                        if dtv>0.25:
                            self.vels[ptr]={'p':d['root'],'t':now_t,'v':None,'a':None}
                            vel=(0.,0.,0.); acc=(0.,0.,0.)
                        elif dtv>1e-4:
                            inst_v=((d['root'][0]-prev['p'][0])/dtv,
                                    (d['root'][1]-prev['p'][1])/dtv,
                                    (d['root'][2]-prev['p'][2])/dtv)
                            pv=prev.get('v')
                            if pv is None: vel=inst_v; acc=(0.,0.,0.)
                            else:
                                vel=(pv[0]*0.60+inst_v[0]*0.40,
                                     pv[1]*0.60+inst_v[1]*0.40,
                                     pv[2]*0.60+inst_v[2]*0.40)
                                pa=prev.get('a') or (0.,0.,0.)
                                inst_a=((vel[0]-pv[0])/dtv,(vel[1]-pv[1])/dtv,(vel[2]-pv[2])/dtv)
                                acc=(pa[0]*0.65+inst_a[0]*0.35,
                                     pa[1]*0.65+inst_a[1]*0.35,
                                     pa[2]*0.65+inst_a[2]*0.35)
                            sp=math.sqrt(vel[0]**2+vel[1]**2+vel[2]**2)
                            if sp>300.0:
                                sc=300.0/sp; vel=(vel[0]*sc,vel[1]*sc,vel[2]*sc)
                            am=math.sqrt(acc[0]**2+acc[1]**2+acc[2]**2)
                            if am>1200.0:
                                sc=1200.0/am; acc=(acc[0]*sc,acc[1]*sc,acc[2]*sc)
                            self.vels[ptr]={'p':d['root'],'t':now_t,'v':vel,'a':acc}
                        else:
                            vel=prev.get('v') or (0.,0.,0.); acc=prev.get('a') or (0.,0.,0.)
                            self.vels[ptr]={'p':d['root'],'t':now_t,'v':vel,'a':acc}
                    d['vel']=vel; d['acc']=acc
                    E=self.cfg['esp']
                    want=E.get('highlight',False) or E.get('head_box',False)
                    ttl=0.02+0.12*min(1.0,dist/max(1.0,range_max))
                    recompute=(want and time.perf_counter()<hl_deadline
                               and (hl_now-self._hl_time.get(ptr,0.0))>ttl)
                    if recompute: self._hl_time[ptr]=hl_now
                    sb,hl,hb=self._screen_body(d,cam,rw,rh,rx,ry,recompute)
                    if sb:
                        d['sb']=sb
                        if recompute:
                            paths=self._hl_paths(hl,int(E.get('highlight_thickness',1))) if hl else None
                            self._hl_cache[ptr]=(paths,hb)
                        cached=self._hl_cache.get(ptr)
                        if cached:
                            if cached[0] and E.get('highlight',False): d['hl_path']=cached[0]
                            if cached[1] and E.get('head_box',False): d['hb']=cached[1]
                        out.append(d)

                ghost_ptrs=player_ptrs if player_list else set(self.entity_cache)
                for ptr in ghost_ptrs:
                    if ptr in seen: continue
                    cached_entity=self.entity_cache.get(ptr)
                    if not cached_entity or now_t-cached_entity[0]>0.8: continue
                    ghost=dict(cached_entity[1])
                    if ghost.get('dead',False): continue
                    dist=math.dist(ghost['root'],cam['pos'])
                    if dist>self.cfg['esp']['max_dist']: continue
                    ghost['dist']=dist; ghost['blocked']=blocked_map.get(ptr,False) if wall else False
                    ghost['stale']=True
                    ghost.pop('hl_path',None); ghost.pop('hb',None)
                    sb,hl,hb=self._screen_body(ghost,cam,rw,rh,rx,ry,False)
                    if sb:
                        ghost['sb']=sb
                        cached=self._hl_cache.get(ptr)
                        if cached:
                            if cached[0] and self.cfg['esp'].get('highlight',False): ghost['hl_path']=cached[0]
                            if cached[1] and self.cfg['esp'].get('head_box',False): ghost['hb']=cached[1]
                        out.append(ghost)

                if len(self.vels)>256:
                    self.vels={k:v for k,v in self.vels.items() if k in seen and now_t-v['t']<2.0}
                with self.data_lock:
                    self.ws=ws; self.cam=cam; self.yaw=math.atan2(cam['look'][0],cam['look'][2])
                    self.rect=(rx,ry,rw,rh); self.local_pos=local_pos; self.ents=out
                    self.char_set=char_set; self.npcs=npcs
                self.status="ok"; last_ok=time.perf_counter()
                if local_pos: self.macro.step(local_pos)
                if n%400==0:
                    print(f"[+] целей: {len(out)} | {A.get('game_mode','Custom')} | "
                          f"sens={A.get('sens_mult',1.0):.2f} | фильтр={flt} | map={len(self.map_parts)}")
                n+=1
            except Exception as e:
                note_error('read',e); fail(f"err: {e}")
            read_elapsed=time.perf_counter()-frame_t
            self.read_ms=self.read_ms*0.9+read_elapsed*0.1
            time.sleep(0)

    def wall_loop(self):
        built_at=0.0; last_ws=0
        while self.running:
            try:
                A=self.cfg['aim']; T=self.cfg['trigger']
                need=A.get('wall_check',False) or T.get('wall_check',False)
                if not need:
                    with self.data_lock:
                        if self.map_parts or self.map_grid is not None or self.blocked_map:
                            self.map_parts=[]; self.map_grid=None; self.blocked_map={}
                    time.sleep(0.25); continue
                with self.data_lock:
                    ws=self.ws; cam=self.cam; excludes=set(self.char_set)|set(self.npc_models)|set(self.mem._skeleton)
                    ents=list(self.ents); grid=self.map_grid; origin=getattr(self,'_wall_origin',None)
                if not ws or not cam:
                    time.sleep(0.1); continue
                now=time.perf_counter(); interval=15.0
                moved=origin is None or math.dist(cam['pos'],origin)>400.0
                if grid is None or ws!=last_ws or moved or now-built_at>interval:
                    parts=self.mem.get_map_parts(ws,excludes,3000,cam['pos'])
                    grid=PartGrid(parts); built_at=time.perf_counter(); last_ws=ws
                    with self.data_lock:
                        self.map_parts=parts; self.map_grid=grid; self._wall_origin=cam['pos']
                blocked={}
                for entity in ents:
                    points=[]
                    for name in ('Head','UpperTorso','Torso','HumanoidRootPart'):
                        point=entity['bones'].get(name)
                        if point is not None and point not in points: points.append(point)
                    if not points: points=[entity['root']]
                    blocked[entity['ptr']]=all(grid.ray_blocked(cam['pos'],point) for point in points)
                with self.data_lock: self.blocked_map=blocked
                time.sleep(0.10)
            except Exception:
                time.sleep(0.20)

    def aim_loop(self):
        last=time.perf_counter(); accx=accy=0.0; sticky=None
        while self.running:
            t0=time.perf_counter(); dt=max(1e-4,t0-last); last=t0
            try:
                A=self.cfg['aim']
                with self.data_lock: ents=self.ents; rect=self.rect; ws=self.ws; grid=self.map_grid
                if (not A['on'] or not ents or not rect or not ws or not self._game_foreground()
                        or not self._cursor_in_game(rect) or self.menu_open):
                    accx=accy=0.0; sticky=None; time.sleep(0.02); continue
                cam=self.mem.camera(ws)
                cam_key=(round(cam['look'][0],4),round(cam['look'][1],4),round(cam['look'][2],4),
                         round(cam['pos'][0],2),round(cam['pos'][1],2),round(cam['pos'][2],2)) if cam else None
                rx,ry,rw,rh=rect; cx,cy=rx+rw/2,ry+rh/2
                sc_now=(rh*0.5)/math.tan(cam['fov']*0.5) if cam and rh>0 and cam.get('fov') else 0.0
                p=max(0.02,min(0.95,A.get('strength',0.30)))
                sens=max(0.1,min(100.0,float(A.get('sens_mult',1.0) or 1.0)))
                max_px=max(4.0,A.get('max_speed',80))
                limit_on=A.get('max_px_on',True)
                predict_on=A.get('predict',False)
                max_ms=max(0.0,min(1000.0,A.get('predict_ms',250.0))) if predict_on else 0.0
                bone_mode=A.get('bone','Auto')
                wall_check=A.get('wall_check',False)
                inv_check=A.get('invisible_check',False)
                cand_list=[]
                skip_katana=A.get('skip_katana',True)
                skip_shield=A.get('skip_shield',True)
                for e in ents:
                    if e.get('stale',False) or e.get('dead',False): continue
                    if not e.get('is_npc',False) and e.get('hp',0)<=0: continue
                    if e['dist']>A['max_dist']: continue
                    if A.get('team_check',True) and e.get('teammate',False): continue
                    if skip_katana and e.get('katana',False): continue
                    if inv_check and e.get('vis_count',0)<2: continue
                    sb=e.get('sb') or {}
                    if not sb: continue
                    b=choose_bone(e,bone_mode)
                    if not b: continue
                    best=None
                    head_sb=sb.get('Head')
                    if head_sb:
                        dd=math.hypot(head_sb[0]-cx,head_sb[1]-cy)
                        if dd<=A['fov']: best=(dd,head_sb[0],head_sb[1],'Head')
                    if best is None:
                        for bn in dict.fromkeys((b,'UpperTorso','Torso','HumanoidRootPart')):
                            sbp=sb.get(bn)
                            if not sbp: continue
                            tx0,ty0=sbp[0],sbp[1]
                            dd=math.hypot(tx0-cx,ty0-cy)
                            if dd>A['fov']: continue
                            if best is None or dd<best[0]: best=(dd,tx0,ty0,bn)
                    if not best: continue
                    dd,tx,ty,hit_bone=best
                    if predict_on and cam:
                        pos=e['bones'].get(hit_bone)
                        if pos:
                            vel=e.get('vel',(0.,0.,0.)); accv=e.get('acc',(0.,0.,0.))
                            speed=math.sqrt(vel[0]**2+vel[1]**2+vel[2]**2)
                            accm=math.sqrt(accv[0]**2+accv[1]**2+accv[2]**2)
                            Tp=0.0
                            if max_ms>0.0 and speed>1.0:
                                stab=speed/(speed+accm*0.12+1e-3)
                                ramp=min(1.0,speed/25.0)
                                df=max(0.35,1.0-e['dist']/1200.0)
                                dyn=max(0.0,min(max_ms,max_ms*stab*ramp*df)); Tp=dyn/1000.0
                            if Tp>0.0:
                                ax=accv[0]*0.5; ay=accv[1]*0.5; az=accv[2]*0.5
                                pos=(pos[0]+vel[0]*Tp+0.5*ax*Tp*Tp,
                                     pos[1]+vel[1]*Tp+0.5*ay*Tp*Tp,
                                     pos[2]+vel[2]*Tp+0.5*az*Tp*Tp)
                                s=w2s(pos,cam,rw,rh)
                                if s: tx,ty=s[0]+rx,s[1]+ry
                    point=e['bones'].get(hit_bone) or e.get('root')
                    if wall_check and (cam is None or grid is None or grid.ray_blocked(cam['pos'],point)):
                        continue
                    if skip_shield and (cam is None or shield_protects(e,cam,point)):
                        continue
                    dd2=math.hypot(tx-cx,ty-cy)
                    if dd2<=A['fov']: cand_list.append((dd2,e['ptr'],tx,ty,e))

                if skip_katana and cand_list:
                    fresh=weapon_map_fresh(self.mem,ws)
                    def holds_kat(ent):
                        info=fresh.get((ent.get('name') or '').lower())
                        return bool(info and info['katana'])
                    cand_list=[c for c in cand_list if not holds_kat(c[4])]

                if cand_list:
                    cand_list.sort(key=lambda c:c[0]); pick=None
                    if sticky is not None:
                        for c in cand_list:
                            if c[1]==sticky: pick=c; break
                    if pick is None: pick=cand_list[0]
                    elif cand_list[0][1]!=sticky and cand_list[0][0]<pick[0]*0.85: pick=cand_list[0]
                    bd,sticky,tx,ty,pe=pick
                    now_m=time.perf_counter()
                    due=now_m-getattr(self,'_aim_send',0.0)>=0.05
                    moved=cam is not None and cam_key!=getattr(self,'_aim_sent_key',None)
                    do_send=due or moved
                    if do_send:
                        self._aim_send=now_m
                        sdt=min(0.05,max(0.0005,now_m-getattr(self,'_aim_last',now_m-0.001)))
                        self._aim_last=now_m
                        slimit=max(0.4,(max_px if limit_on else 120.0)*60.0*sdt)
                        ppm=(0.001156*sc_now)/max(0.1,sens) if sc_now else 0.8
                        peff=min(0.9,p)
                        ex=tx-cx; ey=ty-cy
                        step_x=(ex/ppm)*peff
                        step_y=(ey/ppm)*peff
                        mag=math.sqrt(step_x*step_x+step_y*step_y)
                        err=math.sqrt(ex*ex+ey*ey)
                        cap=min(slimit,max(1.0,err*0.40),max(1.0,0.075*min(rw,rh)))
                        if mag>cap:
                            sc=cap/mag; step_x*=sc; step_y*=sc
                        accx+=step_x; accy+=step_y
                        mx=int(accx); my=int(accy); accx-=mx; accy-=my
                        if mx or my:
                            if A.get('absolute_mouse',True):
                                pt=ctypes.wintypes.POINT()
                                if self.u.GetCursorPos(ctypes.byref(pt)):
                                    self.u.SetCursorPos(pt.x+mx,pt.y+my)
                            else:
                                self.u.mouse_event(1,mx,my,0,0)
                        self._aim_sent_key=cam_key
                    if bd<1.0: accx=accy=0.0
                else: sticky=None; accx=accy=0.0
            except Exception as e: note_error('aim',e)
            time.sleep(0)

    def _game_foreground(self):
        hwnd=self.u.GetForegroundWindow()
        pid=ctypes.c_ulong()
        self.u.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        return pid.value==self.mem.pid

    def _cursor_in_game(self,rect):
        if not rect: return False
        point=ctypes.wintypes.POINT()
        if not self.u.GetCursorPos(ctypes.byref(point)): return False
        rx,ry,rw,rh=rect
        return rx<=point.x<rx+rw and ry<=point.y<ry+rh

    def trigger_loop(self):
        while self.running:
            try:
                T=self.cfg['trigger']
                if not T.get('on',False):
                    time.sleep(0.02); continue
                with self.data_lock: ents=self.ents; ws=self.ws; grid=self.map_grid; rect=self.rect
                if (not ents or not ws or self.menu_open or not self._game_foreground()
                        or not self._cursor_in_game(rect)):
                    time.sleep(0.01); continue
                cam=self.mem.camera(ws)
                if not cam:
                    time.sleep(0.005); continue
                if self.u.GetAsyncKeyState(0x01)&0x8000:
                    time.sleep(0.01); continue
                if T.get('wall_check',True) and grid is None:
                    time.sleep(0.01); continue
                if (T.get('scope_gate',True) and self.local_weapon
                        and 'sniper' in self.local_weapon.lower() and not self.local_scoped):
                    time.sleep(0); continue
                bone_radius={'Head':0.55,'UpperTorso':0.85,'Torso':0.90,'HumanoidRootPart':1.0,'LowerTorso':0.7}
                bone_mode=T.get('bone','Auto')
                bones_try=('Head','UpperTorso','Torso','HumanoidRootPart') if bone_mode=='Auto' else (bone_mode,)
                candidates=[]
                for e in ents:
                    if e.get('stale',False) or e.get('dead',False) or e.get('teammate',False): continue
                    if not e.get('is_npc',False) and e['hp']<=0: continue
                    if e['dist']>T.get('max_dist',350.0): continue
                    if T.get('skip_katana',True) and e.get('katana',False): continue
                    hit=None; hit_bone=None
                    for bn in bones_try:
                        point=e.get('bones',{}).get(bn)
                        box=e.get('boxes',{}).get(bn)
                        obb=box_obb(box) if box else (self.mem.bone_obb(e['char'],bn) if e.get('char') else None)
                        if obb:
                            t=ray_obb(cam['pos'][0],cam['pos'][1],cam['pos'][2],cam['look'][0],cam['look'][1],cam['look'][2],obb)
                            if t is not None and t>0.3:
                                hit=obb['pos']; hit_bone=bn; break
                        elif point and ray_hits_bone(cam,point,bone_radius.get(bn,0.7)):
                            hit=point; hit_bone=bn; break
                    if not hit: continue
                    world=hit
                    if T.get('wall_check',True) and grid.ray_blocked(cam['pos'],world): continue
                    if T.get('skip_shield',True) and shield_protects(e,cam,world): continue
                    candidates.append((e,world))
                if candidates and T.get('skip_katana',True):
                    fresh=weapon_map_fresh(self.mem,ws)
                    candidates=[(e,w) for e,w in candidates
                                if not ((fresh.get((e.get('name') or '').lower()) or {}).get('katana'))]
                if (candidates and self._game_foreground() and self._cursor_in_game(rect)):
                    self.u.mouse_event(2,0,0,0,0)
                    time.sleep(T.get('hold_ms',1)/1000.0)
                    self.u.mouse_event(4,0,0,0,0)
                time.sleep(0)
            except Exception as e:
                note_error('trigger',e)
                time.sleep(0.01)

    def _quit(self):
        if getattr(self,'_exit_started',False): return
        self._exit_started=True
        self.running=False
        try: self.macro.release()
        except Exception: pass
        for vk in (0x41,0x44,0x20): self.u.keybd_event(vk,0,2,0)
        self.u.mouse_event(4,0,0,0,0)
        QApplication.quit()

    def _toggle_menu(self):
        if self.menu.isVisible():
            self.menu.hide(); self.menu_open=False
        else:
            self.win_hidden=False
            self.setAttribute(Qt.WA_ShowWithoutActivating); self.show()
            self.menu._page(); self.menu.show(); self.menu.raise_(); self.menu.activateWindow()
            self.menu_open=True

    def tick(self):
        try: self._tick()
        except Exception as e: note_error('tick',e)

    def _tick(self):
        hk=self.cfg['hotkeys']
        self.menu_open=self.menu.isVisible()
        for vk,act in ((hk['exit'],'exit'),(hk['menu'],'menu')):
            down=bool(self.u.GetAsyncKeyState(vk)&0x8000)
            prev=getattr(self,'_k'+act,False)
            if down and not prev:
                if act=='exit':
                    self._quit(); return
                self._toggle_menu()
            setattr(self,'_k'+act,down)
        foreground=self.u.GetForegroundWindow(); fg_pid=ctypes.c_ulong()
        self.u.GetWindowThreadProcessId(foreground,ctypes.byref(fg_pid))
        app_focus=fg_pid.value==self.mem.pid or (fg_pid.value==os.getpid() and self.menu.isVisible())
        if not app_focus:
            if not self.win_hidden:
                self.win_hidden=True; self.menu_restore=self.menu.isVisible()
                self.menu.hide(); self.hide()
            return
        if self.win_hidden:
            self.win_hidden=False
            self.setAttribute(Qt.WA_ShowWithoutActivating); self.show()
            if self.menu_restore:
                self.menu.show(); self.menu.raise_(); self.menu.activateWindow(); self.menu_open=True
            self.menu_restore=False
        keys={hk['esp']:'esp',hk['aim']:'aim',
              hk['macro_click']:'mclick',hk['macro_rec']:'mrec',
              hk['macro_run']:'mrun',hk.get('trigger',0x64):'trigger'}
        for vk,act in keys.items():
            d=bool(self.u.GetAsyncKeyState(vk)&0x8000)
            prev=getattr(self,'_k'+act,False)
            if d and not prev:
                if act=='esp':
                    self.cfg['esp']['on']=not self.cfg['esp']['on']; save_cfg(self.cfg)
                    if self.menu.isVisible(): self.menu._page()
                elif act=='aim':
                    self.cfg['aim']['on']=not self.cfg['aim']['on']; save_cfg(self.cfg)
                    if self.menu.isVisible(): self.menu._page()
                elif act=='trigger':
                    self.cfg['trigger']['on']=not self.cfg['trigger']['on']; save_cfg(self.cfg)
                    if self.menu.isVisible(): self.menu._page()
                elif act=='mclick': self.macro.save_click()
                elif act=='mrec': self.macro.toggle_rec()
                elif act=='mrun':
                    threading.Thread(target=self.macro.run,args=(lambda:self.local_pos,lambda:self.yaw),daemon=True).start()
            setattr(self,'_k'+act,d)
        self._fc+=1
        if time.time()-self._ft>=1.0: self.fps=self._fc; self._fc=0; self._ft=time.time()
        now_p=time.perf_counter()
        if now_p>=self._paint_at: self.update(); self._paint_at=now_p+0.014

    def closeEvent(self,event):
        self.running=False
        try: self.macro.release()
        except Exception: pass
        for vk in (0x41,0x44,0x20): self.u.keybd_event(vk,0,2,0)
        self.u.mouse_event(4,0,0,0,0)
        self.t.stop(); event.accept()

    def paintEvent(self,ev):
        try: self._paint(ev)
        except Exception as e: note_error('paint',e)

    def _paint(self,ev):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        U0=self.cfg['ui']
        br=int(max(0,min(80,U0.get('brightness',0)))*2.0)
        dm=int(max(0,min(80,U0.get('dim',0)))*2.0)
        if br: p.fillRect(self.rect(),QColor(255,255,255,br))
        if dm: p.fillRect(self.rect(),QColor(0,0,0,dm))
        with self.data_lock: rect=self.rect; ents=self.ents
        if rect: rx,ry,rw,rh=rect
        else: rx,ry,rw,rh=0,0,self.width(),self.height()
        cx,cy=rx+rw/2,ry+rh/2
        E,A,U=self.cfg['esp'],self.cfg['aim'],self.cfg['ui']
        acc=QColor(*self.cfg['accent'])
        if A['on'] and A.get('show_fov',True):
            fc=QColor(*A.get('fov_color',self.cfg['accent']))
            base_alpha=int(A.get('fov_alpha',70))
            if A.get('fov_pulse',False):
                base_alpha=max(15,min(255,int(base_alpha+math.sin(time.time()*4.5)*28)))
            fc.setAlpha(base_alpha)
            r=A['fov']; style=A.get('fov_style','dashed'); th=max(1,int(A.get('fov_thickness',1)))
            if A.get('fov_fill',False):
                p.setPen(Qt.NoPen); p.setBrush(QColor(fc.red(),fc.green(),fc.blue(),14))
                p.drawEllipse(QPointF(cx,cy),r,r)
            p.setBrush(Qt.NoBrush)
            if style=='glow':
                for k in (3,2,1):
                    gc=QColor(fc); gc.setAlpha(max(8,base_alpha//(k+2)))
                    p.setPen(QPen(gc,th+k*3)); p.drawEllipse(QPointF(cx,cy),r,r)
                p.setPen(QPen(fc,th)); p.drawEllipse(QPointF(cx,cy),r,r)
            elif style=='double':
                p.setPen(QPen(fc,th)); p.drawEllipse(QPointF(cx,cy),r,r)
                p.drawEllipse(QPointF(cx,cy),r*0.55,r*0.55)
            elif style=='corners':
                p.setPen(QPen(fc,th,Qt.SolidLine))
                for ang in (45,135,225,315):
                    p.drawArc(QRectF(cx-r,cy-r,2*r,2*r),int((ang-14)*16),int(28*16))
            else:
                p.setPen(QPen(fc,th,Qt.DashLine if style=='dashed' else Qt.SolidLine))
                p.drawEllipse(QPointF(cx,cy),r,r)
            if A.get('fov_ticks',True):
                p.setPen(QPen(fc,max(1,th)))
                for dx,dy in ((0,-1),(0,1),(-1,0),(1,0)):
                    p.drawLine(QPointF(cx+dx*r,cy+dy*r),QPointF(cx+dx*(r-6),cy+dy*(r-6)))
            if A.get('fov_cross',False):
                cc=QColor(fc); cc.setAlpha(120); p.setPen(QPen(cc,max(1,th)))
                p.drawLine(QPointF(cx-8,cy),QPointF(cx+8,cy))
                p.drawLine(QPointF(cx,cy-8),QPointF(cx,cy+8))
            if A.get('fov_dot',True):
                p.setPen(Qt.NoPen); dc=QColor(fc); dc.setAlpha(220); p.setBrush(dc)
                p.drawEllipse(QPointF(cx,cy),2.2,2.2)
        if (self.cfg['trigger'].get('on',False) and self.local_weapon
                and 'sniper' in self.local_weapon.lower() and not self.local_scoped):
            msg="TRIGGER BLOCKED: SCOPE OFF"
            p.setFont(QFont("Segoe UI",9,QFont.Bold)); p.setPen(QColor(255,90,90))
            fm=p.fontMetrics(); tw=fm.horizontalAdvance(msg)
            p.drawText(QPointF(cx-tw/2,cy+58),msg)
        if E['on']:
            for e in ents:
                if e.get('dist',0.0)>E['max_dist']: continue
                sb=e['sb']; head=sb.get('Head')
                if not sb: continue
                col=QColor(*E['team_color'] if e.get('teammate',False) else E['enemy_color']); th=E['thickness']
                if e.get('is_npc',False): col=QColor(255,160,40)
                if e.get('blocked',False): col=QColor(*E.get('blocked_color',[120,120,130]))
                if e.get('stale',False): col=QColor(140,140,155)
                if E.get('grad_dist',False):
                    t=max(0.0,min(1.0,e.get('dist',0.0)/max(1.0,E['max_dist'])))
                    col=QColor(int(255*t),int(230*(1-t)+50),70)
                xs=[v[0] for v in sb.values()]; ys=[v[1] for v in sb.values()]
                min_x,max_x,min_y,max_y=min(xs),max(xs),min(ys),max(ys)
                cw=max_x-min_x; ch=max_y-min_y
                if cw<ch*0.4:
                    cx0=(min_x+max_x)/2; min_x=cx0-ch*0.2; max_x=cx0+ch*0.2
                bw=max_x-min_x; bh=max_y-min_y
                px=max(6.0,bw*0.10); pt_=max(6.0,bh*0.08); pb=max(6.0,bh*0.05)
                bx=min_x-px; by=min_y-pt_; bw=bw+px*2; bh=bh+pt_+pb
                torso=sb.get('UpperTorso') or sb.get('Torso') or sb.get('HumanoidRootPart')
                if E.get('highlight',False) and e.get('hl_path'):
                    shape,outline,glow=e['hl_path']
                    hc=QColor(*E.get('highlight_color',E['enemy_color']))
                    if e.get('teammate',False): hc=QColor(*E['team_color'])
                    if e.get('is_npc',False): hc=QColor(255,160,40)
                    if e.get('blocked',False): hc=QColor(*E.get('blocked_color',[120,120,130]))
                    if e.get('stale',False): hc=QColor(140,140,155)
                    hs=E.get('highlight_style','both')
                    if E.get('highlight_glow',True) and glow is not None:
                        gc=QColor(hc); gc.setAlpha(38)
                        p.setPen(Qt.NoPen); p.setBrush(gc); p.drawPath(glow)
                    if hs in ('both','outline'):
                        oc=QColor(hc); oc.setAlpha(int(255*(1-E.get('highlight_outline_trans',0)/100.0)))
                        p.setPen(Qt.NoPen); p.setBrush(oc); p.drawPath(outline)
                    if hs in ('both','fill'):
                        fc=QColor(hc); fc.setAlpha(int(255*(1-E.get('highlight_fill_trans',50)/100.0)))
                        p.setPen(Qt.NoPen); p.setBrush(fc); p.drawPath(shape)
                    p.setBrush(Qt.NoBrush)
                if E.get('head_box',False) and e.get('hb'):
                    hc=QColor(col)
                    for poly in e['hb']:
                        if len(poly)<3: continue
                        path=QPainterPath(); path.moveTo(poly[0][0],poly[0][1])
                        for pt_ in poly[1:]: path.lineTo(pt_[0],pt_[1])
                        path.closeSubpath()
                        g=QColor(hc); g.setAlpha(50); p.setPen(QPen(g,th+3)); p.setBrush(Qt.NoBrush); p.drawPath(path)
                        p.setPen(QPen(hc,th+1)); p.setBrush(Qt.NoBrush); p.drawPath(path)
                if E['snapline'] and torso:
                    c=QColor(col); c.setAlpha(70); p.setPen(QPen(c,1))
                    p.drawLine(QPointF(cx,ry+rh),QPointF(*torso))
                if E['skeleton']:
                    links=SKEL_R15 if 'UpperTorso' in sb else SKEL_R6
                    if E['glow']:
                        c=QColor(acc); c.setAlpha(45); p.setPen(QPen(c,th+4))
                        for a,b in links:
                            if a in sb and b in sb: p.drawLine(QPointF(*sb[a]),QPointF(*sb[b]))
                    p.setPen(QPen(QColor(acc.red(),acc.green(),acc.blue(),225),th))
                    for a,b in links:
                        if a in sb and b in sb: p.drawLine(QPointF(*sb[a]),QPointF(*sb[b]))
                if E['box']:
                    if E['glow']:
                        c=QColor(col); c.setAlpha(40); p.setPen(QPen(c,th+4)); p.setBrush(Qt.NoBrush)
                        p.drawRect(QRectF(bx,by,bw,bh))
                    if E.get('box_fill',False):
                        bf=QColor(col); bf.setAlpha(30); p.setPen(Qt.NoPen); p.setBrush(bf)
                        p.drawRect(QRectF(bx,by,bw,bh))
                    if E.get('box_outline',True):
                        p.setPen(QPen(col,th)); p.setBrush(Qt.NoBrush)
                        st=E['box_style']
                        if st=='full': p.drawRect(QRectF(bx,by,bw,bh))
                        elif st=='corners':
                            cl=min(bw,bh)*E.get('corner_len',0.28)
                            for (px_,py_,sx_,sy_) in [(bx,by,1,1),(bx+bw,by,-1,1),(bx,by+bh,1,-1),(bx+bw,by+bh,-1,-1)]:
                                p.drawLine(QPointF(px_,py_),QPointF(px_+cl*sx_,py_))
                                p.drawLine(QPointF(px_,py_),QPointF(px_,py_+cl*sy_))
                        else: p.drawRect(QRectF(bx,by,bw,bh))
                if E['hp']:
                    ratio=max(0.,min(1.,e['hp']/max(1.,e['maxhp'])))
                    hc=QColor(int(255*(1-ratio)),int(220*ratio),60)
                    if E['hp_style'] in ('bar','both'):
                        hx=bx-7 if E.get('hp_side','left')=='left' else bx+bw+3
                        p.setPen(Qt.NoPen); p.setBrush(QColor(0,0,0,150)); p.drawRect(QRectF(hx,by,4,bh))
                        p.setBrush(hc); p.drawRect(QRectF(hx,by+bh*(1-ratio),4,bh*ratio))
                    if E['hp_style'] in ('text','both'):
                        p.setPen(hc); p.setFont(self._font(8,True))
                        p.drawText(QPointF(bx+bw+5,by+10),f"{int(e['hp'])}")
                if head:
                    if E['name']:
                        p.setFont(self._font(int(E.get('name_scale',9)),True))
                        fm=p.fontMetrics(); tw=fm.horizontalAdvance(e['name'])
                        p.setPen(Qt.NoPen); p.setBrush(QColor(0,0,0,130))
                        p.drawRoundedRect(QRectF(head[0]-tw/2-4,by-19,tw+8,15),4,4)
                        p.setPen(QColor(255,255,255)); p.drawText(QPointF(head[0]-tw/2,by-7),e['name'])
                    if E['head_dot']:
                        p.setPen(Qt.NoPen); p.setBrush(col); p.drawEllipse(QPointF(*head),2.5,2.5)
                if E['distance']:
                    p.setFont(self._font(8)); p.setPen(QColor(190,190,200))
                    p.drawText(QPointF(cx-12,by+bh+14),f"{int(e['dist'])}m")
                if E.get('show_weapon',False) and e.get('weapon'):
                    p.setFont(self._font(8,True)); wsf=QColor(212,212,228)
                    p.setPen(wsf); fm=p.fontMetrics(); tw=fm.horizontalAdvance(e['weapon'])
                    p.drawText(QPointF(cx-tw/2,by+bh+27),e['weapon'])
        if U['watermark']:
            p.setFont(QFont("Segoe UI",10,QFont.Bold)); txt="PHANTOM"
            fm=p.fontMetrics(); tw=fm.horizontalAdvance(txt); p.setPen(Qt.NoPen)
            g=QLinearGradient(14,14,14+tw+70,40)
            g.setColorAt(0,QColor(20,20,28,210)); g.setColorAt(1,QColor(20,20,28,140))
            p.setBrush(g); p.drawRoundedRect(QRectF(14,14,tw+70,26),13,13)
            p.setPen(QPen(QColor(acc.red(),acc.green(),acc.blue(),70),1))
            p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(14,14,tw+70,26),13,13)
            p.setPen(acc); p.drawText(QPointF(26,32),txt)
            p.setPen(QColor(150,150,165)); p.setFont(self._font(8))
            p.drawText(QPointF(26+tw+8,31),"smoky")
        if U['show_status']:
            flt_short={'players':'P','npc':'N','both':'P+N'}.get(A.get('target_filter','players'),'P')
            items=[("ESP",E['on']),("AIM",A['on']),("PRD",A.get('predict',False)),
                   ("WALL",A.get('wall_check',False)),("INV",A.get('invisible_check',False)),
                   ("TRG",self.cfg['trigger'].get('on',False)),("SCP",self.local_scoped),
                   ("REC",self.macro.recording),("RUN",self.macro.running)]
            x=14
            for name,on in items:
                p.setFont(self._font(8,True)); fm=p.fontMetrics(); w=fm.horizontalAdvance(name)+22
                p.setPen(Qt.NoPen); p.setBrush(QColor(20,20,28,190)); p.drawRoundedRect(QRectF(x,self.height()-42,w,24),12,12)
                c=acc if on else QColor(80,80,92); p.setBrush(c); p.drawEllipse(QPointF(x+11,self.height()-30),3.5,3.5)
                p.setPen(QColor(230,230,240) if on else QColor(110,110,122)); p.drawText(QPointF(x+19,self.height()-26),name)
                x+=w+6
            if self.status!="ok":
                p.setPen(QColor(255,90,90)); p.setFont(QFont("Consolas",9))
                p.drawText(QPointF(14,self.height()-52),self.status)
            p.setFont(QFont("Segoe UI",7)); p.setPen(QColor(120,120,135))
            p.drawText(QPointF(14,self.height()-56),
                       f"{A.get('game_mode','Custom')} | sens x{A.get('sens_mult',1.0):.2f} | "
                       f"цели:{flt_short} | map:{len(self.map_parts)} | read:{self.read_ms*1000:.1f}ms | err:{ERR_STATE['count']} | b1206")
        if U['show_fps']:
            p.setFont(QFont("Consolas",9,QFont.Bold))
            p.setPen(QColor(120,220,140) if self.fps>60 else QColor(230,180,70))
            p.drawText(QPointF(self.width()-70,30),f"{self.fps} fps")

if __name__=="__main__":
    print("[*] build 2026-12-06  (+ screen brightness/dim in Misc)")
    cfg=load_cfg(); mem=Memory()
    app=QApplication(sys.argv)
    ov=Overlay(mem,cfg); ov.show()
    print("[*] Wall check = OBB-рейкаст по Size+CFrame, только CanCollide")
    print("[*] Invisible check = Transparency частей")
    print(f"[*] Пресеты: Flick={GAME_PRESETS['Flick']}x | RIVALS={GAME_PRESETS['RIVALS']}x")
    sys.exit(app.exec_())