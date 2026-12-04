"""小说人设管理 · Windows 本地写作档案工具。Python 3.10+ / Tk / SQLite。"""
from __future__ import annotations
import json, math, sqlite3, sys, tempfile, uuid
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

BASE = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
FIXED = [('position','人物定位'),('appearance','外貌特征'),('personality','性格底色'),('habits','行为习惯'),('background','人物背景'),('notes','备注')]
DYNAMIC = [('identity','当前身份与状态'),('cognition','当前认知'),('mental','当前心理'),('behavior','行为变化')]
PLACES = [('overview','地点概述'),('layout','空间布局'),('visual','视觉与概念'),('smell','气味'),('sound','声音'),('atmosphere','氛围'),('changes','当前状态／变化'),('notes','备注')]
BEASTS = [('appearance','外貌'),('attribute','属性／系别'),('rank','等级'),('abilities','能力'),('limits','限制'),('consciousness','自主意识'),('behavior','行为习惯'),('notes','备注')]
TEMPLATES={'fixed':FIXED,'dynamic':DYNAMIC,'place':PLACES,'beast':BEASTS}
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
        fields=self.get('template:'+key,[{'key':k,'label':l,'visible':True} for k,l in TEMPLATES[key]])
        return fields if all_fields else [(x['key'],x['label']) for x in fields if x.get('visible',True)]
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
        self.fields={};self.changed=changed;self.loading=False
        for i,(key,label) in enumerate(fields):
            col=i%columns;row=i//columns*2
            ttk.Label(parent,text=label,style='Field.TLabel').grid(row=row,column=col,sticky='w',padx=6,pady=(8,3))
            t=tk.Text(parent,wrap='word',height=3,undo=True,relief='flat',bd=0,padx=9,pady=7,font=('Microsoft YaHei UI',10),bg=theme[1],fg=theme[2],insertbackground=theme[2],highlightthickness=1,highlightbackground=theme[5],highlightcolor=theme[4])
            t.grid(row=row+1,column=col,sticky='ew',padx=6,pady=(0,5));parent.columnconfigure(col,weight=1)
            t.bind('<<Modified>>',lambda e,w=t:self.modified(w));t.edit_modified(False);self.fields[key]=t
    def modified(self,w):
        if w.edit_modified():
            w.edit_modified(False)
            if not self.loading:self.changed()
    def set(self,data,readonly=False):
        self.loading=True
        try:
            for k,t in self.fields.items():
                t.configure(state='normal');t.delete('1.0','end');t.insert('1.0',data.get(k,''));t.edit_modified(False);t.configure(state='disabled' if readonly else 'normal')
        finally:self.loading=False
    def get(self):return {k:t.get('1.0','end-1c').strip() for k,t in self.fields.items()}

