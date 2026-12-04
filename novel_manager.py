"""小说人设管理 · Windows 本地写作档案工具。Python 3.10+ / Tk / SQLite。"""
from __future__ import annotations
import json, math, sqlite3, sys, tempfile, uuid, re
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

def check_project(path):
    """Recognize an existing Novel Manager database before opening it for writing."""
    path=Path(path).resolve()
    if not path.is_file():raise ValueError('项目文件不存在。')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    try:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'characters':{'id','name','age','faction','attribute','fixed'},'versions':{'character_id','version','effective','body','saved_at'},'pairs':{'id','a','b'},'pair_versions':{'pair_id','version','effective','body','saved_at'},'encyclopedia':{'id','kind','name','body','image_name','image_data'},'settings':{'key','value'}}
        if not {'characters','versions'}<=tables:raise ValueError('这不是小说人设管理项目。')
        for table,cols in required.items():
            if table in tables and not cols<={r[1] for r in c.execute('PRAGMA table_info('+table+')')}:raise ValueError('项目格式不兼容。')
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('项目数据库未通过完整性检查。')
    finally:c.close()
    return path

def read_project_index(path):
    try:
        data=json.loads(Path(path).read_text(encoding='utf-8'));return data if isinstance(data,dict) else {}
    except (OSError,ValueError):return {}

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
        if 'meta_extra' not in [r['name'] for r in self.conn.execute('PRAGMA table_info(characters)')]:
            self.conn.execute("ALTER TABLE characters ADD COLUMN meta_extra TEXT NOT NULL DEFAULT '{}'")
        for table in ('characters','encyclopedia'):
            if 'archived' not in [r['name'] for r in self.conn.execute('PRAGMA table_info('+table+')')]:self.conn.execute('ALTER TABLE '+table+' ADD COLUMN archived INTEGER NOT NULL DEFAULT 0')
        if 'hidden' not in [r['name'] for r in self.conn.execute('PRAGMA table_info(characters)')]:self.conn.execute('ALTER TABLE characters ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0')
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
        if all_fields:return fields
        visible=[x for x in fields if x.get('visible',True)]
        if key=='meta':
            for f in visible:
                if f.get('type')=='choice' and self.row('SELECT 1 FROM settings WHERE key=?',('folders:characters:'+f['key'],)):
                    f['options']=list(dict.fromkeys(f.get('options',[])+[' / '.join(p) for p in Folders(self,'characters',f['key']).all_paths()]))
        return visible
    def remove_field(self,template,index):
        fields=self.fields(template,True);field=fields[index]
        archived=self.get('removed:'+template,[]);archived.append(dict(field,index=index));fields.pop(index)
        with self.conn:
            for key,value in [('template:'+template,fields),('removed:'+template,archived)]:
                self.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,dump(value)))
    def restore_field(self,template,index):
        archived=self.get('removed:'+template,[]);field=archived.pop(index);fields=self.fields(template,True)
        position=field.pop('index',len(fields));fields.insert(min(position,len(fields)),field)
        with self.conn:
            for key,value in [('template:'+template,fields),('removed:'+template,archived)]:
                self.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,dump(value)))
        return field['key']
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
    def people(self,include_archived=False):return self.rows('SELECT * FROM characters '+('' if include_archived else 'WHERE archived=0 ')+'ORDER BY name')
    def person(self,cid):return self.row('SELECT * FROM characters WHERE id=?',(cid,))
    def create_person(self,name):return self.write('INSERT INTO characters(name) VALUES(?)',(name,))
    def update_person(self,cid,meta,data):
        row=self.person(cid);old=parse(row['fixed']);old.update(data);extra=parse(row['meta_extra'])
        core={k for k,_ in META};extra.update({k:v for k,v in meta.items() if k not in core})
        self.write('UPDATE characters SET name=?,age=?,faction=?,attribute=?,group_name=?,fixed=?,meta_extra=? WHERE id=?',
                   (*(meta.get(k,row[k]) for k,_ in META),dump(old),dump(extra),cid))
    def metadata(self,row):
        return dict(parse(row['meta_extra']),**{k:row[k] for k,_ in META})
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
    def pairs(self,cid=None,include_archived=False):
        sql='SELECT p.* FROM pairs p JOIN characters ca ON ca.id=p.a JOIN characters cb ON cb.id=p.b WHERE 1=1'
        if not include_archived:sql+=' AND ca.archived=0 AND cb.archived=0'
        if cid is not None:sql+=' AND (p.a=? OR p.b=?)'
        return self.rows(sql,() if cid is None else (cid,cid))
    def records(self,page,archived=False):
        if page=='characters':return self.rows('SELECT * FROM characters WHERE archived=? ORDER BY name',(int(archived),))
        return self.rows('SELECT * FROM encyclopedia WHERE kind=? AND archived=? ORDER BY name',(page,int(archived)))
    def archive_record(self,page,oid,archived=True):
        if page=='characters':self.write('UPDATE characters SET archived=? WHERE id=?',(int(archived),oid))
        else:self.write('UPDATE encyclopedia SET archived=? WHERE id=? AND kind=?',(int(archived),oid,page))
    def hide_person(self,oid,hidden=True):self.write('UPDATE characters SET hidden=? WHERE id=?',(int(hidden),oid))
    def backup(self,path):
        d=sqlite3.connect(path)
        try:self.conn.backup(d)
        finally:d.close()
    def export(self):
        people=[];pairs=[];entries=[]
        for r in self.people(True):people.append(dict(r,fixed=parse(r['fixed']),meta_extra=parse(r['meta_extra']),versions=[dict(v,body=parse(v['body'])) for v in self.versions('character',r['id'])]))
        for r in self.pairs(include_archived=True):pairs.append(dict(r,versions=[dict(v,body=parse(v['body'])) for v in self.versions('pair',r['id'])]))
        from base64 import b64encode
        for r in self.rows('SELECT * FROM encyclopedia'):
            d=dict(r,body=parse(r['body']));d['image_data']=b64encode(d['image_data']).decode() if d['image_data'] else None;entries.append(d)
        return {'format':'NovelManager 2','characters':people,'relationships':pairs,'encyclopedia':entries,'settings':{r['key']:json.loads(r['value']) for r in self.rows('SELECT * FROM settings')}}

class Folders:
    """Independent manual directories, or a live hierarchy bound to one metadata field."""
    def __init__(self,db,page,field=None):
        self.db=db;self.page=page;self.field=field;self.key='folders:'+page+(':'+field if field else '')
    @staticmethod
    def split(value):return tuple(s.strip() for s in re.split(r'[/／]',value) if s.strip())
    @staticmethod
    def valid_name(name):return bool(name.strip()) and not any(c in name for c in '/／')
    def state(self):return self.db.get(self.key,{'folders':[],'items':{}})
    def path(self,row):
        if self.field:return self.split(self.db.metadata(row).get(self.field,''))
        return tuple(self.state()['items'].get(str(row['id']),[]))
    def all_paths(self):
        paths={tuple(p) for p in self.state()['folders']}
        paths.update(self.path(r) for r in self.db.records(self.page)+self.db.records(self.page,True))
        return sorted({p[:i] for p in paths for i in range(1,len(p)+1)})
    def create(self,parent,name):
        name=name.strip()
        if not self.valid_name(name):raise ValueError('文件夹名称不能为空且不能包含斜杠。')
        path=tuple(parent)+(name,)
        if path in self.all_paths():raise ValueError('该文件夹已存在。')
        s=self.state();s['folders'].append(list(path));self.db.set(self.key,s);return path
    def _set_linked(self,oid,path):
        row=self.db.person(oid);value=' / '.join(path)
        self.db.update_person(oid,{self.field:value},{})
    def move_item(self,oid,dest):
        dest=tuple(dest);s=self.state()
        if dest and dest not in self.all_paths():raise ValueError('目标文件夹不存在。')
        if self.field:
            old=self.path(self.db.person(oid));self._set_linked(oid,dest)
            for path in (old,dest):
                if path and list(path) not in s['folders']:s['folders'].append(list(path))
            self.db.set(self.key,s)
        else:s['items'][str(oid)]=list(dest);self.db.set(self.key,s)
    def change_folder(self,source,dest):
        """Rename/reparent; descendants and linked values change together."""
        source,dest=tuple(source),tuple(dest)
        if not source or not dest or source==dest:return
        existing=set(self.all_paths())
        if dest[:len(source)]==source:raise ValueError('不能把文件夹移入自身或子文件夹。')
        if dest in existing:raise ValueError('目标文件夹已存在。')
        if dest[:-1] and dest[:-1] not in existing:raise ValueError('目标父文件夹不存在。')
        if not self.valid_name(dest[-1]):raise ValueError('文件夹名称无效。')
        def remap(p):
            p=tuple(p);return dest+p[len(source):] if p[:len(source)]==source else p
        s=self.state();s['folders']=[list(remap(p)) for p in s['folders']]
        if list(dest) not in s['folders']:s['folders'].append(list(dest))
        s['items']={k:list(remap(p)) for k,p in s['items'].items()}
        # All changes commit together; include archived records and configured dropdown values.
        with self.db.conn:
            if self.field:
                for row in self.db.records(self.page)+self.db.records(self.page,True):
                    old=self.path(row);new=remap(old)
                    if old!=new:
                        value=' / '.join(new)
                        if self.field in {k for k,_ in META}:self.db.conn.execute('UPDATE characters SET '+self.field+'=? WHERE id=?',(value,row['id']))
                        else:
                            extra=parse(row['meta_extra']);extra[self.field]=value;self.db.conn.execute('UPDATE characters SET meta_extra=? WHERE id=?',(dump(extra),row['id']))
                fields=self.db.fields('meta',True)
                for f in fields:
                    if f['key']==self.field and 'options' in f:
                        f['options']=list(dict.fromkeys(' / '.join(remap(self.split(v))) if remap(self.split(v))!=self.split(v) else v for v in f['options']))
                self.db.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('template:meta',dump(fields)))
            self.db.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(self.key,dump(s)))
            # Keep manual ordering references attached to the renamed subtree.
            key='order:'+self.key;order=self.db.get(key,[])
            if order:
                order=['f:'+dump(remap(parse(v[2:]))) if v.startswith('f:') else v for v in order]
                self.db.conn.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,dump(order)))
    def remove_empty(self,path):
        path=tuple(path)
        if any(self.path(r)[:len(path)]==path for r in self.db.records(self.page)+self.db.records(self.page,True)) or any(p[:len(path)]==path and p!=path for p in self.all_paths()):raise ValueError('请先移出文件夹内的条目及子文件夹。')
        s=self.state();s['folders']=[p for p in s['folders'] if tuple(p)!=path];self.db.set(self.key,s)

