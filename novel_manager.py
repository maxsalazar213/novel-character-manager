"""小说人设管理 · Windows 本地写作档案工具。Python 3.10+ / Tk / SQLite。"""
from __future__ import annotations
import json, math, sqlite3, sys, tempfile, uuid
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog, colorchooser, font as tkfont

BASE = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
FIXED = [('position','人物定位'),('appearance','外貌特征'),('personality','性格底色'),('habits','行为习惯'),('background','人物背景'),('notes','备注')]
DYNAMIC = [('identity','当前身份与状态'),('cognition','当前认知'),('mental','当前心理'),('behavior','行为变化')]
PLACES = [('overview','地点概述'),('layout','空间布局'),('visual','视觉与概念'),('smell','气味'),('sound','声音'),('atmosphere','氛围'),('changes','当前状态／变化'),('notes','备注')]
BEASTS = [('appearance','外貌'),('attribute','属性／系别'),('rank','等级'),('abilities','能力'),('limits','限制'),('consciousness','自主意识'),('behavior','行为习惯'),('notes','备注')]
TEMPLATES={'fixed':FIXED,'dynamic':DYNAMIC,'place':PLACES,'beast':BEASTS}
META=[('name','角色名'),('age','初登场年龄～结局年龄'),('faction','阵营'),('attribute','属性'),('group_name','列表分类')]
INPUT_TYPES={'text':'单行文字','paragraph':'多行文字','choice':'下拉选项'}
THEMES={
 '雾蓝':('#edf3f8','#ffffff','#243746','#5b7285','#216b92','#dcebf4'),
 '墨夜':('#151c29','#202b3d','#e5eef9','#a5b7cd','#758ded','#344563'),
 '纸墨':('#f0e9dc','#fffaf0','#48392c','#8a7461','#98632d','#eadbc6'),
 '森茶':('#e8f1e9','#f9fff9','#294636','#5e7f6a','#347b59','#d9eadd'),
 '暮樱':('#f5eaf0','#fff9fd','#573747','#997286','#ad527a','#f0d6e6')}
def dump(x):return json.dumps(x,ensure_ascii=False)
def when():return datetime.now().isoformat(timespec='seconds')
def parse(x):return json.loads(x or '{}')

class DB:
    def __init__(self,path):
        self.path=Path(path);self.conn=sqlite3.connect(path,timeout=8);self.conn.row_factory=sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.conn.executescript('''
        CREATE TABLE IF NOT EXISTS characters(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,age TEXT NOT NULL DEFAULT '',faction TEXT NOT NULL DEFAULT '',attribute TEXT NOT NULL DEFAULT '',fixed TEXT NOT NULL DEFAULT '{}');
        CREATE TABLE IF NOT EXISTS versions(character_id INTEGER NOT NULL REFERENCES characters(id),version INTEGER NOT NULL,effective TEXT NOT NULL,body TEXT NOT NULL,saved_at TEXT NOT NULL,PRIMARY KEY(character_id,version));
        CREATE TABLE IF NOT EXISTS pairs(id INTEGER PRIMARY KEY,a INTEGER NOT NULL REFERENCES characters(id),b INTEGER NOT NULL REFERENCES characters(id),UNIQUE(a,b),CHECK(a<b));
        CREATE TABLE IF NOT EXISTS pair_versions(pair_id INTEGER NOT NULL REFERENCES pairs(id),version INTEGER NOT NULL,effective TEXT NOT NULL,body TEXT NOT NULL,saved_at TEXT NOT NULL,PRIMARY KEY(pair_id,version));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS encyclopedia(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,body TEXT NOT NULL DEFAULT '{}',image_name TEXT NOT NULL DEFAULT '',image_data BLOB,UNIQUE(kind,name));
        ''')
        if 'group_name' not in [r['name'] for r in self.conn.execute('PRAGMA table_info(characters)')]:
            self.conn.execute("ALTER TABLE characters ADD COLUMN group_name TEXT NOT NULL DEFAULT ''")
        self.conn.commit()
    def rows(self,sql,args=()):return self.conn.execute(sql,args).fetchall()
    def row(self,sql,args=()):return self.conn.execute(sql,args).fetchone()
    def write(self,sql,args=()):
        with self.conn:return self.conn.execute(sql,args).lastrowid
    def get(self,key,default):
        r=self.row('SELECT value FROM settings WHERE key=?',(key,));return json.loads(r['value']) if r else default
    def set(self,key,value):self.write('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,dump(value)))
    def fields(self,key,all_fields=False):
        defaults=META if key=='meta' else TEMPLATES.get(key,[('overview','内容'),('notes','备注')])
        fields=self.get('template:'+key,[{'key':k,'label':l,'visible':k!='group_name','type':'text' if key=='meta' else 'paragraph'} for k,l in defaults])
        return fields if all_fields else [x for x in fields if x.get('visible',True)]
    def pages(self):
        pages=self.get('pages',None)
        if pages is None:
            pages=[{'id':'characters','name':'人设','visible':True,'color':''}]
            for kind,label in [('place','地点图鉴'),('beast','异兽图鉴')]:
                if self.row('SELECT id FROM encyclopedia WHERE kind=? LIMIT 1',(kind,)):
                    pages.append({'id':kind,'name':label,'visible':True,'color':''})
            # Recover any previously created custom pages from their entries.
            for r in self.rows('SELECT DISTINCT kind FROM encyclopedia'):
                if r['kind'] not in {p['id'] for p in pages}:
                    pages.append({'id':r['kind'],'name':r['kind'],'visible':True,'color':''})
            self.set('pages',pages)
        return pages
    def options(self,key):
        configured=self.get('options:'+key,[])
        col={'faction':'faction','attribute':'attribute','group':'group_name'}[key]
        existing=[r[0] for r in self.rows(f'SELECT DISTINCT {col} FROM characters WHERE {col}<>\'\' ORDER BY {col}')]
        return list(dict.fromkeys(['']+configured+existing))
    def people(self):return self.rows('SELECT * FROM characters ORDER BY name')
    def person(self,cid):return self.row('SELECT * FROM characters WHERE id=?',(cid,))
    def create_person(self,name):return self.write('INSERT INTO characters(name) VALUES(?)',(name,))
    def update_person(self,cid,meta,data):
        old=parse(self.person(cid)['fixed']);old.update(data)
        self.write('UPDATE characters SET name=?,age=?,faction=?,attribute=?,group_name=?,fixed=? WHERE id=?',
                   (meta['name'],meta['age'],meta['faction'],meta['attribute'],meta['group_name'],dump(old),cid))
    def versions(self,kind,oid):
        table,col=('versions','character_id') if kind=='character' else ('pair_versions','pair_id')
        return self.rows(f'SELECT * FROM {table} WHERE {col}=? ORDER BY version DESC',(oid,))
    def add_version(self,kind,oid,effective,body):
        table,col=('versions','character_id') if kind=='character' else ('pair_versions','pair_id')
        with self.conn:
            n=self.conn.execute(f'SELECT COALESCE(MAX(version),0)+1 FROM {table} WHERE {col}=?',(oid,)).fetchone()[0]
            self.conn.execute(f'INSERT INTO {table} VALUES(?,?,?,?,?)',(oid,n,effective,dump(body),when()))
        return n
    def update_version(self,kind,oid,n,effective,body):
        table,col=('versions','character_id') if kind=='character' else ('pair_versions','pair_id')
        old=self.row(f'SELECT body FROM {table} WHERE {col}=? AND version=?',(oid,n));data=parse(old['body']);data.update(body)
        self.write(f'UPDATE {table} SET effective=?,body=?,saved_at=? WHERE {col}=? AND version=?',(effective,dump(data),when(),oid,n))
    def pair(self,a,b):
        a,b=sorted((a,b));return self.row('SELECT * FROM pairs WHERE a=? AND b=?',(a,b))
    def create_pair(self,a,b):
        if a==b:raise ValueError('不能与自己建立关系。')
        a,b=sorted((a,b));p=self.pair(a,b)
        return p['id'] if p else self.write('INSERT INTO pairs(a,b) VALUES(?,?)',(a,b))
    def pairs(self,cid=None):
        return self.rows('SELECT * FROM pairs' if cid is None else 'SELECT * FROM pairs WHERE a=? OR b=?',() if cid is None else (cid,cid))
    def backup(self,path):
        d=sqlite3.connect(path)
        try:self.conn.backup(d)
        finally:d.close()
    def export(self):
        people=[];pairs=[];entries=[]
        for r in self.people():people.append(dict(r,fixed=parse(r['fixed']),versions=[dict(v,body=parse(v['body'])) for v in self.versions('character',r['id'])]))
        for r in self.pairs():pairs.append(dict(r,versions=[dict(v,body=parse(v['body'])) for v in self.versions('pair',r['id'])]))
        from base64 import b64encode
        for r in self.rows('SELECT * FROM encyclopedia'):
            d=dict(r,body=parse(r['body']));d['image_data']=b64encode(d['image_data']).decode() if d['image_data'] else None;entries.append(d)
        return {'format':'NovelManager 2','characters':people,'relationships':pairs,'encyclopedia':entries,'settings':{r['key']:json.loads(r['value']) for r in self.rows('SELECT * FROM settings')}}

class Scroll(ttk.Frame):
    def __init__(self,parent,bg):
        super().__init__(parent);self.canvas=tk.Canvas(self,highlightthickness=0,bg=bg);self.scroll=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set);self.canvas.pack(side='left',fill='both',expand=True);self.scroll.pack(side='right',fill='y')
        self.inner=ttk.Frame(self.canvas,padding=10);self.win=self.canvas.create_window((0,0),window=self.inner,anchor='nw')
        self.inner.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(self.win,width=e.width))
        self.canvas.bind('<MouseWheel>',self.wheel);self.inner.bind('<MouseWheel>',self.wheel)
    def wheel(self,e):self.canvas.yview_scroll(-int(e.delta/120),'units');return 'break'