class App:
    def __init__(self,root,db):
        self.root=root;self.db=db;self.cid=None;self.page='fixed';self.eid=None;self.job=None;self.save_callback=None;self.loading=False;self.selected_version=None
        self.theme_name=db.get('theme','雾蓝');self.theme=THEMES.get(self.theme_name,THEMES['雾蓝']);self.grouping=db.get('grouping','自定义分组')
        root.title('小说人设管理');root.geometry('1240x850');root.minsize(980,690);root.protocol('WM_DELETE_WINDOW',self.close)
        root.option_add('*Font',('Microsoft YaHei UI',10));self.build()
    def style(self):
        bg,panel,fg,muted,accent,soft=self.theme;s=ttk.Style(self.root);s.theme_use('clam')
        s.configure('.',background=bg,foreground=fg,font=('Microsoft YaHei UI',10));s.configure('TFrame',background=bg);s.configure('TLabel',background=bg,foreground=fg)
        s.configure('Field.TLabel',font=('Microsoft YaHei UI',10,'bold'));s.configure('Muted.TLabel',foreground=muted);s.configure('Title.TLabel',font=('Microsoft YaHei UI',21,'bold'))
        s.configure('TButton',padding=(10,7),background=soft,foreground=fg,borderwidth=0);s.map('TButton',background=[('active',panel)])
        s.configure('Accent.TButton',background=accent,foreground='#ffffff');s.map('Accent.TButton',background=[('active',accent)])
        s.configure('Treeview',background=panel,fieldbackground=panel,foreground=fg,rowheight=30,borderwidth=0);s.map('Treeview',background=[('selected',accent)],foreground=[('selected','#ffffff')]);s.configure('Treeview.Heading',background=soft,foreground=fg)
        s.configure('TEntry',fieldbackground=panel,foreground=fg,insertcolor=fg);s.configure('TCombobox',fieldbackground=panel,foreground=fg,selectbackground=panel);s.map('TCombobox',fieldbackground=[('readonly',panel)],foreground=[('readonly',fg)]);self.root.configure(bg=bg)
    def build(self):
        self.style()
        for w in self.root.winfo_children():w.destroy()
        head=ttk.Frame(self.root,padding=(16,13));head.pack(fill='x');ttk.Label(head,text='小说人设管理',style='Title.TLabel').pack(side='left')
        ttk.Label(head,text='  ·  写作资料工作台',style='Muted.TLabel').pack(side='left')
        ttk.Button(head,text='备份',command=self.backup).pack(side='right',padx=3);ttk.Button(head,text='导出 JSON',command=self.export).pack(side='right',padx=3)
        nav=ttk.Frame(self.root,padding=(16,0,16,8));nav.pack(fill='x');self.nav={}
        for i,(key,label) in enumerate([('fixed','固定人设'),('dynamic','变动人设'),('relations','人物关系'),('graph','关系图谱'),('place','地点图鉴'),('beast','异兽图鉴'),('settings','设置')]):
            nav.columnconfigure(i,weight=1,uniform='tabs');b=ttk.Button(nav,text=label,command=lambda k=key:self.switch(k));b.grid(row=0,column=i,sticky='ew',padx=2);self.nav[key]=b
        self.body=ttk.Frame(self.root,padding=(16,0,16,8));self.body.pack(fill='both',expand=True)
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
        self.page=page;self.eid=None;self.render()
    def render(self):
        self.save_callback=None;self.job=None;self.loading=True
        for w in self.body.winfo_children():w.destroy()
        for k,b in self.nav.items():b.configure(style='Accent.TButton' if k==self.page else 'TButton')
        try:
            if self.page=='settings':self.settings()
            elif self.page in ('place','beast'):self.encyclopedia()
            else:self.characters_page()
        finally:self.loading=False
    def characters_page(self):
        left=ttk.Frame(self.body,padding=(4,6,10,6));left.pack(side='left',fill='y');left.configure(width=240)
        ttk.Label(left,text='人物列表',style='Field.TLabel').pack(anchor='w');self.query=tk.StringVar();ttk.Entry(left,textvariable=self.query,width=25).pack(fill='x',pady=6)
        self.group_var=tk.StringVar(value=self.grouping);g=ttk.Combobox(left,textvariable=self.group_var,values=['自定义分组','阵营','属性','姓名'],state='readonly');g.pack(fill='x',pady=(0,8));g.bind('<<ComboboxSelected>>',self.change_group)
        ttk.Button(left,text='＋ 新建人物',style='Accent.TButton',command=self.new_person).pack(fill='x',pady=(0,8))
        box=ttk.Frame(left);box.pack(fill='both',expand=True);self.tree=ttk.Treeview(box,show='tree',selectmode='browse',height=16);sc=ttk.Scrollbar(box,orient='vertical',command=self.tree.yview);sc.pack(side='right',fill='y');self.tree.configure(yscrollcommand=sc.set);self.tree.pack(side='left',fill='both',expand=True)
        self.people_count=ttk.Label(left,text='',style='Muted.TLabel');self.people_count.pack(anchor='w',pady=8)
        self.tree.bind('<<TreeviewSelect>>',self.pick_person);self.query.trace_add('write',lambda *_:self.fill_people());self.fill_people()
        self.right=ttk.Frame(self.body,padding=(12,6));self.right.pack(side='left',fill='both',expand=True)
        if self.cid is None and self.db.people():self.cid=self.db.people()[0]['id'];self.fill_people()
        self.person_detail()
    def change_group(self,e=None):self.grouping=self.group_var.get();self.db.set('grouping',self.grouping);self.fill_people()
    def fill_people(self):
        self.tree.delete(*self.tree.get_children());q=self.query.get().casefold().strip();people=self.db.people();groups={};count=0
        col={'自定义分组':'group_name','阵营':'faction','属性':'attribute'}.get(self.grouping)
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
        ttk.Label(self.right,text='  ·  '.join(r[k] for k in ('age','faction','attribute','group_name') if r[k]),style='Muted.TLabel').pack(anchor='w',pady=(3,10))
        if self.page=='fixed':self.fixed_page(r)
        elif self.page=='dynamic':self.version_page(self.right,'character',r['id'],self.db.fields('dynamic'))
        elif self.page=='relations':self.relations_page(r)
        else:self.graph_page(r)
        self.loading=False
    def fixed_page(self,r):
        f=ttk.Frame(self.right);f.pack(fill='x');meta={}
        fields=[('name','角色名'),('age','初登场年龄～结局年龄'),('faction','阵营'),('attribute','属性'),('group_name','人物分组')]
        for i,(k,label) in enumerate(fields):
            col=i%3;row=i//3*2;ttk.Label(f,text=label,style='Field.TLabel').grid(row=row,column=col,sticky='w',padx=5,pady=4);var=tk.StringVar(value=r[k]);meta[k]=var
            opts={'faction':'faction','attribute':'attribute','group_name':'group'}.get(k)
            w=ttk.Combobox(f,textvariable=var,values=self.db.options(opts)) if opts else ttk.Entry(f,textvariable=var)
            w.grid(row=row+1,column=col,sticky='ew',padx=5,pady=(0,9));f.columnconfigure(col,weight=1);var.trace_add('write',lambda *_:self.queue())
        scroll=Scroll(self.right,self.theme[0]);scroll.pack(fill='both',expand=True);form=Form(scroll.inner,self.db.fields('fixed'),self.theme,self.queue,2);form.set(parse(r['fixed']))
        baseline=[({k:v.get() for k,v in meta.items()},form.get())]
        def save():
            md={k:v.get().strip() for k,v in meta.items()};body=form.get()
            if not md['name']:raise ValueError('角色名不能为空')
            if (md,body)==baseline[0]:return
            self.db.update_person(r['id'],md,body);baseline[0]=(md,body);self.person_title.configure(text=md['name']);self.fill_people()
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
        bar=ttk.Frame(self.right);bar.pack(fill='x');mode=tk.StringVar(value='当前人物');ttk.Combobox(bar,textvariable=mode,values=['当前人物','全部人物'],state='readonly',width=14).pack(side='left');ttk.Label(bar,text='点击连线打开关系，点击节点切换人物。',style='Muted.TLabel').pack(side='left',padx=10)
        box=ttk.Frame(self.right);box.pack(fill='both',expand=True,pady=8);can=tk.Canvas(box,bg=self.theme[1],highlightthickness=0);y=ttk.Scrollbar(box,orient='vertical',command=can.yview);x=ttk.Scrollbar(box,orient='horizontal',command=can.xview);can.configure(xscrollcommand=x.set,yscrollcommand=y.set);x.pack(side='bottom',fill='x');y.pack(side='right',fill='y');can.pack(fill='both',expand=True)
        def draw(*_):
            can.delete('all');all_mode=mode.get()=='全部人物';ps=self.db.pairs(None if all_mode else r['id']);people={v['id']:v['name'] for v in self.db.people()};nodes=set(people) if all_mode else {r['id']};edges=[]
            for p in ps:
                nodes.update((p['a'],p['b']));vs=self.db.versions('pair',p['id']);edges.append((p,parse(vs[0]['body']).get('label','') if vs else '待填写'))
            size=max(600,math.ceil(110*len(nodes)/math.pi)+154 if all_mode else 115*max(5,len(nodes)//2));cx=cy=size/2;coords={}
            rest=sorted(nodes,key=lambda i:people[i]);radius=max(170,size/2-77)
            if not all_mode:coords[r['id']]=(cx,cy);rest.remove(r['id'])
            for i,n in enumerate(rest):
                angle=2*math.pi*i/max(1,len(rest))-math.pi/2;coords[n]=(cx+radius*math.cos(angle),cy+radius*math.sin(angle))
            def goto(cid):self.cid=cid;self.fill_people();self.person_detail()
            for p,label in edges:
                a,b=coords[p['a']],coords[p['b']];tag='edge'+str(p['id']);can.create_line(*a,*b,fill=self.theme[3],width=2,activewidth=5,tags=tag);mx,my=(a[0]+b[0])/2,(a[1]+b[1])/2
                if not all_mode or len(nodes)<15:can.create_text(mx,my,text=label,fill=self.theme[2],font=('Microsoft YaHei UI',9),tags=tag)
                can.tag_bind(tag,'<Button-1>',lambda e,pid=p['id']:self.open_relation(pid))
            for n,(px,py) in coords.items():
                tag='node'+str(n);fill=self.theme[4] if n==r['id'] else self.theme[5];can.create_oval(px-48,py-24,px+48,py+24,fill=fill,outline=self.theme[4],width=1,tags=tag);can.create_text(px,py,text=people[n],fill='#fff' if n==r['id'] else self.theme[2],width=92,font=('Microsoft YaHei UI',10,'bold'),tags=tag);can.tag_bind(tag,'<Button-1>',lambda e,cid=n:goto(cid))
            can.configure(scrollregion=(0,0,size,size));can.update_idletasks()
            can.xview_moveto(max(0,(cx-can.winfo_width()/2)/size));can.yview_moveto(max(0,(cy-can.winfo_height()/2)/size))
        mode.trace_add('write',draw);draw();can.bind('<MouseWheel>',lambda e:can.yview_scroll(-int(e.delta/120),'units'))
    def encyclopedia(self):
        kind=self.page;left=ttk.Frame(self.body,padding=(5,5,10,5));left.pack(side='left',fill='y');name='地点' if kind=='place' else '异兽';ttk.Label(left,text=name+'列表',style='Field.TLabel').pack(anchor='w');q=tk.StringVar();ttk.Entry(left,textvariable=q,width=26).pack(fill='x',pady=7);tree=ttk.Treeview(left,show='tree',height=18);tree.pack(fill='both',expand=True,pady=(4,0));right=ttk.Frame(self.body,padding=12);right.pack(side='left',fill='both',expand=True)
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
            if not self.eid:ttk.Label(right,text='新建或选择一个'+name+'图鉴。',style='Title.TLabel').pack(anchor='w');self.loading=False;return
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
        sc=Scroll(self.body,self.theme[0]);sc.pack(fill='both',expand=True);f=sc.inner;ttk.Label(f,text='选项与外观',style='Title.TLabel').pack(anchor='w',pady=8)
        color=ttk.Frame(f);color.pack(fill='x',pady=6)
        for name,palette in THEMES.items():
            b=tk.Button(color,text=name,command=lambda n=name:self.change_theme(n),bg=palette[4],fg='white',relief='flat',padx=14,pady=9,font=('Microsoft YaHei UI',10));b.pack(side='left',padx=4)
        ttk.Label(f,text='统一管理可选项（每行一个；已有角色使用的值仍会显示在下拉框）',style='Muted.TLabel').pack(anchor='w',pady=(12,2));opts=ttk.Frame(f);opts.pack(fill='x');of=Form(opts,[('faction','阵营'),('attribute','属性'),('group','人物分组')],self.theme,self.queue,3)
        of.set({k:'\n'.join(self.db.get('options:'+k,[])) for k in ('faction','attribute','group')});base=[of.get()]
        def save_opts():
            data=of.get()
            if data==base[0]:return
            for k,val in data.items():self.db.set('options:'+k,list(dict.fromkeys(x.strip() for x in val.splitlines() if x.strip())))
            base[0]=data
        self.save_callback=save_opts
        ttk.Label(f,text='自定义模板',style='Title.TLabel').pack(anchor='w',pady=(20,5));ttk.Label(f,text='添加、改名、排序、隐藏字段，不会删除既有字段内容。',style='Muted.TLabel').pack(anchor='w')
        selected=tk.StringVar(value='fixed');bar=ttk.Frame(f);bar.pack(fill='x',pady=7)
        for key,label in [('fixed','固定人设'),('dynamic','变动人设'),('place','地点图鉴'),('beast','异兽图鉴')]:ttk.Radiobutton(bar,text=label,value=key,variable=selected).pack(side='left',padx=(0,10))
        tree=ttk.Treeview(f,columns=('name','visible'),show='headings',height=8);tree.heading('name',text='字段名称');tree.heading('visible',text='显示');tree.column('visible',width=90,stretch=False);tree.pack(fill='x');buttons=ttk.Frame(f);buttons.pack(fill='x',pady=8)
        def refresh(*_):
            tree.delete(*tree.get_children())
            for i,field in enumerate(self.db.fields(selected.get(),True)):tree.insert('','end',iid=str(i),values=(field['label'],'显示' if field.get('visible',True) else '隐藏'))
        def modify(action):
            fields=self.db.fields(selected.get(),True);sel=tree.selection();i=int(sel[0]) if sel else None
            if action=='add':
                label=simpledialog.askstring('添加字段','字段名称',parent=self.root)
                if not label or not label.strip():return
                fields.append({'key':'custom_'+uuid.uuid4().hex,'label':label.strip(),'visible':True});i=len(fields)-1
            elif i is None:return
            elif action=='rename':
                label=simpledialog.askstring('修改字段名','字段名称',initialvalue=fields[i]['label'],parent=self.root)
                if not label or not label.strip():return
                fields[i]['label']=label.strip()
            elif action=='visible':fields[i]['visible']=not fields[i].get('visible',True)
            else:
                j=i+(-1 if action=='up' else 1)
                if j<0 or j>=len(fields):return
                fields[i],fields[j]=fields[j],fields[i];i=j
            self.db.set('template:'+selected.get(),fields);refresh();tree.selection_set(str(i));self.status.set('模板已保存，已有字段内容保留。')
        for action,label in [('add','＋ 添加'),('rename','改名'),('up','上移'),('down','下移'),('visible','显示／隐藏')]:ttk.Button(buttons,text=label,command=lambda a=action:modify(a)).pack(side='left',padx=3)
        selected.trace_add('write',refresh);refresh()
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