class Scroll(ttk.Frame):
    def __init__(self,parent,bg):
        super().__init__(parent);self.canvas=tk.Canvas(self,highlightthickness=0,bg=bg,yscrollincrement=18);self.scroll=ttk.Scrollbar(self,orient='vertical',command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set);self.canvas.pack(side='left',fill='both',expand=True);self.scroll.pack(side='right',fill='y')
        self.inner=ttk.Frame(self.canvas,padding=10);self.win=self.canvas.create_window((0,0),window=self.inner,anchor='nw')
        self.inner.bind('<Configure>',lambda e:self.sync_region())
        self.canvas.bind('<Configure>',self.resize)
        self.canvas.bind('<MouseWheel>',self.wheel);self.inner.bind('<MouseWheel>',self.wheel)
    def resize(self,e):
        self.canvas.itemconfigure(self.win,width=max(1,e.width));self.sync_region()
    def sync_region(self):
        # Tk centers a scroll region smaller than its viewport unless the region is padded.
        w=max(1,self.canvas.winfo_width());h=max(1,self.canvas.winfo_height());content=max(1,self.inner.winfo_reqheight(),self.inner.winfo_height());self.canvas.configure(scrollregion=(0,0,w,max(content,h)))
        if content<=h:self.canvas.yview_moveto(0)
    @staticmethod
    def containing(widget):
        while widget is not None:
            if isinstance(widget,Scroll):return widget
            widget=getattr(widget,'master',None)
        return None
    def wheel(self,e):
        start,end=self.canvas.yview()
        if e.delta>0 and start>0 or e.delta<0 and end<1:
            self.canvas.yview_scroll(-max(1,round(abs(e.delta)/120*3)) if e.delta>0 else max(1,round(abs(e.delta)/120*3)),'units')
        elif e.delta>0:self.canvas.yview_moveto(0)
        return 'break'

class Form:
    def __init__(self,parent,fields,theme,changed,columns=1):
        self.fields={};self.variables={};self.definitions={};self.changed=changed;self.loading=False;self.theme=theme
        for i,definition in enumerate(fields):
            spec=definition if isinstance(definition,dict) else dict(key=definition[0],label=definition[1],type='paragraph')
            key,label=spec['key'],spec['label'];self.definitions[key]=spec
            col=i%columns;row=i//columns*2
            heading=ttk.Frame(parent);heading.grid(row=row,column=col,sticky='ew',padx=6,pady=(8,3));ttk.Label(heading,text=label,style='Field.TLabel').pack(side='left')
            if spec.get('type','paragraph')=='paragraph':
                box=ttk.Frame(parent);box.grid(row=row+1,column=col,sticky='nsew',padx=6,pady=(0,5))
                t=tk.Text(box,wrap='word',height=3,undo=True,relief='flat',bd=0,padx=9,pady=7,bg=theme[1],fg=theme[2],insertbackground=theme[2],highlightthickness=1,highlightbackground=theme[5],highlightcolor=theme[4])
                bar=ttk.Scrollbar(box,orient='vertical',command=t.yview);bar.pack(side='right',fill='y');t.configure(yscrollcommand=bar.set);t.pack(side='left',fill='both',expand=True)
                ttk.Button(heading,text='展开',padding=(5,1),command=lambda w=t,l=label:self.expand(w,l)).pack(side='right')
                t.bind('<<Modified>>',lambda e,w=t:self.modified(w));t.bind('<Configure>',lambda e,w=t:self.schedule_height(w));t.bind('<MouseWheel>',lambda e,w=t:self.text_wheel(w,e));t.bind('<Control-Return>',lambda e,w=t,l=label:self.expand(w,l));t.bind('<Destroy>',lambda e,w=t:self.cancel_height(w));t.edit_modified(False)
            else:
                var=tk.StringVar();self.variables[key]=var
                t=ttk.Combobox(parent,textvariable=var,values=spec.get('options',[])) if spec.get('type')=='choice' else ttk.Entry(parent,textvariable=var)
                var.trace_add('write',lambda *_:self.changed() if not self.loading else None)
                t.grid(row=row+1,column=col,sticky='ew',padx=6,pady=(0,5))
            parent.columnconfigure(col,weight=1,uniform='form_columns')
            self.fields[key]=t
    def cancel_height(self,w):
        job=getattr(w,'_height_job',None)
        if job:
            try:w.after_cancel(job)
            except tk.TclError:pass
        w._height_job=None
    def schedule_height(self,w):
        self.cancel_height(w)
        if w.winfo_exists():w._height_job=w.after_idle(lambda:self.fit_height(w))
    def fit_height(self,w):
        w._height_job=None
        if not w.winfo_exists():return
        if w.winfo_width()<35:return
        try:
            wrapped=w.count('1.0','end-1c','displaylines');lines=(wrapped[0] if wrapped else 0)+1
            height=max(3,min(14,lines))
            if int(w.cget('height'))!=height:w.configure(height=height)
        except tk.TclError:pass
    def text_wheel(self,w,e):
        start,end=w.yview();direction=-1 if e.delta>0 else 1
        if (direction<0 and start>0.001) or (direction>0 and end<.999):
            w.yview_scroll(direction*max(1,round(abs(e.delta)/120*3)),'units');return 'break'
        sc=Scroll.containing(w)
        return sc.wheel(e) if sc else None
    def expand(self,w,label):
        if not w.winfo_exists():return 'break'
        readonly=str(w.cget('state'))=='disabled';win=tk.Toplevel(w);win.title(label);win.geometry('850x650');win.minsize(480,340);win.transient(w.winfo_toplevel());win.grab_set();f=ttk.Frame(win,padding=12);f.pack(fill='both',expand=True)
        box=ttk.Frame(f);box.pack(fill='both',expand=True);t=tk.Text(box,wrap='word',undo=True,relief='flat',padx=12,pady=10,bg=self.theme[1],fg=self.theme[2],insertbackground=self.theme[2]);bar=ttk.Scrollbar(box,orient='vertical',command=t.yview);bar.pack(side='right',fill='y');t.configure(yscrollcommand=bar.set);t.pack(side='left',fill='both',expand=True);t.insert('1.0',w.get('1.0','end-1c'));t.edit_reset();t.edit_modified(False)
        if readonly:t.configure(state='disabled')
        def sync(e=None):
            if not t.edit_modified():return
            t.edit_modified(False)
            if not readonly and w.winfo_exists():
                value=t.get('1.0','end-1c')
                if value!=w.get('1.0','end-1c'):w.delete('1.0','end');w.insert('1.0',value)
        t.bind('<<Modified>>',sync)
        def close():sync();win.destroy()
        ttk.Button(f,text='关闭' if readonly else '完成',command=close).pack(anchor='e',pady=(8,0));win.protocol('WM_DELETE_WINDOW',close);t.focus_set();return 'break'
    def modified(self,w):
        if w.edit_modified():
            w.edit_modified(False)
            self.schedule_height(w)
            if not self.loading:self.changed()
    def set(self,data,readonly=False):
        self.loading=True
        try:
            for k,t in self.fields.items():
                t.configure(state='normal')
                if isinstance(t,tk.Text):
                    t.delete('1.0','end');t.insert('1.0',data.get(k,''));t.edit_reset();t.edit_modified(False);t.configure(state='disabled' if readonly else 'normal');self.schedule_height(t)
                else:
                    self.variables[k].set(data.get(k,''))
                    spec=self.definitions[k]
                    if isinstance(t,ttk.Combobox):
                        t.configure(values=list(dict.fromkeys(spec.get('options',[])+[data.get(k,'')])) )
                        t.configure(state='disabled' if readonly else ('normal' if spec.get('allow_custom',True) else 'readonly'))
                    else:t.configure(state='readonly' if readonly else 'normal')
        finally:self.loading=False
    def get(self):return {k:(t.get('1.0','end-1c') if isinstance(t,tk.Text) else self.variables[k].get()).strip() for k,t in self.fields.items()}