class Form:
    def __init__(self,parent,fields,theme,changed,columns=1):
        self.fields={};self.variables={};self.definitions={};self.changed=changed;self.loading=False
        for i,definition in enumerate(fields):
            spec=definition if isinstance(definition,dict) else dict(key=definition[0],label=definition[1],type='paragraph')
            key,label=spec['key'],spec['label'];self.definitions[key]=spec
            col=i%columns;row=i//columns*2
            ttk.Label(parent,text=label,style='Field.TLabel').grid(row=row,column=col,sticky='w',padx=6,pady=(8,3))
            if spec.get('type','paragraph')=='paragraph':
                t=tk.Text(parent,wrap='word',height=3,undo=True,relief='flat',bd=0,padx=9,pady=7,bg=theme[1],fg=theme[2],insertbackground=theme[2],highlightthickness=1,highlightbackground=theme[5],highlightcolor=theme[4])
                t.bind('<<Modified>>',lambda e,w=t:self.modified(w));t.edit_modified(False)
            else:
                var=tk.StringVar();self.variables[key]=var
                t=ttk.Combobox(parent,textvariable=var,values=spec.get('options',[])) if spec.get('type')=='choice' else ttk.Entry(parent,textvariable=var)
                var.trace_add('write',lambda *_:self.changed() if not self.loading else None)
            t.grid(row=row+1,column=col,sticky='ew',padx=6,pady=(0,5));parent.columnconfigure(col,weight=1)
            self.fields[key]=t
    def modified(self,w):
        if w.edit_modified():
            w.edit_modified(False)
            if not self.loading:self.changed()
    def set(self,data,readonly=False):
        self.loading=True
        try:
            for k,t in self.fields.items():
                t.configure(state='normal')
                if isinstance(t,tk.Text):
                    t.delete('1.0','end');t.insert('1.0',data.get(k,''));t.edit_modified(False);t.configure(state='disabled' if readonly else 'normal')
                else:
                    self.variables[k].set(data.get(k,''))
                    spec=self.definitions[k]
                    if isinstance(t,ttk.Combobox):
                        t.configure(values=list(dict.fromkeys(spec.get('options',[])+[data.get(k,'')])) )
                        t.configure(state='disabled' if readonly else ('normal' if spec.get('allow_custom',True) else 'readonly'))
                    else:t.configure(state='readonly' if readonly else 'normal')
        finally:self.loading=False
    def get(self):return {k:(t.get('1.0','end-1c') if isinstance(t,tk.Text) else self.variables[k].get()).strip() for k,t in self.fields.items()}