def graph_layout(people,edges):
    """Deterministic, component-packed layout with spring attraction and collision avoidance."""
    nodes=sorted(people,key=lambda n:(people[n],n));adj={n:set() for n in nodes}
    for _,a,b,_ in edges:
        if a in adj and b in adj:adj[a].add(b);adj[b].add(a)
    remaining={n for n in nodes if adj[n]};components=[]
    while remaining:
        seed=max(remaining,key=lambda n:(len(adj[n]),-n));stack=[seed];remaining.remove(seed);group=[]
        while stack:
            n=stack.pop();group.append(n)
            for m in sorted(adj[n]):
                if m in remaining:remaining.remove(m);stack.append(m)
        components.append(group)
    blocks=[]
    for group in components:
        count=len(group);root=group[0];levels={root:0};queue=[root]
        for n in queue:
            for m in sorted(adj[n]):
                if m not in levels:levels[m]=levels[n]+1;queue.append(m)
        layers={}
        for n in queue:layers.setdefault(levels[n],[]).append(n)
        coords={}
        for level,members in layers.items():
            for i,n in enumerate(members):
                theta=2*math.pi*i/len(members)+level*.43;radius=level*170
                coords[n]=[math.cos(theta)*radius,math.sin(theta)*radius]
        # Spring layout: non-neighbors repel, connected nodes attract, and rectangular nodes cannot overlap.
        links=[(a,b) for a in group for b in adj[a] if a<b];iterations=150 if count<80 else 75 if count<250 else 30
        for step in range(iterations):
            forces={n:[0.,0.] for n in group};temperature=25*(1-step/iterations)+1
            for i,a in enumerate(group):
                x,y=coords[a]
                for b in group[i+1:]:
                    dx=x-coords[b][0];dy=y-coords[b][1];d=max(1,math.hypot(dx,dy))
                    if d<1.01:dx,dy,d=1.,0.,1.
                    force=min(150,30000/(d*d))*1.5
                    if abs(dx)<156 and abs(dy)<72:force+=max(0,72-min(abs(dx)*.46,abs(dy)))*.8
                    fx,fy=dx/d*force,dy/d*force;forces[a][0]+=fx;forces[a][1]+=fy;forces[b][0]-=fx;forces[b][1]-=fy
            for a,b in links:
                dx=coords[b][0]-coords[a][0];dy=coords[b][1]-coords[a][1];d=max(1,math.hypot(dx,dy));force=(d-180)*.12;fx,fy=dx/d*force,dy/d*force
                forces[a][0]+=fx;forces[a][1]+=fy;forces[b][0]-=fx;forces[b][1]-=fy
            for n in group:
                fx=forces[n][0]-coords[n][0]*.015;fy=forces[n][1]-coords[n][1]*.015;d=max(1,math.hypot(fx,fy));scale=min(1,temperature/d);coords[n][0]+=fx*scale;coords[n][1]+=fy*scale
        for _ in range(35):
            overlaps=0
            for i,a in enumerate(group):
                for b in group[i+1:]:
                    dx=coords[a][0]-coords[b][0];dy=coords[a][1]-coords[b][1];ox=150-abs(dx);oy=68-abs(dy)
                    if ox>0 and oy>0:
                        overlaps+=1;axis=0 if ox<oy else 1;delta=(ox if axis==0 else oy)/2+.5;sign=1 if (dx if axis==0 else dy)>=0 else -1;coords[a][axis]+=delta*sign;coords[b][axis]-=delta*sign
            if not overlaps:break
        # Small connected components benefit from a few discrete swaps after relaxation.
        if count<=40 and len(links)<=55:
            def orient(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
            pairs=[(a,b,c,d) for i,(a,b) in enumerate(links) for c,d in links[i+1:] if len({a,b,c,d})==4]
            def cost():
                cross=sum(orient(coords[a],coords[b],coords[c])*orient(coords[a],coords[b],coords[d])<0 and orient(coords[c],coords[d],coords[a])*orient(coords[c],coords[d],coords[b])<0 for a,b,c,d in pairs)
                length=sum(math.dist(coords[a],coords[b]) for a,b in links)
                return cross*650+length
            best=cost()
            for _ in range(3):
                changed=False
                for i,a in enumerate(group):
                    for b in group[i+1:]:
                        coords[a],coords[b]=coords[b],coords[a];score=cost()
                        if score+1<best:best=score;changed=True
                        else:coords[a],coords[b]=coords[b],coords[a]
                if not changed:break
        minx=min(p[0] for p in coords.values())-85;miny=min(p[1] for p in coords.values())-48;maxx=max(p[0] for p in coords.values())+85;maxy=max(p[1] for p in coords.values())+48
        blocks.append((maxx-minx,maxy-miny,{n:(p[0]-minx,p[1]-miny) for n,p in coords.items()}))
    blocks.sort(key=lambda b:b[0]*b[1],reverse=True);width=max([600]+[b[0] for b in blocks]+[math.sqrt(sum(b[0]*b[1] for b in blocks)*1.5)])
    result={};x=y=36;rowheight=0;maxright=0
    for w,h,coords in blocks:
        if x>36 and x+w>width+36:x=36;y+=rowheight+34;rowheight=0
        result.update({n:(px+x,py+y) for n,(px,py) in coords.items()});maxright=max(maxright,x+w);x+=w+34;rowheight=max(rowheight,h)
    bottom=y+rowheight;isolated=[n for n in nodes if not adj[n]];label=None
    if isolated:
        top=bottom+40 if blocks else 36;label=(36,top);cols=max(1,min(8,int(max(width,600)/160)))
        for i,n in enumerate(isolated):result[n]=(110+(i%cols)*160,top+55+(i//cols)*70)
    return result,label

class GraphView(ttk.Frame):
    """Zoom around the pointer; data coordinates remain stable during pan/zoom."""
    def __init__(self,parent,people,edges,selected,theme,on_person,on_relation,all_mode=False,positions=None,on_layout=None):
        super().__init__(parent);self.theme=theme;self.people=people;self.edges=edges;self.selected=selected
        self.on_person=on_person;self.on_relation=on_relation;self.scale=1.;self.all_mode=all_mode;self.on_layout=on_layout
        bar=ttk.Frame(self);bar.pack(fill='x')
        ttk.Button(bar,text='−',width=3,command=lambda:self.zoom(self.scale/1.2)).pack(side='left')
        self.percent=tk.StringVar(value='100%');ttk.Label(bar,textvariable=self.percent,width=6,anchor='center').pack(side='left')
        ttk.Button(bar,text='＋',width=3,command=lambda:self.zoom(self.scale*1.2)).pack(side='left')
        ttk.Button(bar,text='适应窗口',command=self.fit).pack(side='left',padx=5)
        ttk.Button(bar,text='100%',command=lambda:self.zoom(1.)).pack(side='left')
        ttk.Button(bar,text='自动布局',command=self.reset_layout).pack(side='left',padx=5)
        ttk.Label(bar,text='拖动人物调整位置 · 拖动空白平移',style='Muted.TLabel').pack(side='left',padx=8)
        box=ttk.Frame(self);box.pack(fill='both',expand=True,pady=8)
        self.can=tk.Canvas(box,bg=theme[1],highlightthickness=0)
        sy=ttk.Scrollbar(box,orient='vertical',command=self.can.yview);sx=ttk.Scrollbar(box,orient='horizontal',command=self.can.xview)
        sx.pack(side='bottom',fill='x');sy.pack(side='right',fill='y');self.can.pack(fill='both',expand=True)
        self.can.configure(xscrollcommand=sx.set,yscrollcommand=sy.set)
        self.coords,self.isolated_label=graph_layout(people,edges);self.manual_positions=dict(positions or {})
        for n,p in self.manual_positions.items():
            if int(n) in self.coords and len(p)==2:self.coords[int(n)]=tuple(p)
        self.can.bind('<MouseWheel>',lambda e:self.zoom(self.scale*(1.12 if e.delta>0 else 1/1.12),e.x,e.y))
        self.can.bind('<ButtonPress-1>',self.press);self.can.bind('<B1-Motion>',self.drag);self.can.bind('<ButtonRelease-1>',self.release)
        self.can.bind('<ButtonPress-2>',lambda e:self.can.scan_mark(e.x,e.y));self.can.bind('<B2-Motion>',lambda e:self.can.scan_dragto(e.x,e.y,gain=1))
        self.draw();self.after_idle(self.fit)
    def reset_layout(self):
        self.coords,self.isolated_label=graph_layout(self.people,self.edges);self.manual_positions={}
        if self.on_layout:self.on_layout({})
        self.fit()
    def content_bounds(self):
        pts=list(self.coords.values()) or [(0,0)]
        return (min(x for x,y in pts)-95,min(y for x,y in pts)-62,max(x for x,y in pts)+95,max(y for x,y in pts)+62)
    def draw(self):
        c=self.can;s=self.scale;c.delete('all');bg,panel,fg,muted,accent,soft=self.theme
        base=tkfont.nametofont('TkDefaultFont');family=base.actual('family');size=base.actual('size')
        if self.isolated_label:
            x,y=self.isolated_label;c.create_text(x*s,y*s,text='尚未建立关系',anchor='nw',fill=muted,font=(family,max(8,round(size*s))))
        for pid,a,b,label in self.edges:
            x,y=self.coords[a];xx,yy=self.coords[b];tag='edge:'+str(pid)
            focus=self.selected in (a,b);color=accent if focus else muted
            c.create_line(x*s,y*s,xx*s,yy*s,fill=color,width=max(1,(2.5 if focus else 1.4)*s),activewidth=max(4,4*s),tags=tag)
            if label and (focus or not self.all_mode or (len(self.edges)<=25 and s>=.55)):
                item=c.create_text((x+xx)*s/2,(y+yy)*s/2,text=label,fill=fg,font=(family,max(7,round((size-1)*s))),tags=tag);bbox=c.bbox(item)
                if bbox:
                    bgitem=c.create_rectangle(bbox[0]-3,bbox[1]-1,bbox[2]+3,bbox[3]+1,fill=panel,outline='',tags=tag);c.tag_lower(bgitem,item)
        for n,(x,y) in self.coords.items():
            tag='node:'+str(n);fill=accent if n==self.selected else soft
            c.create_rectangle((x-65)*s,(y-25)*s,(x+65)*s,(y+25)*s,fill=fill,outline=accent if n==self.selected else muted,width=max(1,s),tags=tag)
            c.create_text(x*s,y*s,text=self.people[n],fill='white' if n==self.selected else fg,width=124*s,font=(family,max(7,round(size*s)),'bold'),tags=tag)
        self.percent.set(f'{round(s*100)}%');c.update_idletasks();self.region()
    def region(self):
        w,h=self.can.winfo_width(),self.can.winfo_height();a,b,c,d=self.content_bounds();s=self.scale
        self.bounds=(a*s-w,b*s-h,c*s+w,d*s+h);self.can.configure(scrollregion=self.bounds)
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
        a,b,c,d=self.content_bounds();self.scale=max(.2,min(1.,max(100,w-30)/(c-a),max(100,h-30)/(d-b)));self.draw()
        self.move_to((a+c)*self.scale/2-w/2,(b+d)*self.scale/2-h/2)
    def press(self,e):
        self.start=(e.x,e.y);self.moved=False;self.can.scan_mark(e.x,e.y);self.drag_node=None
        current=self.can.find_withtag('current')
        for tag in self.can.gettags(current[0]) if current else ():
            if tag.startswith('node:'):self.drag_node=int(tag[5:]);self.drag_origin=self.coords[self.drag_node];break
    def drag(self,e):
        if abs(e.x-self.start[0])+abs(e.y-self.start[1])>4:self.moved=True
        if self.moved:
            if self.drag_node is not None:
                left,top=self.can.canvasx(0),self.can.canvasy(0);x,y=self.drag_origin;self.coords[self.drag_node]=(x+(e.x-self.start[0])/self.scale,y+(e.y-self.start[1])/self.scale);self.draw();self.move_to(left,top)
            else:self.can.scan_dragto(e.x,e.y,gain=1)
            self.can.configure(cursor='fleur')
    def release(self,e):
        self.can.configure(cursor='')
        if getattr(self,'moved',False):
            if self.drag_node is not None and self.on_layout:self.manual_positions[str(self.drag_node)]=list(self.coords[self.drag_node]);self.on_layout(self.manual_positions)
            return
        current=self.can.find_withtag('current')
        for tag in self.can.gettags(current[0]) if current else ():
            if tag.startswith('node:'):self.on_person(int(tag[5:]));break
            if tag.startswith('edge:'):self.on_relation(int(tag[5:]));break

class App:
    def __init__(self,root,db,project_index=None):
        self.root=root;self.db=db;self.cid=None;self.page='fixed';self.eid=None;self.job=None;self.save_callback=None;self.loading=False;self.selected_version=None
        self.project_index=Path(project_index) if project_index else None;self.recent_projects=read_project_index(self.project_index).get('recent',[]) if self.project_index else []
        if not isinstance(self.recent_projects,list):self.recent_projects=[]
        self.directory_context=None
        self.theme_name=db.get('theme','雾蓝');self.theme=THEMES.get(self.theme_name,THEMES['雾蓝']);self.grouping=db.get('list_grouping','姓名')
        self.active_page='characters';self.subpage='fixed';self.settings_scope=None;self.graph_mode='当前人物'
        self.person_list_state={};self.character_nav={}
        self.show_hidden_people=False
        root.title('小说人设管理');root.geometry('1400x900');root.minsize(1060,700);root.protocol('WM_DELETE_WINDOW',self.close)
        root.bind_all('<Button-1>',self.release_edit_focus,add='+')
        root.bind_all('<FocusIn>',self.remember_editor,add='+')
        root.bind_all('<MouseWheel>',self.scroll_wheel,add='+')
        root.bind('<Destroy>',self.cancel_pending_save,add='+')
        root.bind('<Control-Shift-N>',lambda e:self.new_project());root.bind('<Control-o>',lambda e:self.open_project());root.bind('<Control-s>',lambda e:self.flush())
        self.remember_project()
        self.build()
    def cancel_pending_save(self,event):
        if event.widget==self.root and self.job:
            try:self.root.after_cancel(self.job)
            except tk.TclError:pass
            self.job=None
    def scroll_wheel(self,e):
        if isinstance(e.widget,(tk.Text,ttk.Treeview,ttk.Combobox)):return
        sc=Scroll.containing(e.widget)
        if sc:return sc.wheel(e)
    def remember_editor(self,event):
        if isinstance(event.widget,(tk.Text,tk.Entry,ttk.Entry,ttk.Combobox)):self.last_editor=event.widget
    def release_edit_focus(self,event):
        """A blank surface ends editing, without intercepting controls or dialog input."""
        target=event.widget
        if not isinstance(target,(tk.Frame,ttk.Frame,tk.Label,ttk.Label,tk.Canvas,ttk.Treeview)):return
        if isinstance(target,tk.Canvas) and target.find_withtag('current'):return
        if isinstance(target,ttk.Treeview) and (target.identify_row(event.y) or target.identify_region(event.x,event.y) in ('heading','separator')):return
        try:focused=target.focus_get()
        except tk.TclError:return
        if not isinstance(focused,(tk.Text,tk.Entry,ttk.Entry,ttk.Combobox)):
            focused=getattr(self,'last_editor',None)
            if not focused or not focused.winfo_exists() or focused.winfo_toplevel()!=target.winfo_toplevel():return
        if isinstance(focused,tk.Text):focused.tag_remove('sel','1.0','end')
        elif isinstance(focused,(tk.Entry,ttk.Entry,ttk.Combobox)):focused.selection_clear()
        else:return
        target.winfo_toplevel().focus_set();self.last_editor=None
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
        self.make_icons();self.make_menu();self.root.title('小说人设管理 — '+self.project_name())
        workspace=ttk.Frame(self.root);workspace.pack(fill='both',expand=True)
        self.sidebar=ttk.Frame(workspace,width=164);self.sidebar.pack(side='left',fill='y');self.sidebar.pack_propagate(False)
        self.pagehost=ttk.Frame(workspace,padding=(0,0,14,8));self.pagehost.pack(side='left',fill='both',expand=True)
        self.status=tk.StringVar(value='自动保存已启用');ttk.Label(self.root,textvariable=self.status,style='Muted.TLabel',padding=(16,6)).pack(fill='x')
        self.render()
    def make_icons(self):
        # Transparent pixel icons remain distinguishable with every theme, including empty folders.
        folder=tk.PhotoImage(master=self.root,width=18,height=16);folder.put('#C68A31',to=(1,3,8,6));folder.put('#C68A31',to=(1,5,17,15));folder.put('#F1C46E',to=(2,6,16,14));folder.put('#DCA54D',to=(2,6,16,8))
        record=tk.PhotoImage(master=self.root,width=18,height=16);record.put(self.theme[4],to=(4,1,14,15));record.put(self.theme[1],to=(5,2,13,14));record.put(self.theme[3],to=(6,5,12,6));record.put(self.theme[3],to=(6,8,12,9));record.put(self.theme[3],to=(6,11,10,12));self.folder_icon=folder;self.record_icon=record
    def project_name(self):return '默认项目' if self.db.path.stem=='characters' else self.db.path.stem
    def remember_project(self):
        path=str(self.db.path.resolve());self.recent_projects=[path]+[p for p in self.recent_projects if isinstance(p,str) and p!=path];self.recent_projects=self.recent_projects[:10]
        if self.project_index:
            try:
                temp=self.project_index.with_suffix('.tmp');temp.write_text(dump({'last':path,'recent':self.recent_projects}),encoding='utf-8');temp.replace(self.project_index)
            except OSError:pass
    def new_project(self):
        p=filedialog.asksaveasfilename(parent=self.root,title='新建小说项目',initialfile='新项目.sqlite3',defaultextension='.sqlite3',filetypes=[('小说项目','*.sqlite3')]);
        if p:self.switch_project(p,True)
    def open_project(self):
        p=filedialog.askopenfilename(parent=self.root,title='打开小说项目',filetypes=[('小说项目','*.sqlite3 *.db'),('所有文件','*.*')]);
        if p:self.switch_project(p)
    def switch_project(self,path,create=False):
        path=Path(path).resolve()
        if not self.flush():return False
        if path==self.db.path.resolve():
            if create:messagebox.showerror('无法新建','当前项目已存在。',parent=self.root);return False
            return True
        try:
            if create and path.exists():raise ValueError('该文件已存在。请选择新的项目名称。')
            if not create:check_project(path)
            new_db=DB(path)
        except (ValueError,OSError,sqlite3.Error) as error:messagebox.showerror('无法打开项目',str(error),parent=self.root);return False
        old=self.db;self.db=new_db;old.conn.close();self.cid=None;self.eid=None;self.save_callback=None;self.job=None;self.selected_version=None;self.active_page='characters';self.page=self.subpage='fixed';self.settings_scope=None;self.person_list_state={};self.show_hidden_people=False;self.graph_mode='当前人物';self.grouping=new_db.get('list_grouping','姓名');self.theme_name=new_db.get('theme','雾蓝');self.theme=THEMES.get(self.theme_name,THEMES['雾蓝']);self.last_editor=None
        self.remember_project();self.build();self.status.set('已打开项目 · '+self.project_name());return True
    def edit_menu_action(self,action):
        focused=self.root.focus_get()
        if not isinstance(focused,(tk.Text,tk.Entry,ttk.Entry,ttk.Combobox)):
            focused=getattr(self,'last_editor',None)
        if not focused or not focused.winfo_exists():return
        try:
            if action in ('undo','redo'):
                if isinstance(focused,tk.Text):getattr(focused,'edit_'+action)()
            elif action=='all':
                if isinstance(focused,tk.Text):focused.tag_add('sel','1.0','end-1c')
                else:focused.selection_range(0,'end')
            else:focused.event_generate({'cut':'<<Cut>>','copy':'<<Copy>>','paste':'<<Paste>>'}[action])
        except tk.TclError:pass
    def make_menu(self):
        menubar=tk.Menu(self.root);self.menubar=menubar;self.root.configure(menu=menubar)
        file=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='文件',menu=file)
        file.add_command(label='新建项目…',accelerator='Ctrl+Shift+N',command=self.new_project);file.add_command(label='打开项目…',accelerator='Ctrl+O',command=self.open_project)
        recent=tk.Menu(file,tearoff=False);file.add_cascade(label='最近打开',menu=recent)
        for p in self.recent_projects:
            if Path(p).is_file():recent.add_command(label=Path(p).stem+' — '+p,command=lambda p=p:self.switch_project(p))
        file.add_separator();file.add_command(label='保存当前编辑',accelerator='Ctrl+S',command=self.flush);file.add_command(label='备份项目…',command=self.backup);file.add_command(label='导出 JSON…',command=self.export);file.add_separator();file.add_command(label='退出',command=self.close)
        edit=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='编辑',menu=edit)
        for action,label,shortcut in [('undo','撤销','Ctrl+Z'),('redo','重做','Ctrl+Y'),('cut','剪切','Ctrl+X'),('copy','复制','Ctrl+C'),('paste','粘贴','Ctrl+V'),('all','全选','Ctrl+A')]:edit.add_command(label=label,accelerator=shortcut,command=lambda a=action:self.edit_menu_action(a))
        view=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='视图',menu=view);themes=tk.Menu(view,tearoff=False);view.add_cascade(label='主题',menu=themes)
        for name in THEMES:themes.add_command(label=name,command=lambda n=name:self.change_theme(n))
        view.add_command(label='全局设置',command=lambda:self.switch('settings'));view.add_command(label='页面设置',command=lambda:self.switch('page_settings'))
        nav=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='导航',menu=nav)
        def fill_nav():
            nav.delete(0,'end')
            for key,label in [('fixed','固定人设'),('dynamic','变动人设'),('relations','人物关系'),('graph','关系图谱')]:nav.add_command(label=label,command=lambda k=key:self.switch(k))
            nav.add_separator()
            for p in self.db.pages():
                if p['id']!='characters' and p.get('visible',True):nav.add_command(label=p['name'],command=lambda k=p['id']:self.switch(k))
        nav.configure(postcommand=fill_nav)
        items=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='条目',menu=items)
        def fill_items():
            items.delete(0,'end');ctx=self.directory_context
            for a,l in [('new','新建条目'),('folder','新建目录'),('rename','重命名'),('up','上移'),('down','下移'),('move','移动到…'),('delete','删除'),('trash','回收站')]:
                items.add_command(label=l,state='normal' if ctx else 'disabled',command=lambda a=a,ctx=ctx:self.directory_action(ctx[0],ctx[1],a,*ctx[2:]) if ctx else None)
        items.configure(postcommand=fill_items)
        project=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='项目',menu=project);project.add_command(label='项目路径',command=lambda:messagebox.showinfo('当前项目',str(self.db.path.resolve()),parent=self.root));project.add_command(label='项目页面设置',command=lambda:self.switch('settings'))
        helpmenu=tk.Menu(menubar,tearoff=False);menubar.add_cascade(label='帮助',menu=helpmenu);helpmenu.add_command(label='关于小说人设管理',command=lambda:messagebox.showinfo('小说人设管理','小说人设管理 · 本地写作资料工具\n每个项目独立保存，编辑内容自动保存。',parent=self.root))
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
        detail_pages=('fixed','dynamic','relations')
        if self.active_page=='characters' and self.settings_scope is None and self.page in detail_pages:
            if page in detail_pages and self.meta_schema_signature==self.metadata_schema():
                self.subpage=self.page=page
                for key,button in self.character_nav.items():button.configure(style='Accent.TButton' if key==page else 'TButton')
                self.fill_people();self.person_detail();return
            self.remember_person_list()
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
        self.save_callback=None;self.job=None;self.loading=True;self.directory_context=None
        for w in self.pagehost.winfo_children():w.destroy()
        self.sidebar_view()
        bar=ttk.Frame(self.pagehost,padding=(12,8));bar.pack(fill='x')
        ttk.Label(bar,text='全局设置' if self.settings_scope=='global' else self.page_name(),style='Field.TLabel').pack(side='left')
        if self.settings_scope:
            ttk.Button(bar,text='返回资料',command=lambda:self.switch(self.subpage if self.active_page=='characters' else self.active_page)).pack(side='right')
        else:ttk.Button(bar,text='页面设置',command=lambda:self.switch('page_settings')).pack(side='right')
        if self.active_page=='characters' and self.settings_scope is None:
            nav=ttk.Frame(self.pagehost,padding=(8,2,8,10));nav.pack(fill='x')
            self.character_nav={}
            for i,(k,l) in enumerate([('fixed','固定人设'),('dynamic','变动人设'),('relations','人物关系'),('graph','关系图谱')]):
                nav.columnconfigure(i,weight=1,uniform='tabs');button=ttk.Button(nav,text=l,style='Accent.TButton' if k==self.page else 'TButton',command=lambda k=k:self.switch(k));button.grid(row=0,column=i,sticky='ew',padx=3);self.character_nav[k]=button
        self.body=ttk.Frame(self.pagehost);self.body.pack(fill='both',expand=True)
        try:
            if self.settings_scope=='global':self.settings()
            elif self.settings_scope=='page':self.page_settings()
            elif self.active_page!='characters':self.encyclopedia()
            elif self.page=='graph':self.graph_workspace()
            else:self.characters_page()
        finally:self.loading=False
    def characters_page(self):
        left=ttk.Frame(self.body,padding=(4,6,10,6));left.pack(side='left',fill='y');left.configure(width=240)
        ttk.Label(left,text='人物列表',style='Field.TLabel').pack(anchor='w');self.query=tk.StringVar(value=self.person_list_state.get('query',''));ttk.Entry(left,textvariable=self.query,width=25).pack(fill='x',pady=6)
        self.meta_schema_signature=self.metadata_schema();self.group_fields={'姓名':None,'自定义目录':'@folders'}
        for field in self.db.fields('meta'):
            if field['key']=='name' or field.get('type')=='paragraph':continue
            label=field['label'];label=label if label not in self.group_fields else label+'（字段）'
            while label in self.group_fields:label+='·'
            self.group_fields[label]=field['key']
        key=self.db.get('list_grouping_key',{'阵营':'faction','属性':'attribute','列表分类':'group_name'}.get(self.grouping))
        self.grouping=next((label for label,k in self.group_fields.items() if k==key),'姓名')
        self.group_var=tk.StringVar(value=self.grouping);g=ttk.Combobox(left,textvariable=self.group_var,values=list(self.group_fields),state='readonly');g.pack(fill='x',pady=(0,8));g.bind('<<ComboboxSelected>>',self.change_group)
        self.directory_toolbar(left,'characters',self.new_person,self.fill_people,self.reload_person)
        box=ttk.Frame(left);box.pack(fill='both',expand=True);self.tree=ttk.Treeview(box,show='tree',selectmode='browse',height=16);sc=ttk.Scrollbar(box,orient='vertical',command=self.tree.yview);sc.pack(side='right',fill='y');self.tree.configure(yscrollcommand=sc.set);self.tree.pack(side='left',fill='both',expand=True)
        bottom=ttk.Frame(left);bottom.pack(fill='x',pady=8);self.people_count=ttk.Label(bottom,text='',style='Muted.TLabel');self.people_count.pack(side='left');self.hidden_button=ttk.Button(bottom,text='已隐藏',command=self.toggle_hidden_people);self.hidden_button.pack(side='right')
        self.tree.bind('<<TreeviewSelect>>',self.pick_person);self.query.trace_add('write',lambda *_:self.fill_people());self.fill_people()
        self.bind_directory(self.tree,'characters',self.new_person,self.fill_people,self.reload_person)
        self.right=ttk.Frame(self.body,padding=(12,6));self.right.pack(side='left',fill='both',expand=True)
        if self.cid is None and self.db.people():self.cid=self.db.people()[0]['id'];self.fill_people()
        if self.person_list_state.get('grouping')==self.grouping:
            for iid,path in self.tree.folder_paths.items():self.tree.item(iid,open=self.person_list_state.get('expanded',{}).get(path,True))
            if 'position' in self.person_list_state:self.tree.yview_moveto(self.person_list_state['position'])
        self.person_detail()
    def metadata_schema(self):return tuple((f['key'],f['label'],f.get('type')) for f in self.db.fields('meta'))
    def remember_person_list(self):
        tree=getattr(self,'tree',None)
        if tree is None or not tree.winfo_exists():return
        self.person_list_state={'query':self.query.get(),'grouping':self.grouping,'expanded':{path:bool(tree.item(iid,'open')) for iid,path in tree.folder_paths.items()},'position':tree.yview()[0]}
    def change_group(self,e=None):self.grouping=self.group_var.get();self.db.set('list_grouping',self.grouping);self.db.set('list_grouping_key',self.group_fields.get(self.grouping));self.fill_people()
    def fill_people(self):
        q=self.query.get().casefold().strip();people=self.db.people();matches=[];fields=self.db.fields('meta') if q else []
        hidden=sum(bool(r['hidden']) for r in people);people=[r for r in people if bool(r['hidden'])==self.show_hidden_people]
        for r in people:
            md=self.db.metadata(r)
            if not q or q in ' '.join([r['name']]+[str(md.get(f['key'],'')) for f in fields]+[str(v) for v in parse(r['fixed']).values()]).casefold():matches.append(r)
        self.fill_directory(self.tree,self.folder_manager('characters'),matches,self.cid,bool(q));self.people_count.configure(text=f'{len(matches)} / {len(people)} 人物');self.hidden_button.configure(text='返回人物' if self.show_hidden_people else f'已隐藏 ({hidden})')
    def toggle_hidden_people(self):
        if not self.flush():return
        self.show_hidden_people=not self.show_hidden_people;self.tree.selection_remove(*self.tree.selection());self.fill_people()
    def reload_person(self):
        if self.cid and self.db.person(self.cid)['archived']:self.cid=None
        self.fill_people();self.person_detail()
    def pick_person(self,e=None):
        sel=self.tree.selection()
        if not sel or not sel[0].startswith('p'):return
        cid=int(sel[0][1:])
        if cid==self.cid or not self.flush():return
        self.cid=cid;self.person_detail()
    def new_person(self):
        if not self.flush():return
        manager=self.folder_manager('characters');dest=self.selected_folder(self.tree)
        name=simpledialog.askstring('新建人物','角色名',parent=self.root)
        if not name or not name.strip():return
        try:self.cid=self.db.create_person(name.strip())
        except sqlite3.IntegrityError:messagebox.showerror('人物已存在','请使用不同的角色名。');return
        if manager and dest:manager.move_item(self.cid,dest)
        self.show_hidden_people=False
        self.tree.selection_remove(*self.tree.selection());self.query.set('');self.fill_people();self.person_detail()
    def folder_manager(self,page):
        if page!='characters':return Folders(self.db,page)
        key=self.group_fields.get(self.grouping)
        return Folders(self.db,page,None if key=='@folders' else key) if key else None
    def selected_folder(self,tree):
        sel=tree.selection()
        if not sel:return ()
        return getattr(tree,'folder_paths',{}).get(sel[0],getattr(tree,'folder_paths',{}).get(tree.parent(sel[0]),()))
    def fill_directory(self,tree,manager,rows,selected,filtering=False):
        previous={p:bool(tree.item(i,'open')) for i,p in getattr(tree,'folder_paths',{}).items() if tree.exists(i)}
        selected_folder=getattr(tree,'folder_paths',{}).get(tree.selection()[0]) if tree.selection() else None
        position=tree.yview()[0];paths=[];records=[(r['id'],r['name'],manager.path(r) if manager else ()) for r in rows]
        if manager:
            paths=manager.all_paths() if not filtering else sorted({p[:i] for _,_,p in records for i in range(1,len(p)+1)})
        order_key='order:'+manager.key if manager else 'order:characters:flat';order=self.db.get(order_key,[]);tree.order_key=order_key
        signature=(tuple(paths),tuple(records),tuple(order),order_key)
        if getattr(tree,'directory_signature',None)==signature:
            if selected and tree.exists('p'+str(selected)) and selected_folder is None and tree.selection()!=('p'+str(selected),):tree.selection_set('p'+str(selected))
            return
        tree.directory_signature=signature;tree.delete(*tree.get_children());tree.folder_paths={};folders={}
        children={};rank={token:i for i,token in enumerate(order)}
        for p in paths:children.setdefault(p[:-1],[]).append(('f:'+dump(p),p[-1],p))
        for oid,name,path in records:children.setdefault(path,[]).append(('p:'+str(oid),name,None))
        tree.order_tokens={}
        def add_children(path,parent):
            for token,name,folder in sorted(children.get(path,[]),key=lambda entry:rank.get(entry[0],len(rank))):
                if folder is not None:
                    iid='g'+str(len(folders));folders[folder]=iid;tree.folder_paths[iid]=folder;tree.insert(parent,'end',iid=iid,text=name,image=self.folder_icon,open=previous.get(folder,True));tree.order_tokens[iid]=token;add_children(folder,iid)
                else:
                    iid='p'+token[2:];tree.insert(parent,'end',iid=iid,text=name,image=self.record_icon);tree.order_tokens[iid]=token
        add_children((),'')
        if selected_folder in folders:tree.selection_set(folders[selected_folder])
        elif selected and tree.exists('p'+str(selected)):tree.selection_set('p'+str(selected))
        if not filtering:tree.yview_moveto(position)
    def persist_order(self,tree,tokens):
        old=self.db.get(tree.order_key,[]);chosen=set(tokens);positions=[i for i,t in enumerate(old) if t in chosen];at=min(positions) if positions else len(old)
        rest=[t for t in old if t not in chosen];at=min(at,len(rest));self.db.set(tree.order_key,rest[:at]+tokens+rest[at:])
    def shift_order(self,tree,iid,direction,refresh):
        if not iid or not tree.exists(iid):return
        siblings=list(tree.get_children(tree.parent(iid)));i=siblings.index(iid);j=i+direction
        if not 0<=j<len(siblings):return
        siblings[i],siblings[j]=siblings[j],siblings[i];self.persist_order(tree,[tree.order_tokens[k] for k in siblings]);refresh()
    def directory_toolbar(self,parent,page,create,refresh,reload):
        bar=ttk.Frame(parent);bar.pack(fill='x',pady=(0,5))
        ttk.Label(bar,text='右键管理 · 拖动排序',style='Muted.TLabel').pack(side='left')
        ttk.Button(bar,text='回收站',command=lambda:self.directory_action(page,self.directory_tree,'trash',create,refresh,reload)).pack(side='right')
    def bind_directory(self,tree,page,create,refresh,reload):
        self.directory_tree=tree;self.directory_context=(page,tree,create,refresh,reload)
        tree.tag_configure('drop_target',background=self.theme[5],foreground=self.theme[2])
        def menu(e):
            iid=tree.identify_row(e.y)
            if iid:tree.selection_set(iid);tree.focus(iid)
            else:tree.selection_remove(*tree.selection())
            m=tk.Menu(tree,tearoff=False)
            is_folder=iid in getattr(tree,'folder_paths',{})
            for a,l in [('new','新建人物' if page=='characters' else '新建条目'),('folder','新建子目录' if is_folder else '新建目录'),('rename','重命名'),('up','上移'),('down','下移'),('move','移动到…'),('delete','删除'),('reset_order','恢复默认排序'),('trash','回收站')]:m.add_command(label=l,command=lambda a=a:self.directory_action(page,tree,a,create,refresh,reload,iid),state='normal' if iid or a in ('new','folder','trash','reset_order') else 'disabled')
            m.tk_popup(e.x_root,e.y_root);m.grab_release()
        drag={}
        def cleanup():
            glow=drag.get('target')
            if glow and tree.winfo_exists() and tree.exists(glow):tree.item(glow,tags=tuple(t for t in tree.item(glow,'tags') if t!='drop_target'))
            ghost=drag.get('ghost')
            if ghost and ghost.winfo_exists():ghost.destroy()
            if tree.winfo_exists():tree.configure(cursor='')
            drag.clear()
        def start(e):
            cleanup();iid=tree.identify_row(e.y)
            if not iid:tree.selection_remove(*tree.selection());return
            if tree.identify_element(e.x,e.y).endswith('indicator'):return
            drag.update(iid=iid,x=e.x,y=e.y,path=getattr(tree,'folder_paths',{}).get(iid),label=tree.item(iid,'text'),token=tree.order_tokens.get(iid))
        def destination(e):
            if not (0<=e.x<tree.winfo_width() and 0<=e.y<tree.winfo_height()):return None,None,None
            iid=tree.identify_row(e.y);paths=getattr(tree,'folder_paths',{})
            if not iid:return '',(),'into' if self.folder_manager(page) else 'end'
            if iid==drag.get('iid'):return None,None,None
            bbox=tree.bbox(iid);fraction=(e.y-bbox[1])/max(1,bbox[3]) if bbox else .5
            action='into' if iid in paths and .25<=fraction<=.75 else ('before' if fraction<.5 else 'after')
            path=paths[iid] if action=='into' else paths.get(tree.parent(iid),());source=drag.get('path')
            if source and path[:len(source)]==source:return None,None,None
            return iid,path,action
        def motion(e):
            if not drag.get('iid'):return
            if not drag.get('ghost'):
                if abs(e.x-drag['x'])+abs(e.y-drag['y'])<8:return
                ghost=tk.Toplevel(tree);ghost.overrideredirect(True);ghost.attributes('-topmost',True)
                try:ghost.attributes('-alpha',.88)
                except tk.TclError:pass
                ghost.configure(bg=self.theme[4]);label=tk.Label(ghost,text=drag['label'],bg=self.theme[4],fg='white',padx=12,pady=6,font=self.font,anchor='w');label.pack();drag.update(ghost=ghost,ghost_label=label)
            target,path,action=destination(e);prior=drag.get('target')
            if prior!=target:
                if prior and tree.exists(prior):tree.item(prior,tags=tuple(t for t in tree.item(prior,'tags') if t!='drop_target'))
                if target and tree.exists(target):tree.item(target,tags=tuple(dict.fromkeys(tuple(tree.item(target,'tags'))+('drop_target',))))
                drag['target']=target
            if action in ('before','after'):hint=('放在前面：' if action=='before' else '放在后面：')+tree.item(target,'text')
            elif action=='end':hint='移至列表末尾'
            else:hint='移至 '+(' / '.join(path) if path else '根目录') if path is not None else '不可放置'
            drag['ghost_label'].configure(text=drag['label']+'\n'+hint,bg=self.theme[4] if path is not None else self.theme[3]);drag['ghost'].geometry(f'+{e.x_root+15}+{e.y_root+15}')
            tree.configure(cursor='fleur' if path is not None else 'X_cursor')
            if 0<=e.x<tree.winfo_width():
                if 0<=e.y<20:tree.yview_scroll(-1,'units')
                elif tree.winfo_height()-20<e.y<tree.winfo_height():tree.yview_scroll(1,'units')
            return 'break'
        def end(e):
            source=drag.get('iid');target,dest,action=destination(e);path=drag.get('path');moved=bool(drag.get('ghost'));manager=self.folder_manager(page)
            token=drag.get('token');target_token=tree.order_tokens.get(target);parent=tree.parent(target) if target and target in tree.order_tokens else '';siblings=[tree.order_tokens[k] for k in tree.get_children(parent)];cleanup()
            if not moved or not source or not token or dest is None:return
            if not self.flush():return
            try:
                if manager:
                    if source.startswith('p') and manager.path(self.db.person(int(source[1:])) if page=='characters' else self.db.row('SELECT * FROM encyclopedia WHERE id=?',(int(source[1:]),)))!=dest:manager.move_item(int(source[1:]),dest)
                    elif path and path[:-1]!=dest:manager.change_folder(path,dest+(path[-1],));token='f:'+dump(dest+(path[-1],))
                if action in ('before','after','end'):
                    tokens=[t for t in siblings if t!=token]
                    i=tokens.index(target_token)+(action=='after') if target_token in tokens else len(tokens);tokens.insert(i,token);self.persist_order(tree,tokens)
                reload()
            except (ValueError,sqlite3.Error) as err:messagebox.showerror('无法移动',str(err),parent=self.root)
            return 'break'
        tree.bind('<Button-3>',menu);tree.bind('<ButtonPress-1>',start,add='+');tree.bind('<B1-Motion>',motion,add='+');tree.bind('<ButtonRelease-1>',end,add='+');tree.bind('<Escape>',lambda e:cleanup());tree.bind('<Destroy>',lambda e:cleanup() if e.widget==tree else None,add='+')
    def directory_action(self,page,tree,action,create,refresh,reload,context_iid=None):
        original_path=getattr(tree,'folder_paths',{}).get(context_iid) if context_iid is not None else None
        if not self.flush():return
        if context_iid is not None:
            iid=next((i for i,p in getattr(tree,'folder_paths',{}).items() if p==original_path),'') if original_path is not None else context_iid
            if iid and tree.exists(iid):tree.selection_set(iid)
            else:tree.selection_remove(*tree.selection())
        if action=='new':create();return
        if action=='trash':self.record_trash(page,refresh,reload);return
        if action=='reset_order':self.db.set(tree.order_key,[]);refresh();return
        manager=self.folder_manager(page);sel=tree.selection();iid=sel[0] if sel else '';path=getattr(tree,'folder_paths',{}).get(iid);record=int(iid[1:]) if iid.startswith('p') else None
        try:
            if action in ('up','down'):self.shift_order(tree,iid,-1 if action=='up' else 1,refresh);return
            if action=='folder':
                if not manager:
                    self.group_var.set('自定义目录');self.change_group();manager=self.folder_manager(page)
                name=simpledialog.askstring('新建目录','目录名称',parent=self.root)
                if name:manager.create(self.selected_folder(tree),name);refresh()
            elif action=='rename' and path and manager:
                name=simpledialog.askstring('目录改名','新名称',initialvalue=path[-1],parent=self.root)
                if name:manager.change_folder(path,path[:-1]+(name.strip(),));reload()
            elif action=='rename' and record is not None:
                row=self.db.person(record) if page=='characters' else self.db.row('SELECT * FROM encyclopedia WHERE id=? AND kind=?',(record,page))
                name=simpledialog.askstring('重命名','新名称',initialvalue=row['name'],parent=self.root)
                if name and name.strip():
                    if page=='characters':self.db.update_person(record,{'name':name.strip()},{})
                    else:self.db.write('UPDATE encyclopedia SET name=? WHERE id=? AND kind=?',(name.strip(),record,page))
                    reload()
            elif action=='move' and manager and (record is not None or path):
                self.choose_folder(manager,lambda dest:self.perform_move(manager,record,path,dest,reload),path)
            elif action=='delete':
                if record is not None:self.db.archive_record(page,record);reload();self.status.set('条目已移入回收站。')
                elif path and manager:manager.remove_empty(path);refresh()
            elif action=='move' and not manager:self.status.set('请先选择自定义目录或关联字段。')
        except (ValueError,sqlite3.Error) as err:messagebox.showerror('操作未完成',str(err),parent=self.root)
    def perform_move(self,manager,record,path,dest,reload):
        try:
            if record is not None:manager.move_item(record,dest)
            elif path:manager.change_folder(path,dest+(path[-1],))
            reload();return True
        except ValueError as e:messagebox.showerror('无法移动',str(e),parent=self.root);return False
    def choose_folder(self,manager,callback,exclude=None):
        win=tk.Toplevel(self.root);win.title('移动到目录');win.geometry('480x460');win.transient(self.root);win.grab_set();tree=ttk.Treeview(win,show='tree',selectmode='browse');tree.pack(fill='both',expand=True,padx=12,pady=12)
        tree.insert('','end',iid='root',text='根目录',open=True);paths={'root':()};ids={(): 'root'}
        for path in manager.all_paths():
            if exclude and path[:len(exclude)]==exclude:continue
            iid='g'+str(len(ids));ids[path]=iid;paths[iid]=path;tree.insert(ids[path[:-1]],'end',iid=iid,text=path[-1],open=True)
        tree.selection_set('root')
        def move():
            if tree.selection() and callback(paths[tree.selection()[0]]):win.destroy()
        ttk.Button(win,text='移动到所选目录',style='Accent.TButton',command=move).pack(pady=10)
    def record_trash(self,page,refresh,reload):
        win=tk.Toplevel(self.root);win.title('回收站');win.geometry('430x450');win.transient(self.root);win.grab_set();tree=ttk.Treeview(win,show='tree',selectmode='browse');tree.pack(fill='both',expand=True,padx=12,pady=12)
        def load():
            tree.delete(*tree.get_children())
            for row in self.db.records(page,True):tree.insert('','end',iid=str(row['id']),text=row['name'])
        def restore():
            if tree.selection():self.db.archive_record(page,int(tree.selection()[0]),False);reload();load()
        ttk.Button(win,text='恢复所选条目',style='Accent.TButton',command=restore).pack(pady=10);load()
    def person_detail(self):
        self.loading=True;self.save_callback=None
        for w in self.right.winfo_children():w.destroy()
        if self.page=='graph':
            if self.cid is not None:self.graph_page(self.db.person(self.cid))
            else:ttk.Label(self.right,text='创建人物及关系后即可查看图谱。',style='Title.TLabel').pack(anchor='center',pady=60)
            self.loading=False;return
        if self.cid is None:
            ttk.Label(self.right,text='先创建一位人物，开始记录故事。',style='Title.TLabel').pack(anchor='center',pady=60);self.loading=False;return
        r=self.db.person(self.cid);header=ttk.Frame(self.right);header.pack(fill='x');self.person_title=ttk.Label(header,text=r['name'],style='Title.TLabel');self.person_title.pack(side='left')
        dead=tk.BooleanVar(value=bool(r['hidden']));
        def hide():
            if not self.flush():dead.set(bool(self.db.person(self.cid)['hidden']));return
            self.db.hide_person(self.cid,dead.get());self.tree.selection_remove(*self.tree.selection());self.fill_people();self.status.set('人物已隐藏，历史及关系保留。' if dead.get() else '人物已恢复到人物列表。')
        ttk.Checkbutton(header,text='已死亡（隐藏）',variable=dead,command=hide).pack(side='right')
        if not any(f['key']=='name' for f in self.db.fields('meta')):
            def rename():
                if not self.flush():return
                name=simpledialog.askstring('修改人物名称','人物名称',initialvalue=self.db.person(self.cid)['name'],parent=self.root)
                if not name or not name.strip():return
                try:self.db.update_person(self.cid,{'name':name.strip()},{});self.fill_people();self.person_detail()
                except sqlite3.IntegrityError:messagebox.showerror('名称重复','请使用其他名称。')
            ttk.Button(header,text='改名',command=rename).pack(side='right')
        md=self.db.metadata(r)
        self.person_subtitle=ttk.Label(self.right,text='  ·  '.join(md.get(x['key'],'') for x in self.db.fields('meta') if x['key']!='name' and md.get(x['key'])),style='Muted.TLabel');self.person_subtitle.pack(anchor='w',pady=(3,10))
        if self.page=='fixed':self.fixed_page(r)
        elif self.page=='dynamic':self.version_page(self.right,'character',r['id'],self.db.fields('dynamic'))
        elif self.page=='relations':self.relations_page(r)
        self.loading=False
    def fixed_page(self,r):
        scroll=Scroll(self.right,self.theme[0]);scroll.pack(fill='both',expand=True)
        f=ttk.Frame(scroll.inner);f.pack(fill='x');meta=Form(f,self.db.fields('meta'),self.theme,self.queue,2);meta.set(self.db.metadata(r))
        fields=ttk.Frame(scroll.inner);fields.pack(fill='x');form=Form(fields,self.db.fields('fixed'),self.theme,self.queue,2);form.set(parse(r['fixed']));self.meta_form=meta;self.fixed_form=form
        baseline=[(meta.get(),form.get())]
        def save():
            md=meta.get();body=form.get()
            if 'name' in md and not md['name']:raise ValueError('角色名不能为空')
            if (meta.get(),body)==baseline[0]:return
            self.db.update_person(r['id'],md,body);baseline[0]=(meta.get(),body);saved=self.db.metadata(self.db.person(r['id']));self.person_title.configure(text=saved['name']);self.person_subtitle.configure(text='  ·  '.join(saved.get(x['key'],'') for x in self.db.fields('meta') if x['key']!='name' and saved.get(x['key'])));self.fill_people()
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
            self.save_callback=old_cb;win.destroy()
            if self.page=='graph' and getattr(self,'graph',None) and self.graph.winfo_exists():
                graph=self.graph;left,top=graph.can.canvasx(0),graph.can.canvasy(0)
                vs=self.db.versions('pair',pid);label=parse(vs[0]['body']).get('label','') if vs else '待填写'
                graph.edges=[(i,a,b,label if i==pid else old) for i,a,b,old in graph.edges];graph.draw();graph.move_to(left,top)
            else:self.person_detail()
        win.protocol('WM_DELETE_WINDOW',close)
    def graph_workspace(self):
        self.right=ttk.Frame(self.body,padding=(8,6));self.right.pack(fill='both',expand=True)
        people=self.db.people()
        if self.cid not in {p['id'] for p in people}:self.cid=people[0]['id'] if people else None
        self.person_detail()
    def graph_page(self,r):
        bar=ttk.Frame(self.right);bar.pack(fill='x');mode=tk.StringVar(value=self.graph_mode);ttk.Combobox(bar,textvariable=mode,values=['当前人物','全部人物'],state='readonly',width=14).pack(side='left',pady=4)
        people={v['id']:v['name'] for v in self.db.people()};by_name={name:cid for cid,name in people.items()};chosen=tk.StringVar(value=people.get(self.cid,''))
        ttk.Label(bar,text='中心人物').pack(side='left',padx=(14,5));picker=ttk.Combobox(bar,textvariable=chosen,values=list(by_name),state='readonly',width=24);picker.pack(side='left',pady=4)
        ttk.Button(bar,text='查看人设',command=lambda:self.switch('fixed')).pack(side='left',padx=7)
        hide=tk.BooleanVar(value=self.db.get('graph_hide_isolated',False));ttk.Checkbutton(bar,text='只看已建立关系的人物',variable=hide).pack(side='left',padx=6)
        box=ttk.Frame(self.right);box.pack(fill='both',expand=True)
        def draw(*_):
            for w in box.winfo_children():w.destroy()
            self.graph_mode=mode.get();all_mode=mode.get()=='全部人物';ps=self.db.pairs(None if all_mode else self.cid);nodes=(set() if hide.get() else set(people)) if all_mode else {self.cid};edges=[]
            for p in ps:
                nodes.update((p['a'],p['b']));vs=self.db.versions('pair',p['id']);edges.append((p['id'],p['a'],p['b'],parse(vs[0]['body']).get('label','') if vs else '待填写'))
            layout_key='graph_layout:'+('linked' if hide.get() else 'all') if all_mode else 'graph_layout:person:'+str(self.cid)
            self.graph=GraphView(box,{n:people[n] for n in nodes},edges,self.cid,self.theme,goto,self.open_relation,all_mode,self.db.get(layout_key,{}),lambda positions:self.db.set(layout_key,positions));self.graph.pack(fill='both',expand=True)
        def goto(cid):
            self.cid=cid;chosen.set(people[cid])
            if mode.get()=='全部人物' and cid in self.graph.coords:
                graph=self.graph;left,top=graph.can.canvasx(0),graph.can.canvasy(0);graph.selected=cid;graph.draw();graph.move_to(left,top)
            elif mode.get()=='全部人物':mode.set('当前人物')
            else:draw()
        def toggle(*_):self.db.set('graph_hide_isolated',hide.get());draw()
        picker.bind('<<ComboboxSelected>>',lambda e:goto(by_name[chosen.get()]));mode.trace_add('write',draw);hide.trace_add('write',toggle);draw()
    def encyclopedia(self):
        kind=self.active_page;left=ttk.Frame(self.body,padding=(5,5,10,5));left.pack(side='left',fill='y');name='条目';ttk.Label(left,text=self.page_name(),style='Field.TLabel').pack(anchor='w');q=tk.StringVar();ttk.Entry(left,textvariable=q,width=24).pack(fill='x',pady=7);box=ttk.Frame(left);tree=ttk.Treeview(box,show='tree',height=18,selectmode='browse');scroll=ttk.Scrollbar(box,orient='vertical',command=tree.yview);scroll.pack(side='right',fill='y');tree.configure(yscrollcommand=scroll.set);tree.pack(side='left',fill='both',expand=True);right=ttk.Frame(self.body,padding=12);right.pack(side='left',fill='both',expand=True)
        manager=self.folder_manager(kind)
        def fill(*_):
            query=q.get().casefold().strip();rows=[row for row in self.db.records(kind) if query in (row['name']+' '+' '.join(parse(row['body']).values())).casefold()]
            self.fill_directory(tree,manager,rows,self.eid,bool(query))
        def reload():
            if self.eid and self.db.row('SELECT archived FROM encyclopedia WHERE id=?',(self.eid,))[0]:self.eid=None
            fill();detail()
        def add():
            if not self.flush():return
            dest=self.selected_folder(tree)
            title=simpledialog.askstring('新建'+name,name+'名称',parent=self.root)
            if not title or not title.strip():return
            try:self.eid=self.db.write('INSERT INTO encyclopedia(kind,name) VALUES(?,?)',(kind,title.strip()))
            except sqlite3.IntegrityError:messagebox.showerror('重名','该图鉴条目已存在。');return
            if dest:manager.move_item(self.eid,dest)
            tree.selection_remove(*tree.selection());q.set('');fill();detail()
        self.directory_toolbar(left,kind,add,fill,reload);box.pack(fill='both',expand=True,pady=(4,0));self.bind_directory(tree,kind,add,fill,reload)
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
            if not tree.selection() or not tree.selection()[0].startswith('p'):return
            i=int(tree.selection()[0][1:]);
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
        f=ttk.Frame(self.body,padding=12);f.pack(fill='both',expand=True)
        ttk.Label(f,text=self.page_name()+' · 页面设置',style='Title.TLabel').pack(anchor='w',pady=8)
        ttk.Label(f,text='自由添加、编辑、排序和删除字段。已删除的字段及内容可以恢复。',style='Muted.TLabel').pack(anchor='w',pady=5)
        choices=[('meta','基本信息'),('fixed','固定人设'),('dynamic','变动人设')] if self.active_page=='characters' else [(self.active_page,'资料字段')]
        selected=tk.StringVar(value=choices[0][0]);bar=ttk.Frame(f);bar.pack(fill='x',pady=7)
        for key,label in choices:ttk.Radiobutton(bar,text=label,value=key,variable=selected).pack(side='left',padx=(0,10))
        footer=ttk.Frame(f);footer.pack(side='bottom',fill='x');buttons=ttk.Frame(footer);buttons.pack(fill='x',pady=8)
        table=ttk.Frame(f);table.pack(fill='both',expand=True);tree=ttk.Treeview(table,columns=('name','type','visible'),show='headings',height=4,selectmode='browse');self.settings_field_tree=tree
        for key,label in [('name','字段名称'),('type','输入方式'),('visible','显示')]:tree.heading(key,text=label)
        tree.column('name',width=400,minwidth=100);tree.column('type',width=150,minwidth=100);tree.column('visible',width=90,stretch=False);sb=ttk.Scrollbar(table,orient='vertical',command=tree.yview);sb.pack(side='right',fill='y');tree.configure(yscrollcommand=sb.set);tree.pack(side='left',fill='both',expand=True)
        def refresh(*_):
            prior=tree.selection()
            tree.delete(*tree.get_children())
            for i,field in enumerate(self.db.fields(selected.get(),True)):tree.insert('','end',iid=str(i),values=(field['label'],INPUT_TYPES.get(field.get('type','text' if selected.get()=='meta' else 'paragraph')),'显示' if field.get('visible',True) else '隐藏'))
            if prior and tree.exists(prior[0]):tree.selection_set(prior[0])
        def modify(action):
            fields=self.db.fields(selected.get(),True);sel=tree.selection();i=int(sel[0]) if sel else None
            if action=='restore':self.restore_fields(selected.get(),refresh);return
            if action=='add':
                label=simpledialog.askstring('添加字段','字段名称',parent=self.root)
                if not label or not label.strip():return
                fields.append({'key':'custom_'+uuid.uuid4().hex,'label':label.strip(),'visible':True,'type':'text' if selected.get()=='meta' else 'paragraph'});i=len(fields)-1
                self.db.set('template:'+selected.get(),fields);refresh();tree.selection_set(str(i));self.edit_field(selected.get(),i,refresh);return
            elif i is None:self.status.set('请先选择一个字段。');return
            elif action=='edit':self.edit_field(selected.get(),i,refresh);return
            elif action=='visible':
                fields[i]['visible']=not fields[i].get('visible',True)
            elif action=='delete':
                self.db.remove_field(selected.get(),i);refresh();self.status.set('字段已删除，可在「已删除字段」中恢复。');return
            else:
                j=i+(-1 if action=='up' else 1)
                if j<0 or j>=len(fields):return
                fields[i],fields[j]=fields[j],fields[i];i=j
            self.db.set('template:'+selected.get(),fields);refresh();tree.selection_set(str(i));self.status.set('模板已保存，已有字段内容保留。')
        actions=[('add','＋ 添加字段'),('edit','编辑字段'),('up','上移'),('down','下移'),('visible','显示／隐藏'),('delete','删除字段'),('restore','已删除字段')]
        controls=[ttk.Button(buttons,text=label,command=lambda a=action:modify(a)) for action,label in actions]
        def arrange(event=None):
            width=buttons.winfo_width();single=sum(b.winfo_reqwidth()+6 for b in controls);cols=len(controls) if width>=single else max(1,min(len(controls),width//max(b.winfo_reqwidth()+6 for b in controls)))
            for i,b in enumerate(controls):b.grid(row=i//cols,column=i%cols,padx=3,pady=2,sticky='ew')
        buttons.bind('<Configure>',arrange);buttons.after_idle(arrange)
        def field_menu(e):
            iid=tree.identify_row(e.y)
            if iid:tree.selection_set(iid);tree.focus(iid)
            else:tree.selection_remove(*tree.selection())
            menu=tk.Menu(tree,tearoff=False)
            for action,label in actions:menu.add_command(label=label,command=lambda a=action:modify(a),state='normal' if iid or action in ('add','restore') else 'disabled')
            menu.tk_popup(e.x_root,e.y_root);menu.grab_release()
        tree.bind('<Button-3>',field_menu)
        tree.bind('<Double-1>',lambda e:modify('edit'))
        if self.active_page=='characters':
            hint=ttk.Label(footer,text='基本信息中的单行和下拉字段可用于人物目录分类及搜索。选择字段分类时，以 / 分隔层级，目录与字段双向联动。自定义目录独立于字段。移除角色名字段后，仍可在人物标题处改名。',style='Muted.TLabel',wraplength=800);hint.pack(anchor='w',pady=4);footer.bind('<Configure>',lambda e:hint.configure(wraplength=max(200,e.width-10)),add='+')
        selected.trace_add('write',refresh);refresh()
    def restore_fields(self,key,refresh):
        win=tk.Toplevel(self.root);win.title('已删除字段');win.geometry('510x420');win.transient(self.root);win.grab_set()
        f=ttk.Frame(win,padding=15);f.pack(fill='both',expand=True)
        ttk.Label(f,text='恢复字段将同时恢复已有资料中的内容。',style='Muted.TLabel').pack(anchor='w',pady=(0,10))
        tree=ttk.Treeview(f,columns=('label','type'),show='headings',selectmode='browse');tree.heading('label',text='字段名称');tree.heading('type',text='输入方式');tree.pack(fill='both',expand=True)
        def load():
            tree.delete(*tree.get_children())
            for i,field in enumerate(self.db.get('removed:'+key,[])):
                tree.insert('','end',iid=str(i),values=(field['label'],INPUT_TYPES.get(field.get('type','text' if key=='meta' else 'paragraph'))))
        def restore():
            if not tree.selection():return
            self.db.restore_field(key,int(tree.selection()[0]));refresh();load();self.status.set('字段及原有内容已恢复。')
        ttk.Button(f,text='恢复所选字段',style='Accent.TButton',command=restore).pack(side='right',pady=10);ttk.Button(f,text='关闭',command=win.destroy).pack(side='right',padx=8,pady=10);load()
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
        root=tk.Tk();index=BASE/'novel_manager_projects.json';last=read_project_index(index).get('last');path=BASE/'characters.sqlite3'
        if isinstance(last,str):
            try:path=check_project(last)
            except (OSError,ValueError,sqlite3.Error):pass
        db=DB(path);App(root,db,index);root.mainloop()