class GraphView(ttk.Frame):
    """Zoom around the pointer; data coordinates remain stable during pan/zoom."""
    def __init__(self,parent,people,edges,selected,theme,on_person,on_relation,all_mode=False):
        super().__init__(parent);self.theme=theme;self.people=people;self.edges=edges;self.selected=selected
        self.on_person=on_person;self.on_relation=on_relation;self.scale=1.;self.all_mode=all_mode
        bar=ttk.Frame(self);bar.pack(fill='x')
        ttk.Button(bar,text='−',width=3,command=lambda:self.zoom(self.scale/1.2)).pack(side='left')
        self.percent=tk.StringVar(value='100%');ttk.Label(bar,textvariable=self.percent,width=6,anchor='center').pack(side='left')
        ttk.Button(bar,text='＋',width=3,command=lambda:self.zoom(self.scale*1.2)).pack(side='left')
        ttk.Button(bar,text='适应窗口',command=self.fit).pack(side='left',padx=5)
        ttk.Button(bar,text='100%',command=lambda:self.zoom(1.)).pack(side='left')
        ttk.Label(bar,text='滚轮缩放 · 拖动平移 · 点击人物或连线',style='Muted.TLabel').pack(side='left',padx=8)
        box=ttk.Frame(self);box.pack(fill='both',expand=True,pady=8)
        self.can=tk.Canvas(box,bg=theme[1],highlightthickness=0)
        sy=ttk.Scrollbar(box,orient='vertical',command=self.can.yview);sx=ttk.Scrollbar(box,orient='horizontal',command=self.can.xview)
        sx.pack(side='bottom',fill='x');sy.pack(side='right',fill='y');self.can.pack(fill='both',expand=True)
        self.can.configure(xscrollcommand=sx.set,yscrollcommand=sy.set)
        nodes=set(people);self.size=max(600,math.ceil(120*len(nodes)/math.pi)+180)
        center=self.size/2;radius=center-85;rest=sorted(nodes,key=lambda n:people[n]);self.coords={}
        if not all_mode and selected in rest:self.coords[selected]=(center,center);rest.remove(selected)
        for i,n in enumerate(rest):
            a=2*math.pi*i/max(1,len(rest))-math.pi/2;self.coords[n]=(center+radius*math.cos(a),center+radius*math.sin(a))
        self.can.bind('<MouseWheel>',lambda e:self.zoom(self.scale*(1.12 if e.delta>0 else 1/1.12),e.x,e.y))
        self.can.bind('<ButtonPress-1>',self.press);self.can.bind('<B1-Motion>',self.drag);self.can.bind('<ButtonRelease-1>',self.release)
        self.can.bind('<ButtonPress-2>',lambda e:self.can.scan_mark(e.x,e.y));self.can.bind('<B2-Motion>',lambda e:self.can.scan_dragto(e.x,e.y,gain=1))
        self.draw();self.after_idle(self.fit)
    def draw(self):
        c=self.can;s=self.scale;c.delete('all');bg,panel,fg,muted,accent,soft=self.theme
        base=tkfont.nametofont('TkDefaultFont');family=base.actual('family');size=base.actual('size')
        for pid,a,b,label in self.edges:
            x,y=self.coords[a];xx,yy=self.coords[b];tag='edge:'+str(pid)
            c.create_line(x*s,y*s,xx*s,yy*s,fill=muted,width=max(1,2*s),activewidth=max(4,4*s),tags=tag)
            if not self.all_mode or len(self.coords)<15:
                c.create_text((x+xx)*s/2,(y+yy)*s/2,text=label,fill=fg,font=(family,max(6,round((size-1)*s))),tags=tag)
        for n,(x,y) in self.coords.items():
            tag='node:'+str(n);fill=accent if n==self.selected else soft
            c.create_oval((x-52)*s,(y-26)*s,(x+52)*s,(y+26)*s,fill=fill,outline=accent,tags=tag)
            c.create_text(x*s,y*s,text=self.people[n],fill='white' if n==self.selected else fg,width=96*s,font=(family,max(6,round(size*s)),'bold'),tags=tag)
        self.percent.set(f'{round(s*100)}%');c.update_idletasks();self.region()
    def region(self):
        w,h=self.can.winfo_width(),self.can.winfo_height();extent=self.size*self.scale
        self.bounds=(-w,-h,extent+w,extent+h);self.can.configure(scrollregion=self.bounds)
    def move_to(self,left,top):
        a,b,c,d=self.bounds;self.can.xview_moveto((left-a)/(c-a));self.can.yview_moveto((top-b)/(d-b))
    def zoom(self,value,x=None,y=None):
        value=max(.2,min(3.,value));c=self.can
        if x is None:x=c.winfo_width()/2
        if y is None:y=c.winfo_height()/2
        px,py=c.canvasx(x)/self.scale,c.canvasy(y)/self.scale
        self.scale=value;self.draw();self.move_to(px*value-x,py*value-y);return 'break'
    def fit(self):
        if not self.winfo_exists():return
        self.can.update_idletasks();w,h=self.can.winfo_width(),self.can.winfo_height()
        self.scale=max(.2,min(1.,min(max(100,w-30),max(100,h-30))/self.size));self.draw()
        self.move_to((self.size*self.scale-w)/2,(self.size*self.scale-h)/2)
    def press(self,e):
        self.start=(e.x,e.y);self.moved=False;self.can.scan_mark(e.x,e.y)
    def drag(self,e):
        if abs(e.x-self.start[0])+abs(e.y-self.start[1])>4:self.moved=True
        if self.moved:self.can.scan_dragto(e.x,e.y,gain=1);self.can.configure(cursor='fleur')
    def release(self,e):
        self.can.configure(cursor='')
        if getattr(self,'moved',False):return
        current=self.can.find_withtag('current')
        for tag in self.can.gettags(current[0]) if current else ():
            if tag.startswith('node:'):self.on_person(int(tag[5:]));break
            if tag.startswith('edge:'):self.on_relation(int(tag[5:]));break

class App:
    def __init__(self,root,db):
        self.root=root;self.db=db;self.cid=None;self.page='fixed';self.eid=None;self.job=None;self.save_callback=None;self.loading=False;self.selected_version=None
        self.theme_name=db.get('theme','雾蓝');self.theme=THEMES.get(self.theme_name,THEMES['雾蓝']);self.grouping=db.get('list_grouping','姓名')
        self.active_page='characters';self.subpage='fixed';self.settings_scope=None;self.graph_mode='当前人物'
        root.title('小说人设管理');root.geometry('1400x900');root.minsize(1060,700);root.protocol('WM_DELETE_WINDOW',self.close)
        self.build()
    def style(self):
        bg,panel,fg,muted,accent,soft=self.theme;s=ttk.Style(self.root);s.theme_use('clam')
        family=self.db.get('font_family','Microsoft YaHei UI');size=self.db.get('font_size',10);self.font=(family,size)
        for name in ('TkDefaultFont','TkTextFont','TkMenuFont','TkHeadingFont'):tkfont.nametofont(name).configure(family=family,size=size)
        self.root.option_add('*Text.Font',self.font);self.root.option_add('*Button.Font',self.font)
        s.configure('.',background=bg,foreground=fg,font=self.font);s.configure('TFrame',background=bg);s.configure('TLabel',background=bg,foreground=fg)
        s.configure('Field.TLabel',font=(family,size,'bold'));s.configure('Muted.TLabel',foreground=muted);s.configure('Title.TLabel',font=(family,size+10,'bold'))
        s.configure('TButton',padding=(10,7),background=soft,foreground=fg,borderwidth=0);s.map('TButton',background=[('active',panel)])
        s.configure('Accent.TButton',background=accent,foreground='#ffffff');s.map('Accent.TButton',background=[('active',accent)])
        s.configure('Treeview',background=panel,fieldbackground=panel,foreground=fg,rowheight=max(30,size*2+8),borderwidth=0);s.map('Treeview',background=[('selected',accent)],foreground=[('selected','#ffffff')]);s.configure('Treeview.Heading',background=soft,foreground=fg)
        s.configure('TEntry',fieldbackground=panel,foreground=fg,insertcolor=fg);s.configure('TCombobox',fieldbackground=panel,foreground=fg,selectbackground=panel);s.map('TCombobox',fieldbackground=[('readonly',panel)],foreground=[('readonly',fg)]);self.root.configure(bg=bg)
    def build(self):
        self.style()
        for w in self.root.winfo_children():w.destroy()
        head=ttk.Frame(self.root,padding=(16,13));head.pack(fill='x');ttk.Label(head,text='小说人设管理',style='Title.TLabel').pack(side='left')
        ttk.Label(head,text='  ·  写作资料工作台',style='Muted.TLabel').pack(side='left')
        ttk.Button(head,text='备份',command=self.backup).pack(side='right',padx=3);ttk.Button(head,text='导出 JSON',command=self.export).pack(side='right',padx=3)
        workspace=ttk.Frame(self.root);workspace.pack(fill='both',expand=True)
        self.sidebar=ttk.Frame(workspace,width=164);self.sidebar.pack(side='left',fill='y');self.sidebar.pack_propagate(False)
        self.pagehost=ttk.Frame(workspace,padding=(0,0,14,8));self.pagehost.pack(side='left',fill='both',expand=True)
        self.status=tk.StringVar(value='自动保存已启用');ttk.Label(self.root,textvariable=self.status,style='Muted.TLabel',padding=(16,6)).pack(fill='x')
        self.render()
    def queue(self):
        if self.loading or self.save_callback is None:return
        if self.job:self.root.after_cancel(self.job)
        self.status.set('正在自动保存…');self.job=self.root.after(650,self.flush)
    def flush(self):
        if self.job:self.root.after_cancel(self.job);self.job=None
        if not self.save_callback:return True
        try:
            self.save_callback();self.status.set('已自动保存 · '+datetime.now().strftime('%H:%M:%S'));return True
        except (ValueError,sqlite3.Error) as e:
            self.status.set('尚未保存：'+str(e));return False
    def switch(self,page):
        if not self.flush():return
        if page in ('fixed','dynamic','relations','graph'):self.active_page='characters';self.subpage=page;self.settings_scope=None
        elif page=='settings':self.settings_scope='global'
        elif page=='page_settings':self.settings_scope='page'
        else:self.active_page=page;self.settings_scope=None
        self.page=self.subpage if self.active_page=='characters' else self.active_page
        self.eid=None;self.render()
    def page_name(self,key=None):
        key=key or self.active_page
        return next((p['name'] for p in self.db.pages() if p['id']==key),key)
    def sidebar_view(self):
        for w in self.sidebar.winfo_children():w.destroy()
        ttk.Button(self.sidebar,text='全局设置',command=lambda:self.switch('settings')).pack(side='bottom',fill='x',padx=12,pady=10)
        cv=tk.Canvas(self.sidebar,bg=self.theme[0],highlightthickness=0,width=164);cv.pack(fill='both',expand=True)
        pages=[p for p in self.db.pages() if p.get('visible',True)]
        for i,p in enumerate(pages):
            y=12+i*56;active=p['id']==self.active_page and self.settings_scope!='global';color=p.get('color') or self.theme[4];tag=p['id']
            cv.create_polygon(10,y,148,y,163,y+12,163,y+44,10,y+44,fill=color if active else self.theme[5],outline='',tags=tag)
            cv.create_line(12,y+6,12,y+38,fill=color,width=4,tags=tag)
            cv.create_text(26,y+22,text=p['name'],fill='white' if active else self.theme[2],anchor='w',width=122,font=self.font,tags=tag)
            cv.tag_bind(tag,'<Button-1>',lambda e,k=p['id']:self.switch('fixed' if k=='characters' else k))
        cv.configure(scrollregion=(0,0,164,56*len(pages)+24));cv.bind('<MouseWheel>',lambda e:cv.yview_scroll(-int(e.delta/120),'units'))
    def render(self):
        self.save_callback=None;self.job=None;self.loading=True
        for w in self.pagehost.winfo_children():w.destroy()
        self.sidebar_view()
        bar=ttk.Frame(self.pagehost,padding=(12,8));bar.pack(fill='x')
        ttk.Label(bar,text='全局设置' if self.settings_scope=='global' else self.page_name(),style='Field.TLabel').pack(side='left')
        if self.settings_scope:
            ttk.Button(bar,text='返回资料',command=lambda:self.switch(self.subpage if self.active_page=='characters' else self.active_page)).pack(side='right')
        else:ttk.Button(bar,text='页面设置',command=lambda:self.switch('page_settings')).pack(side='right')
        if self.active_page=='characters' and self.settings_scope is None:
            nav=ttk.Frame(self.pagehost,padding=(8,2,8,10));nav.pack(fill='x')
            for i,(k,l) in enumerate([('fixed','固定人设'),('dynamic','变动人设'),('relations','人物关系'),('graph','关系图谱')]):
                nav.columnconfigure(i,weight=1,uniform='tabs');ttk.Button(nav,text=l,style='Accent.TButton' if k==self.page else 'TButton',command=lambda k=k:self.switch(k)).grid(row=0,column=i,sticky='ew',padx=3)
        self.body=ttk.Frame(self.pagehost);self.body.pack(fill='both',expand=True)
        try:
            if self.settings_scope=='global':self.settings()
            elif self.settings_scope=='page':self.page_settings()
            elif self.active_page!='characters':self.encyclopedia()
            else:self.characters_page()
        finally:self.loading=False
    def characters_page(self):
        left=ttk.Frame(self.body,padding=(4,6,10,6));left.pack(side='left',fill='y');left.configure(width=240)
        ttk.Label(left,text='人物列表',style='Field.TLabel').pack(anchor='w');self.query=tk.StringVar();ttk.Entry(left,textvariable=self.query,width=25).pack(fill='x',pady=6)
        self.group_var=tk.StringVar(value=self.grouping);g=ttk.Combobox(left,textvariable=self.group_var,values=['姓名','阵营','属性','列表分类'],state='readonly');g.pack(fill='x',pady=(0,8));g.bind('<<ComboboxSelected>>',self.change_group)
        ttk.Button(left,text='＋ 新建人物',style='Accent.TButton',command=self.new_person).pack(fill='x',pady=(0,8))
        box=ttk.Frame(left);box.pack(fill='both',expand=True);self.tree=ttk.Treeview(box,show='tree',selectmode='browse',height=16);sc=ttk.Scrollbar(box,orient='vertical',command=self.tree.yview);sc.pack(side='right',fill='y');self.tree.configure(yscrollcommand=sc.set);self.tree.pack(side='left',fill='both',expand=True)
        self.people_count=ttk.Label(left,text='',style='Muted.TLabel');self.people_count.pack(anchor='w',pady=8)
        self.tree.bind('<<TreeviewSelect>>',self.pick_person);self.query.trace_add('write',lambda *_:self.fill_people());self.fill_people()
        self.right=ttk.Frame(self.body,padding=(12,6));self.right.pack(side='left',fill='both',expand=True)
        if self.cid is None and self.db.people():self.cid=self.db.people()[0]['id'];self.fill_people()
        self.person_detail()
    def change_group(self,e=None):self.grouping=self.group_var.get();self.db.set('list_grouping',self.grouping);self.fill_people()
    def fill_people(self):
        self.tree.delete(*self.tree.get_children());q=self.query.get().casefold().strip();people=self.db.people();groups={};count=0
        col={'列表分类':'group_name','阵营':'faction','属性':'attribute'}.get(self.grouping)
        if col:
            order=self.db.get('options:group',[]) if col=='group_name' else self.db.get('options:'+col,[])
            ranks={label:i for i,label in enumerate(order)}
            people=sorted(people,key=lambda r:(not bool(r[col]),ranks.get(r[col],len(ranks)),r[col],r['name']))
        for r in people:
            if q and q not in ' '.join(str(r[k]) for k in ('name','group_name','faction','attribute')).casefold():continue
            parent='';count+=1
            if col:
                label=r[col] or '未分组';parent=groups.get(label)
                if parent is None:parent='g'+str(len(groups));groups[label]=parent;self.tree.insert('','end',iid=parent,text=label,open=True)
            self.tree.insert(parent,'end',iid='p'+str(r['id']),text=r['name'])
        self.people_count.configure(text=f'{count} / {len(people)} 人物')
        if self.cid and self.tree.exists('p'+str(self.cid)):self.tree.selection_set('p'+str(self.cid))
    def pick_person(self,e=None):
        sel=self.tree.selection()
        if not sel or not sel[0].startswith('p'):return
        cid=int(sel[0][1:])
        if cid==self.cid or not self.flush():return
        self.cid=cid;self.person_detail()
    def new_person(self):
        if not self.flush():return
        name=simpledialog.askstring('新建人物','角色名',parent=self.root)
        if not name or not name.strip():return
        try:self.cid=self.db.create_person(name.strip())
        except sqlite3.IntegrityError:messagebox.showerror('人物已存在','请使用不同的角色名。');return
        self.query.set('');self.fill_people();self.person_detail()
    def person_detail(self):
        self.loading=True;self.save_callback=None
        for w in self.right.winfo_children():w.destroy()
        if self.cid is None:
            ttk.Label(self.right,text='先创建一位人物，开始记录故事。',style='Title.TLabel').pack(anchor='center',pady=60);self.loading=False;return
        r=self.db.person(self.cid);self.person_title=ttk.Label(self.right,text=r['name'],style='Title.TLabel');self.person_title.pack(anchor='w')
        ttk.Label(self.right,text='  ·  '.join(r[x['key']] for x in self.db.fields('meta') if x['key']!='name' and r[x['key']]),style='Muted.TLabel').pack(anchor='w',pady=(3,10))
        if self.page=='fixed':self.fixed_page(r)
        elif self.page=='dynamic':self.version_page(self.right,'character',r['id'],self.db.fields('dynamic'))
        elif self.page=='relations':self.relations_page(r)
        else:self.graph_page(r)
        self.loading=False
    def fixed_page(self,r):
        scroll=Scroll(self.right,self.theme[0]);scroll.pack(fill='both',expand=True)
        f=ttk.Frame(scroll.inner);f.pack(fill='x');meta=Form(f,self.db.fields('meta'),self.theme,self.queue,2);meta.set(dict(r))
        fields=ttk.Frame(scroll.inner);fields.pack(fill='x');form=Form(fields,self.db.fields('fixed'),self.theme,self.queue,2);form.set(parse(r['fixed']));self.meta_form=meta;self.fixed_form=form
        baseline=[(meta.get(),form.get())]
        def save():
            md={k:r[k] for k,_ in META};md.update(meta.get());body=form.get()
            if not md['name']:raise ValueError('角色名不能为空')
            if (meta.get(),body)==baseline[0]:return
            self.db.update_person(r['id'],md,body);baseline[0]=(meta.get(),body);self.person_title.configure(text=md['name']);self.fill_people()
        self.save_callback=save
    def version_page(self,parent,kind,oid,fields):
        bar=ttk.Frame(parent);bar.pack(fill='x',pady=(1,9));ttk.Label(bar,text='历史版本').pack(side='left',padx=(0,7));pick=ttk.Combobox(bar,state='readonly');pick.pack(side='left',fill='x',expand=True)
        eff=tk.StringVar();rows=self.db.versions(kind,oid);state={'n':None,'editable':True,'base':None};ttk.Label(parent,text='生效时间／章节',style='Field.TLabel').pack(anchor='w');entry=ttk.Entry(parent,textvariable=eff);entry.pack(fill='x',pady=(5,10))
        scroll=Scroll(parent,self.theme[0]);scroll.pack(fill='both',expand=True);form=Form(scroll.inner,fields,self.theme,self.queue,2);hint=ttk.Label(parent,text='当前版本自动保存；剧情阶段变化时新建一个版本。历史版本只读。',style='Muted.TLabel');hint.pack(anchor='w',pady=7)
        def load(idx=0):
            nonlocal rows
            rows=self.db.versions(kind,oid);self.loading=True
            vals=[('当前 · ' if i==0 else '')+f"V{v['version']} · {v['effective']}" for i,v in enumerate(rows)] or ['尚未创建 V1']
            pick.configure(values=vals);pick.current(idx);v=rows[idx] if rows else None
            form.set(parse(v['body']) if v else {},idx>0);entry.configure(state='normal');eff.set(v['effective'] if v else '小说开始');entry.configure(state='readonly' if idx else 'normal')
            state.update(n=v['version'] if v else None,editable=idx==0,base=(eff.get(),form.get()));self.loading=False
        def save():
            if not state['editable']:return
            value=eff.get().strip();data=form.get()
            if (value,data)==state['base']:return
            if not value:raise ValueError('请填写生效时间／章节')
            if state['n'] is None:
                state['n']=self.db.add_version(kind,oid,value,data);load()
            else:
                self.db.update_version(kind,oid,state['n'],value,data);state['base']=(value,data)
                values=list(pick['values']);values[0]=f"当前 · V{state['n']} · {value}";pick.configure(values=values);pick.current(0)
        def new():
            if not self.flush():return
            current=self.db.versions(kind,oid);effective=simpledialog.askstring('新建版本','新版本的生效时间／章节',parent=parent)
            if not effective or not effective.strip():return
            data=parse(current[0]['body']) if current else {};self.db.add_version(kind,oid,effective.strip(),data);load();self.status.set('新版本已创建，旧版本已存档。')
        ttk.Button(bar,text='＋ 新建版本',style='Accent.TButton',command=new).pack(side='right',padx=(8,0))
        def choose_version(e=None):
            idx=pick.current()
            if self.flush():load(idx)
            else:pick.current(0)
        pick.bind('<<ComboboxSelected>>',choose_version);eff.trace_add('write',lambda *_:self.queue());self.save_callback=save;load()
    def relations_page(self,r):
        bar=ttk.Frame(self.right);bar.pack(fill='x',pady=(0,8));q=tk.StringVar();ttk.Entry(bar,textvariable=q).pack(side='left',fill='x',expand=True);ttk.Button(bar,text='＋ 添加关系',style='Accent.TButton',command=self.new_relation).pack(side='right',padx=(8,0))
        ttk.Label(self.right,text='按对方、关系、称呼、态度搜索；双击打开同一份双向关系档案。',style='Muted.TLabel').pack(anchor='w',pady=5)
        box=ttk.Frame(self.right);box.pack(fill='both',expand=True);cols=[('other','对方',130),('label','关系',105),('title1','我称对方',115),('title2','对方称我',115),('time','当前版本／时间',200)]
        tree=ttk.Treeview(box,columns=[c[0] for c in cols],show='headings');sy=ttk.Scrollbar(box,orient='vertical',command=tree.yview);sy.pack(side='right',fill='y');tree.configure(yscrollcommand=sy.set);tree.pack(fill='both',expand=True)
        for k,l,w in cols:tree.heading(k,text=l);tree.column(k,width=w)
        def fill(*_):
            tree.delete(*tree.get_children());query=q.get().casefold()
            for p in self.db.pairs(r['id']):
                a=p['a']==r['id'];other=self.db.person(p['b'] if a else p['a']);vs=self.db.versions('pair',p['id']);v=vs[0] if vs else None;d=parse(v['body']) if v else {};first,second=('a','b') if a else ('b','a')
                if query and query not in (other['name']+' '+ ' '.join(d.values())).casefold():continue
                tree.insert('','end',iid=str(p['id']),values=(other['name'],d.get('label',''),d.get(first+'_title',''),d.get(second+'_title',''),f"V{v['version']} · {v['effective']}" if v else '待填写'))
        def open_selected(e=None):
            if tree.selection():self.open_relation(int(tree.selection()[0]))
        q.trace_add('write',fill);tree.bind('<Double-1>',open_selected);ttk.Button(self.right,text='打开所选关系',command=open_selected).pack(anchor='e',pady=8);fill()
    def new_relation(self):
        if not self.cid:return
        people=[r for r in self.db.people() if r['id']!=self.cid]
        win=tk.Toplevel(self.root);win.title('选择关系对象');win.geometry('440x475');win.transient(self.root);win.grab_set();q=tk.StringVar();ttk.Entry(win,textvariable=q).pack(fill='x',padx=12,pady=12);l=ttk.Treeview(win,show='tree');l.pack(fill='both',expand=True,padx=12)
        def fill(*_):
            l.delete(*l.get_children())
            for r in people:
                if q.get().casefold() in r['name'].casefold():l.insert('','end',iid=str(r['id']),text=r['name'])
        def choose(e=None):
            if not l.selection():return
            oid=int(l.selection()[0]);win.destroy();self.open_relation(self.db.create_pair(self.cid,oid))
        q.trace_add('write',fill);fill();l.bind('<Double-1>',choose);ttk.Button(win,text='打开／建立关系',command=choose).pack(pady=10)
    def open_relation(self,pid):
        if not self.flush():return
        p=self.db.row('SELECT * FROM pairs WHERE id=?',(pid,));a,b=[self.db.person(p[k])['name'] for k in ('a','b')]
        win=tk.Toplevel(self.root);win.title(a+' ↔ '+b);win.geometry('830x710');win.transient(self.root);win.grab_set();f=ttk.Frame(win,padding=15);f.pack(fill='both',expand=True);ttk.Label(f,text=a+' ↔ '+b,style='Title.TLabel').pack(anchor='w',pady=(0,12));old_cb=self.save_callback
        self.version_page(f,'pair',pid,[('label','关系'),('notes','补充说明'),('a_attitude',a+' 对 '+b+' 的态度'),('b_attitude',b+' 对 '+a+' 的态度'),('a_title',a+' 对 '+b+' 的称呼'),('b_title',b+' 对 '+a+' 的称呼')])
        def close():
            if not self.flush():return
            self.save_callback=old_cb;win.destroy();self.person_detail()
        win.protocol('WM_DELETE_WINDOW',close)
    def graph_page(self,r):
        bar=ttk.Frame(self.right);bar.pack(fill='x');mode=tk.StringVar(value=self.graph_mode);ttk.Combobox(bar,textvariable=mode,values=['当前人物','全部人物'],state='readonly',width=14).pack(side='left',pady=4)
        box=ttk.Frame(self.right);box.pack(fill='both',expand=True)
        def draw(*_):
            for w in box.winfo_children():w.destroy()
            self.graph_mode=mode.get();all_mode=mode.get()=='全部人物';ps=self.db.pairs(None if all_mode else r['id']);people={v['id']:v['name'] for v in self.db.people()};nodes=set(people) if all_mode else {r['id']};edges=[]
            for p in ps:
                nodes.update((p['a'],p['b']));vs=self.db.versions('pair',p['id']);edges.append((p['id'],p['a'],p['b'],parse(vs[0]['body']).get('label','') if vs else '待填写'))
            def goto(cid):self.cid=cid;self.fill_people();self.person_detail()
            self.graph=GraphView(box,{n:people[n] for n in nodes},edges,r['id'],self.theme,goto,self.open_relation,all_mode);self.graph.pack(fill='both',expand=True)
        mode.trace_add('write',draw);draw()
    def encyclopedia(self):
        kind=self.active_page;left=ttk.Frame(self.body,padding=(5,5,10,5));left.pack(side='left',fill='y');name='条目';ttk.Label(left,text=self.page_name(),style='Field.TLabel').pack(anchor='w');q=tk.StringVar();ttk.Entry(left,textvariable=q,width=24).pack(fill='x',pady=7);tree=ttk.Treeview(left,show='tree',height=18);tree.pack(fill='both',expand=True,pady=(4,0));right=ttk.Frame(self.body,padding=12);right.pack(side='left',fill='both',expand=True)
        def fill(*_):
            tree.delete(*tree.get_children())
            for row in self.db.rows('SELECT id,name FROM encyclopedia WHERE kind=? ORDER BY name',(kind,)):
                if q.get().casefold() in row['name'].casefold():tree.insert('','end',iid=str(row['id']),text=row['name'])
            if self.eid and tree.exists(str(self.eid)):tree.selection_set(str(self.eid))
        def add():
            if not self.flush():return
            title=simpledialog.askstring('新建'+name,name+'名称',parent=self.root)
            if not title or not title.strip():return
            try:self.eid=self.db.write('INSERT INTO encyclopedia(kind,name) VALUES(?,?)',(kind,title.strip()))
            except sqlite3.IntegrityError:messagebox.showerror('重名','该图鉴条目已存在。');return
            q.set('');fill();detail()
        ttk.Button(left,text='＋ 新建'+name,style='Accent.TButton',command=add).pack(fill='x',pady=8)
        def detail():
            self.save_callback=None;self.loading=True
            for w in right.winfo_children():w.destroy()
            if not self.eid:ttk.Label(right,text='新建或选择一个条目。',style='Title.TLabel').pack(anchor='w');self.loading=False;return
            row=self.db.row('SELECT * FROM encyclopedia WHERE id=?',(self.eid,));n=tk.StringVar(value=row['name']);ttk.Label(right,text=name+'名称',style='Field.TLabel').pack(anchor='w');ttk.Entry(right,textvariable=n).pack(fill='x',pady=6)
            picbar=ttk.Frame(right);picbar.pack(fill='x',pady=5);picture=ttk.Label(picbar,text=row['image_name'] or '尚未附图',style='Muted.TLabel');picture.pack(side='left');preview=ttk.Label(right);preview.pack(anchor='w')
            def show_image():
                r=self.db.row('SELECT image_name,image_data FROM encyclopedia WHERE id=?',(self.eid,));picture.configure(text=r['image_name'] or '尚未附图');preview.configure(image='',text='');preview.image=None
                if r['image_data']:
                    try:
                        from base64 import b64encode
                        im=tk.PhotoImage(data=b64encode(r['image_data']).decode());factor=max(1,math.ceil(max(im.width()/410,im.height()/190)));im=im.subsample(factor);preview.configure(image=im);preview.image=im
                    except tk.TclError:preview.configure(text='已保存原图（此格式不支持内置预览）')
            def attach():
                p=filedialog.askopenfilename(parent=self.root,filetypes=[('图片','*.png *.gif *.jpg *.jpeg *.webp *.bmp')]);
                if p:
                    pic=Path(p)
                    if pic.stat().st_size>25*1024*1024:messagebox.showerror('图片过大','请选择小于25MB的图片。');return
                    self.db.write('UPDATE encyclopedia SET image_name=?,image_data=? WHERE id=?',(pic.name,pic.read_bytes(),self.eid));show_image()
            def export_img():
                r=self.db.row('SELECT image_name,image_data FROM encyclopedia WHERE id=?',(self.eid,))
                if not r['image_data']:return
                p=filedialog.asksaveasfilename(parent=self.root,initialfile=r['image_name']);
                if p:Path(p).write_bytes(r['image_data'])
            ttk.Button(picbar,text='附加概念图',command=attach).pack(side='right');ttk.Button(picbar,text='另存原图',command=export_img).pack(side='right',padx=5);show_image()
            scroll=Scroll(right,self.theme[0]);scroll.pack(fill='both',expand=True);form=Form(scroll.inner,self.db.fields(kind),self.theme,self.queue,2);form.set(parse(row['body']));base=[(n.get(),form.get())]
            def save():
                title=n.get().strip();data=form.get()
                if not title:raise ValueError('名称不能为空')
                if (title,data)==base[0]:return
                old=parse(self.db.row('SELECT body FROM encyclopedia WHERE id=?',(row['id'],))['body']);old.update(data);self.db.write('UPDATE encyclopedia SET name=?,body=? WHERE id=?',(title,dump(old),row['id']));base[0]=(title,data);fill()
            n.trace_add('write',lambda *_:self.queue());self.save_callback=save;self.loading=False
        def pick(e=None):
            if not tree.selection():return
            i=int(tree.selection()[0]);
            if i!=self.eid and self.flush():self.eid=i;detail()
        q.trace_add('write',fill);tree.bind('<<TreeviewSelect>>',pick);fill();detail()
    def settings(self):
        sc=Scroll(self.body,self.theme[0]);sc.pack(fill='both',expand=True);f=sc.inner;ttk.Label(f,text='外观与字体',style='Title.TLabel').pack(anchor='w',pady=8)
        color=ttk.Frame(f);color.pack(fill='x',pady=6)
        for name,palette in THEMES.items():
            tk.Button(color,text=name,command=lambda n=name:self.change_theme(n),bg=palette[4],fg='white',relief='flat',padx=14,pady=9).pack(side='left',padx=4)
        fonts=ttk.Frame(f);fonts.pack(fill='x',pady=12);ttk.Label(fonts,text='字体').pack(side='left',padx=(0,8))
        family=tk.StringVar(value=self.font[0]);fontbox=ttk.Combobox(fonts,textvariable=family,values=sorted(set(tkfont.families())),state='readonly',width=30);fontbox.pack(side='left')
        ttk.Label(fonts,text='字号').pack(side='left',padx=8);size=tk.StringVar(value=str(self.font[1]));sizebox=ttk.Combobox(fonts,textvariable=size,values=[9,10,11,12,13,14,16,18],state='readonly',width=6);sizebox.pack(side='left')
        def font_changed(e=None):
            if not self.flush():return
            self.db.set('font_family',family.get());self.db.set('font_size',int(size.get()));self.build()
        fontbox.bind('<<ComboboxSelected>>',font_changed);sizebox.bind('<<ComboboxSelected>>',font_changed)
        ttk.Label(f,text='左侧标签页',style='Title.TLabel').pack(anchor='w',pady=(12,5))
        ttk.Label(f,text='自己添加资料页，选择模板作为起点。隐藏标签后，可随时在这里恢复。',style='Muted.TLabel').pack(anchor='w',pady=5)
        tree=ttk.Treeview(f,columns=('name','visible'),show='headings',height=9);tree.heading('name',text='页面名称');tree.heading('visible',text='显示');tree.column('visible',width=100,stretch=False);tree.pack(fill='x')
        def refresh():
            tree.delete(*tree.get_children())
            for p in self.db.pages():tree.insert('','end',iid=p['id'],values=(p['name'],'显示' if p.get('visible',True) else '隐藏'))
        def change(action):
            pages=self.db.pages();sel=tree.selection()
            if not sel:return
            i=next(i for i,p in enumerate(pages) if p['id']==sel[0]);p=pages[i]
            if action=='rename':
                value=simpledialog.askstring('标签改名','页面名称',initialvalue=p['name'],parent=self.root)
                if not value or not value.strip():return
                p['name']=value.strip()
            elif action=='color':
                value=colorchooser.askcolor(p.get('color') or self.theme[4],parent=self.root,title='标签颜色')[1]
                if not value:return
                p['color']=value
            elif action=='resetcolor':p['color']=''
            elif action=='visible':p['visible']=not p.get('visible',True)
            else:
                j=i+(-1 if action=='up' else 1)
                if j<0 or j>=len(pages):return
                pages[i],pages[j]=pages[j],pages[i]
            self.db.set('pages',pages);refresh();tree.selection_set(p['id']);self.sidebar_view();self.status.set('标签页设置已保存。')
        buttons=ttk.Frame(f);buttons.pack(fill='x',pady=8)
        ttk.Button(buttons,text='＋ 新建标签页',command=lambda:self.new_page(refresh)).pack(side='left',padx=3)
        for a,l in [('rename','改名'),('up','上移'),('down','下移'),('color','颜色'),('resetcolor','跟随皮肤'),('visible','显示／隐藏')]:ttk.Button(buttons,text=l,command=lambda a=a:change(a)).pack(side='left',padx=3)
        refresh()
    def new_page(self,refresh):
        win=tk.Toplevel(self.root);win.title('新建标签页');win.geometry('440x300');win.transient(self.root);win.grab_set()
        f=ttk.Frame(win,padding=20);f.pack(fill='both',expand=True);ttk.Label(f,text='页面名称').pack(anchor='w');name=tk.StringVar();ttk.Entry(f,textvariable=name).pack(fill='x',pady=8)
        ttk.Label(f,text='初始模板（以后可以修改）').pack(anchor='w');template=tk.StringVar(value='空白资料页');ttk.Combobox(f,textvariable=template,values=['空白资料页','地点图鉴','异兽图鉴'],state='readonly').pack(fill='x',pady=8)
        def create():
            if not name.get().strip():return
            key='page_'+uuid.uuid4().hex;pages=self.db.pages();pages.append({'id':key,'name':name.get().strip(),'visible':True,'color':''})
            preset={'地点图鉴':'place','异兽图鉴':'beast'}.get(template.get())
            fields=[{'key':k,'label':l,'type':'paragraph','visible':True} for k,l in (TEMPLATES[preset] if preset else [('overview','内容'),('notes','备注')])]
            with self.db.conn:
                self.db.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('template:'+key,dump(fields)))
                self.db.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('pages',dump(pages)))
            win.destroy();refresh();self.sidebar_view();self.status.set('标签已建立，可进入页面设置修改字段。')
        ttk.Button(f,text='创建',style='Accent.TButton',command=create).pack(anchor='e',pady=16)
    def page_settings(self):
        sc=Scroll(self.body,self.theme[0]);sc.pack(fill='both',expand=True);f=sc.inner
        ttk.Label(f,text=self.page_name()+' · 页面设置',style='Title.TLabel').pack(anchor='w',pady=8)
        ttk.Label(f,text='选择字段，调整名称、输入方式和选项。隐藏字段会保留已填内容。',style='Muted.TLabel').pack(anchor='w',pady=5)
        choices=[('meta','基本信息'),('fixed','固定人设'),('dynamic','变动人设')] if self.active_page=='characters' else [(self.active_page,'资料字段')]
        selected=tk.StringVar(value=choices[0][0]);bar=ttk.Frame(f);bar.pack(fill='x',pady=7)
        for key,label in choices:ttk.Radiobutton(bar,text=label,value=key,variable=selected).pack(side='left',padx=(0,10))
        tree=ttk.Treeview(f,columns=('name','type','visible'),show='headings',height=12)
        for key,label in [('name','字段名称'),('type','输入方式'),('visible','显示')]:tree.heading(key,text=label)
        tree.column('visible',width=80,stretch=False);tree.pack(fill='x');buttons=ttk.Frame(f);buttons.pack(fill='x',pady=8)
        def refresh(*_):
            tree.delete(*tree.get_children())
            for i,field in enumerate(self.db.fields(selected.get(),True)):tree.insert('','end',iid=str(i),values=(field['label'],INPUT_TYPES.get(field.get('type','text' if selected.get()=='meta' else 'paragraph')),'显示' if field.get('visible',True) else '隐藏'))
        def modify(action):
            fields=self.db.fields(selected.get(),True);sel=tree.selection();i=int(sel[0]) if sel else None
            if action=='add':
                if selected.get()=='meta':
                    selected.set('fixed');self.status.set('请在固定人设中添加自定义字段。');return
                label=simpledialog.askstring('添加字段','字段名称',parent=self.root)
                if not label or not label.strip():return
                fields.append({'key':'custom_'+uuid.uuid4().hex,'label':label.strip(),'visible':True,'type':'paragraph'});i=len(fields)-1
            elif i is None:return
            elif action=='edit':self.edit_field(selected.get(),i,refresh);return
            elif action=='visible':
                if selected.get()=='meta' and fields[i]['key']=='name':self.status.set('角色名用于查找人物，保持显示。');return
                fields[i]['visible']=not fields[i].get('visible',True)
            else:
                j=i+(-1 if action=='up' else 1)
                if j<0 or j>=len(fields):return
                fields[i],fields[j]=fields[j],fields[i];i=j
            self.db.set('template:'+selected.get(),fields);refresh();tree.selection_set(str(i));self.status.set('模板已保存，已有字段内容保留。')
        for action,label in [('add','＋ 添加字段'),('edit','编辑字段'),('up','上移'),('down','下移'),('visible','显示／隐藏')]:ttk.Button(buttons,text=label,command=lambda a=action:modify(a)).pack(side='left',padx=3)
        tree.bind('<Double-1>',lambda e:modify('edit'))
        if self.active_page=='characters':ttk.Label(f,text='“列表分类”只是你自定义的目录标签，默认隐藏；人物列表可按姓名、阵营或属性查看。',style='Muted.TLabel',wraplength=800).pack(anchor='w',pady=8)
        selected.trace_add('write',refresh);refresh()
    def edit_field(self,key,index,refresh):
        fields=self.db.fields(key,True);spec=fields[index];win=tk.Toplevel(self.root);win.title('编辑字段');win.geometry('500x540');win.transient(self.root);win.grab_set()
        f=ttk.Frame(win,padding=20);f.pack(fill='both',expand=True);ttk.Label(f,text='字段名称').pack(anchor='w')
        name=tk.StringVar(value=spec['label']);ttk.Entry(f,textvariable=name).pack(fill='x',pady=8)
        ttk.Label(f,text='输入方式').pack(anchor='w');kind=tk.StringVar(value=INPUT_TYPES[spec.get('type','text' if key=='meta' else 'paragraph')]);ttk.Combobox(f,textvariable=kind,values=list(INPUT_TYPES.values()),state='readonly').pack(fill='x',pady=8)
        ttk.Label(f,text='下拉选项（每行一个）').pack(anchor='w');options=tk.Text(f,height=8,wrap='word',bg=self.theme[1],fg=self.theme[2],insertbackground=self.theme[2],relief='flat');options.pack(fill='both',expand=True,pady=8)
        oldkey={'faction':'faction','attribute':'attribute','group_name':'group'}.get(spec['key'])
        opts=spec.get('options',self.db.options(oldkey)[1:] if oldkey and key=='meta' else [])
        options.insert('1.0','\n'.join(opts));options.edit_modified(False)
        custom=tk.BooleanVar(value=spec.get('allow_custom',True));check=ttk.Checkbutton(f,text='允许输入选项以外的文字',variable=custom);check.pack(anchor='w')
        hint=tk.StringVar(value='修改后自动保存');ttk.Label(f,textvariable=hint,style='Muted.TLabel').pack(anchor='w',pady=10);job=[None]
        def save():
            job[0]=None
            if not name.get().strip():hint.set('字段名称不能为空');return False
            mode=next(k for k,v in INPUT_TYPES.items() if v==kind.get());current=self.db.fields(key,True)
            current[index].update(label=name.get().strip(),type=mode,options=list(dict.fromkeys(x.strip() for x in options.get('1.0','end-1c').splitlines() if x.strip())),allow_custom=custom.get())
            self.db.set('template:'+key,current);hint.set('已自动保存');refresh();return True
        def queue(*_):
            if job[0]:win.after_cancel(job[0])
            job[0]=win.after(400,save)
        def type_changed(*_):
            choice=kind.get()==INPUT_TYPES['choice'];options.configure(state='normal' if choice else 'disabled');check.configure(state='normal' if choice else 'disabled');queue()
        def text_changed(e=None):
            if options.edit_modified():options.edit_modified(False);queue()
        def close():
            if job[0]:win.after_cancel(job[0]);job[0]=None
            if save():win.destroy()
        name.trace_add('write',queue);kind.trace_add('write',type_changed);custom.trace_add('write',queue);options.bind('<<Modified>>',text_changed)
        choice=kind.get()==INPUT_TYPES['choice'];options.configure(state='normal' if choice else 'disabled');check.configure(state='normal' if choice else 'disabled')
        ttk.Button(f,text='完成',command=close).pack(anchor='e');win.protocol('WM_DELETE_WINDOW',close)
    def change_theme(self,name):
        if not self.flush():return
        self.theme_name=name;self.theme=THEMES[name];self.db.set('theme',name);self.build()
    def backup(self):
        if not self.flush():return
        p=filedialog.asksaveasfilename(initialfile='小说资料备份_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.sqlite3',defaultextension='.sqlite3',filetypes=[('SQLite 数据库','*.sqlite3')]);
        if p and Path(p).resolve()!=self.db.path.resolve():self.db.backup(p);self.status.set('数据库备份完成。')
    def export(self):
        if not self.flush():return
        p=filedialog.asksaveasfilename(initialfile='小说资料.json',defaultextension='.json',filetypes=[('JSON','*.json')]);
        if p:Path(p).write_text(json.dumps(self.db.export(),ensure_ascii=False,indent=2),encoding='utf-8');self.status.set('全部档案、历史及图鉴已导出。')
    def close(self):
        if self.flush():self.db.conn.close();self.root.destroy()

def self_test():
    with tempfile.TemporaryDirectory() as d:
        db=DB(Path(d)/'test.sqlite3');a=db.create_person('角色甲');b=db.create_person('角色乙');db.update_person(a,dict(name='角色甲',age='18',faction='甲方',attribute='风',group_name='主角'),{'personality':'沉静'});assert db.options('faction')==['','甲方'];db.add_version('character',a,'第1章',{'identity':'学生'});db.add_version('character',a,'第2章',{'identity':'教师'});db.update_version('character',a,2,'第2章',{'identity':'老师'});assert parse(db.versions('character',a)[1]['body'])['identity']=='学生'
        pid=db.create_pair(a,b);assert db.create_pair(b,a)==pid;db.add_version('pair',pid,'第1章',{'label':'朋友','a_title':'乙','b_title':'甲'});db.write('INSERT INTO encyclopedia(kind,name,body) VALUES(?,?,?)',('place','图书馆',dump({'atmosphere':'安静'})));assert len(db.export()['encyclopedia'])==1
        if '--ui-test' in sys.argv:
            root=tk.Tk();root.withdraw();app=App(root,db);app.cid=a
            for page in ['fixed','dynamic','relations','graph','place','beast','settings']:app.switch(page);root.update_idletasks()
            app.switch('relations');app.open_relation(pid);root.update_idletasks();root.destroy()
        db.conn.close()
    print('PASS')

if __name__=='__main__':
    if '--self-test' in sys.argv:self_test()
    else:
        root=tk.Tk();db=DB(BASE/'characters.sqlite3');App(root,db);root.mainloop()
