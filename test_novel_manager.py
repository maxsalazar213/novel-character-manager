"""Migration, autosave, configurable fields and graph navigation checks."""
import json
import sqlite3
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from novel_manager import DB, App, Form, Scroll, THEMES, Folders, graph_layout, parse, check_project, read_project_index


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = DB(Path(self.temp.name) / 'characters.sqlite3')
        self.a = self.db.create_person('角色甲')
        self.b = self.db.create_person('角色乙')
        self.db.update_person(self.a, dict(name='角色甲', age='18', faction='甲方',
                              attribute='风', group_name='旧分类'),
                              {'habits': '左手写字', 'hidden': '保留的旧字段'})
        self.db.add_version('character', self.a, '第1章', {'identity': '学徒'})
        self.db.add_version('character', self.a, '第2章', {'identity': '导师'})
        self.pid = self.db.create_pair(self.a, self.b)
        self.db.add_version('pair', self.pid, '第1章', {'label': '朋友',
                            'a_title': '小乙', 'b_title': '阿甲'})
        self.root = tk.Tk()
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *error: self.errors.append(error)
        self.app = App(self.root, self.db)
        self.app.cid = self.a
        self.app.switch('fixed')

    def tearDown(self):
        self.root.destroy()
        self.db.conn.close()
        self.temp.cleanup()
        self.assertEqual(self.errors, [])

    def test_defaults_are_plain_text_and_pages_not_hardcoded(self):
        self.assertEqual([p['id'] for p in self.db.pages()], ['characters'])
        self.assertEqual(self.app.grouping, '姓名')
        self.assertNotIn('group_name', self.app.meta_form.fields)
        self.assertEqual(self.app.meta_form.fields['attribute'].winfo_class(), 'TEntry')
        self.assertEqual(self.app.meta_form.fields['faction'].winfo_class(), 'TEntry')

    def test_project_creation_switch_and_recent_index(self):
        original=self.db.path;other=Path(self.temp.name)/'其他小说.sqlite3';index=Path(self.temp.name)/'project_index.json';self.app.project_index=index
        self.app.meta_form.variables['attribute'].set('原项目内容')
        self.assertTrue(self.app.switch_project(other,True));self.assertEqual(self.app.db.people(),[]);self.app.db.create_person('另一部小说的角色')
        self.assertEqual(check_project(other),other.resolve());self.assertEqual(read_project_index(index)['last'],str(other.resolve()))
        self.assertTrue(self.app.switch_project(original));self.db=self.app.db;self.assertEqual(len(self.db.people()),2);self.assertEqual(self.db.person(self.a)['attribute'],'原项目内容')
        self.assertEqual(read_project_index(index)['last'],str(original.resolve()));self.assertIn(str(other.resolve()),self.app.recent_projects)
        self.assertEqual([self.app.menubar.entrycget(i,'label') for i in range(1,self.app.menubar.index('end')+1)],['文件','编辑','视图','导航','条目','项目','帮助'])
        invalid=Path(self.temp.name)/'unrelated.sqlite3';cx=sqlite3.connect(invalid);cx.execute('CREATE TABLE unrelated(id INTEGER)');cx.commit();cx.close()
        with self.assertRaises(ValueError):check_project(invalid)
        cx=sqlite3.connect(invalid);self.assertEqual(cx.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),[('unrelated',)]);cx.close()

    def test_paragraph_auto_height_and_scroll_handoff(self):
        from types import SimpleNamespace
        self.root.deiconify();self.root.geometry('1150x720');self.root.update();form=self.app.fixed_form;t=form.fields['habits'];t.insert('end','\n'+'\n'.join('记录 '+str(i) for i in range(30)));self.root.update()
        self.assertEqual(int(t.cget('height')),14);sc=Scroll.containing(t);self.assertIsNotNone(sc);t.yview_moveto(1);sc.canvas.yview_moveto(0);self.root.update();before=sc.canvas.yview()[0]
        form.text_wheel(t,SimpleNamespace(delta=-120));self.root.update();self.assertGreater(sc.canvas.yview()[0],before)
        t.delete('1.0','end');t.insert('1.0','短文字');self.root.update();self.assertEqual(int(t.cget('height')),3)

    def test_scroll_short_content_is_anchored_and_does_not_overscroll(self):
        from types import SimpleNamespace
        self.root.deiconify();box=tk.Toplevel(self.root);box.geometry('500x650');sc=Scroll(box,THEMES['雾蓝'][0]);sc.pack(fill='both',expand=True);tk.Label(sc.inner,text='短内容').pack();self.root.update()
        for delta in (120,120,-120,-120,120):sc.wheel(SimpleNamespace(delta=delta));self.root.update();self.assertEqual(sc.canvas.yview(),(0.,1.));self.assertAlmostEqual(sc.canvas.canvasy(0),0,delta=1)
        box.destroy()

    def test_empty_folders_use_a_distinct_icon(self):
        manager=Folders(self.db,'characters');manager.create((),'空目录');self.app.group_var.set('自定义目录');self.app.change_group();tree=self.app.tree
        folder=next(i for i,p in tree.folder_paths.items() if p==('空目录',));record='p'+str(self.a)
        self.assertTrue(tree.item(folder,'image'));self.assertTrue(tree.item(record,'image'));self.assertNotEqual(tree.item(folder,'image'),tree.item(record,'image'))

    def test_expanded_text_updates_original_and_autosaves(self):
        self.root.deiconify();self.root.update();form=self.app.fixed_form;original=form.fields['habits'];form.expand(original,'习惯');self.root.update()
        win=next(w for w in original.winfo_children() if isinstance(w,tk.Toplevel))
        def children(w):
            for child in w.winfo_children():yield child;yield from children(child)
        editor=next(w for w in children(win) if isinstance(w,tk.Text));editor.insert('end','，使用扩大编辑器');self.root.update()
        self.assertIn('扩大编辑器',original.get('1.0','end-1c'));self.app.flush();self.assertIn('扩大编辑器',parse(self.db.person(self.a)['fixed'])['habits'])
        button=next(w for w in children(win) if w.winfo_class()=='TButton' and w.cget('text')=='完成');button.invoke();self.root.update();self.assertFalse(win.winfo_exists())

    def test_navigation_flushes_and_preserves_hidden_fields_and_history(self):
        self.app.meta_form.variables['attribute'].set('水／光')
        self.app.fixed_form.fields['habits'].insert('end', '，爱喝茶')
        self.app.switch('dynamic')
        row = self.db.person(self.a)
        self.assertEqual(row['attribute'], '水／光')
        self.assertEqual(row['group_name'], '旧分类')
        self.assertEqual(parse(row['fixed'])['hidden'], '保留的旧字段')
        self.assertIn('爱喝茶', parse(row['fixed'])['habits'])
        self.assertEqual(parse(self.db.versions('character', self.a)[1]['body'])['identity'], '学徒')
        self.assertEqual(parse(self.db.versions('pair', self.pid)[0]['body'])['a_title'], '小乙')

    def test_input_conversion_preserves_existing_value(self):
        fields = self.db.fields('meta', True)
        field = next(f for f in fields if f['key'] == 'attribute')
        field.update(type='choice', options=['水'], allow_custom=False)
        self.db.set('template:meta', fields)
        self.app.switch('fixed')
        self.assertEqual(self.app.meta_form.variables['attribute'].get(), '风')
        self.app.flush()
        self.assertEqual(self.db.person(self.a)['attribute'], '风')
        field['visible'] = False
        self.db.set('template:meta', fields)
        self.app.switch('fixed')
        self.app.meta_form.variables['age'].set('19')
        self.app.flush()
        self.assertEqual(self.db.person(self.a)['attribute'], '风')

    def test_custom_metadata_field_save_delete_restore(self):
        fields=self.db.fields('meta',True)
        fields.append(dict(key='custom_birthday',label='生日',type='text',visible=True))
        self.db.set('template:meta',fields)
        self.app.switch('fixed')
        self.app.meta_form.variables['custom_birthday'].set('3月12日')
        self.app.switch('dynamic')
        self.assertEqual(self.db.metadata(self.db.person(self.a))['custom_birthday'],'3月12日')
        self.assertIn('生日',self.app.group_fields)
        self.db.remove_field('meta',len(fields)-1)
        self.app.switch('fixed')
        self.assertNotIn('custom_birthday',self.app.meta_form.fields)
        self.assertNotIn('生日',self.app.group_fields)
        self.db.restore_field('meta',0)
        self.app.switch('fixed')
        self.assertEqual(self.app.meta_form.variables['custom_birthday'].get(),'3月12日')

    def test_remove_and_restore_existing_fields_preserves_all_versions(self):
        fields=self.db.fields('dynamic',True)
        index=next(i for i,f in enumerate(fields) if f['key']=='identity')
        self.db.remove_field('dynamic',index)
        self.assertNotIn('identity',[f['key'] for f in self.db.fields('dynamic')])
        self.app.switch('dynamic')
        self.db.restore_field('dynamic',0)
        self.app.switch('dynamic')
        self.assertEqual([parse(v['body'])['identity'] for v in self.db.versions('character',self.a)],['导师','学徒'])
        self.db.remove_field('meta',0)
        self.app.switch('fixed')
        self.assertNotIn('name',self.app.meta_form.fields)
        self.app.flush()
        self.assertEqual(self.db.person(self.a)['name'],'角色甲')

    def test_existing_catalogs_are_adopted_without_rewriting_entries(self):
        self.db.write('DELETE FROM settings WHERE key=?', ('pages',))
        self.db.write('INSERT INTO encyclopedia(kind,name,body,image_data) VALUES(?,?,?,?)',
                      ('place', '旧地点', '{"smell":"茶香"}', b'original-image'))
        self.assertEqual([p['id'] for p in self.db.pages()], ['characters', 'place'])
        self.app.switch('place')
        row = self.db.row('SELECT * FROM encyclopedia')
        self.assertEqual(row['image_data'], b'original-image')
        self.assertEqual(parse(row['body'])['smell'], '茶香')

    def test_custom_page_works_and_survives_restart(self):
        pages = self.db.pages() + [dict(id='custom', name='道具', visible=True, color='')]
        self.db.set('pages', pages)
        self.db.set('template:custom', [dict(key='owner', label='所属人物', type='text', visible=True)])
        self.db.write('INSERT INTO encyclopedia(kind,name,body) VALUES(?,?,?)',
                      ('custom', '旧钥匙', '{"owner":"角色甲"}'))
        self.app.switch('custom')
        self.root.update()
        self.app.switch('page_settings')
        self.root.update()
        self.assertEqual(self.db.fields('custom')[0]['label'], '所属人物')
        reopened = DB(self.db.path)
        self.assertEqual(reopened.pages()[-1]['name'], '道具')
        reopened.conn.close()

    def test_zoom_bounds_and_pointer_anchor(self):
        self.root.deiconify()
        self.app.switch('graph')
        self.root.update()
        graph = self.app.graph
        graph.zoom(1.)
        before = (graph.can.canvasx(200) / graph.scale, graph.can.canvasy(150) / graph.scale)
        graph.zoom(1.5, 200, 150)
        after = (graph.can.canvasx(200) / graph.scale, graph.can.canvasy(150) / graph.scale)
        for a, b in zip(before, after): self.assertAlmostEqual(a, b, delta=2)
        graph.zoom(20)
        self.assertEqual(graph.scale, 3)
        graph.zoom(.01)
        self.assertEqual(graph.scale, .2)
        graph.fit()
        self.assertGreaterEqual(graph.scale, .2)

    def test_person_list_stays_alive_across_detail_tabs_and_graph_restores_state(self):
        self.root.deiconify();self.app.switch('fixed');self.root.update();tree=self.app.tree;query=self.app.query
        self.app.group_var.set('阵营');self.app.change_group();self.root.update()
        folder=next(i for i,path in tree.folder_paths.items() if path==('甲方',));self.assertEqual(tree.item(folder,'text'),'甲方');tree.item(folder,open=False)
        query.set('角色甲');self.root.update();before=tree.yview()
        for view in ('dynamic','relations','fixed'):
            self.app.switch(view);self.root.update();self.assertIs(self.app.tree,tree);self.assertIs(self.app.query,query);self.assertEqual(tree.yview(),before);self.assertEqual(query.get(),'角色甲')
        self.app.switch('graph');self.root.update();self.assertFalse(tree.winfo_exists());self.assertEqual(self.app.graph.selected,self.a)
        self.app.switch('fixed');self.root.update();self.assertEqual(self.app.query.get(),'角色甲');self.assertEqual(self.app.grouping,'阵营')
        newfolder=next(i for i,path in self.app.tree.folder_paths.items() if path==('甲方',));self.assertFalse(self.app.tree.item(newfolder,'open'))

    def test_page_settings_table_tracks_window_size_and_has_context_menu(self):
        self.root.deiconify();self.app.switch('page_settings');self.root.geometry('1150x720');self.root.update();table=self.app.settings_field_tree;small=(table.winfo_width(),table.winfo_height())
        self.root.geometry('1450x950');self.root.update();large=(table.winfo_width(),table.winfo_height());self.assertGreater(large[0],small[0]);self.assertGreater(large[1],small[1]);self.assertTrue(table.bind('<Button-3>'))

    def test_blank_click_releases_text_selection(self):
        from types import SimpleNamespace
        self.root.deiconify();self.root.update();entry=self.app.meta_form.fields['name'];entry.focus_force();entry.selection_range(0,'end');self.root.update()
        self.app.release_edit_focus(SimpleNamespace(widget=self.app.right,x=2,y=2));self.root.update();self.assertFalse(entry.selection_present());self.assertNotEqual(entry,self.root.focus_get())

    def test_directory_drag_preview_and_drop(self):
        manager=Folders(self.db,'characters');dest=manager.create((),'新目录')
        self.root.deiconify();self.app.switch('fixed');self.app.group_var.set('自定义目录');self.app.change_group();self.root.update();tree=self.app.tree
        source='p'+str(self.a);target=next(i for i,p in tree.folder_paths.items() if p==dest)
        sx,sy,sw,sh=tree.bbox(source);tx,ty,tw,th=tree.bbox(target);sx,sy=sx+sw//2,sy+sh//2;tx,ty=tx+tw//2,ty+th//2
        tree.event_generate('<ButtonPress-1>',x=sx,y=sy);tree.event_generate('<B1-Motion>',x=tx,y=ty,rootx=tree.winfo_rootx()+tx,rooty=tree.winfo_rooty()+ty);self.root.update()
        self.assertTrue(any(isinstance(w,tk.Toplevel) for w in tree.winfo_children()));self.assertIn('drop_target',tree.item(target,'tags'))
        tree.event_generate('<ButtonRelease-1>',x=tx,y=ty);self.root.update();self.assertEqual(manager.path(self.db.person(self.a)),dest);self.assertFalse(any(isinstance(w,tk.Toplevel) for w in tree.winfo_children()))

    def test_free_order_in_flat_list_and_folder_siblings(self):
        self.root.deiconify();self.root.update();tree=self.app.tree
        initial=list(tree.get_children());self.app.shift_order(tree,initial[-1],-1,self.app.fill_people);self.assertEqual(list(tree.get_children()),initial[::-1])
        self.app.switch('graph');self.app.switch('fixed');self.root.update();self.assertEqual(list(self.app.tree.get_children()),initial[::-1])
        tree=self.app.tree;source,target=tree.get_children();sx,sy,sw,sh=tree.bbox(source);tx,ty,tw,th=tree.bbox(target);sx,sy=sx+sw//2,sy+sh//2;tx,ty=tx+tw//2,ty+th-2
        tree.event_generate('<ButtonPress-1>',x=sx,y=sy);tree.event_generate('<B1-Motion>',x=tx,y=ty,rootx=tree.winfo_rootx()+tx,rooty=tree.winfo_rooty()+ty);self.root.update();tree.event_generate('<ButtonRelease-1>',x=tx,y=ty);self.root.update();self.assertEqual(list(tree.get_children()),initial)
        manager=Folders(self.db,'characters');root=manager.create((),'组');child=manager.create(root,'子组');manager.move_item(self.a,root);manager.move_item(self.b,root)
        self.app.group_var.set('自定义目录');self.app.change_group();tree=self.app.tree;parent=next(i for i,p in tree.folder_paths.items() if p==root)
        children=list(tree.get_children(parent));self.app.shift_order(tree,children[1],-1,self.app.fill_people);parent=next(i for i,p in tree.folder_paths.items() if p==root);self.assertTrue(tree.get_children(parent)[0].startswith('p'))
        manager.change_folder(root,('改名',));self.app.fill_people();parent=next(i for i,p in tree.folder_paths.items() if p==('改名',));self.assertTrue(tree.get_children(parent)[0].startswith('p'))

    def test_hidden_person_retains_versions_and_relation(self):
        self.db.hide_person(self.a,True);self.app.fill_people();self.assertFalse(self.app.tree.exists('p'+str(self.a)))
        self.assertEqual(len(self.db.pairs()),1);self.assertEqual(len(self.db.versions('character',self.a)),2)
        self.app.toggle_hidden_people();self.assertTrue(self.app.tree.exists('p'+str(self.a)));self.assertFalse(self.app.tree.exists('p'+str(self.b)))
        self.db.hide_person(self.a,False);self.app.toggle_hidden_people();self.assertTrue(self.app.tree.exists('p'+str(self.a)))

    def test_graph_layout_groups_and_manual_position_saved(self):
        people={i:str(i) for i in range(8)};edges=[(1,0,1,'a'),(2,1,2,'b'),(3,3,4,'c'),(4,4,5,'d')];coords,label=graph_layout(people,edges)
        self.assertEqual(set(coords),set(people));self.assertTrue(label);self.assertGreater(min(coords[i][1] for i in (6,7)),max(coords[i][1] for i in range(6)))
        self.root.deiconify();self.app.switch('graph');self.root.update();graph=self.app.graph;graph.zoom(1.);self.root.update();n=self.a;x,y=graph.coords[n];can=graph.can
        sx=int(x-can.canvasx(0));sy=int(y-can.canvasy(0));can.event_generate('<Motion>',x=sx,y=sy);can.event_generate('<ButtonPress-1>',x=sx,y=sy);can.event_generate('<B1-Motion>',x=sx+35,y=sy+25);can.event_generate('<ButtonRelease-1>',x=sx+35,y=sy+25);self.root.update()
        self.assertIn(str(n),self.db.get('graph_layout:person:'+str(n),{}));self.assertNotEqual(tuple(graph.coords[n]),(x,y));graph.reset_layout();self.assertEqual(self.db.get('graph_layout:person:'+str(n),{}),{})

    def test_nested_directories_and_bidirectional_metadata_updates(self):
        manager=Folders(self.db,'characters','faction');root=manager.create((),'国家');child=manager.create(root,'学院');leaf=manager.create(child,'足球队');deep=manager.create(leaf,'一年级')
        manager.move_item(self.a,deep)
        self.assertEqual(self.db.person(self.a)['faction'],'国家 / 学院 / 足球队 / 一年级')
        manager.change_folder(root,('新国家',));self.assertEqual(manager.path(self.db.person(self.a)),('新国家','学院','足球队','一年级'))
        self.db.update_person(self.b,{'faction':'新国家／学院／排球队'},{})
        self.assertIn(('新国家','学院','排球队'),manager.all_paths())
        self.app.switch('fixed');self.app.group_var.set('阵营');self.app.change_group()
        self.assertEqual(self.app.tree.folder_paths[self.app.tree.parent('p'+str(self.a))],('新国家','学院','足球队','一年级'))
        with self.assertRaises(ValueError):manager.change_folder(('新国家',),('新国家','学院','非法'))

    def test_catalog_directories_and_recoverable_deletion(self):
        manager=Folders(self.db,'place');a=manager.create((),'城区');b=manager.create(a,'学校');c=manager.create(b,'教室')
        oid=self.db.write('INSERT INTO encyclopedia(kind,name,body,image_data) VALUES(?,?,?,?)',('place','旧教室','{"smell":"纸墨"}',b'picture'))
        manager.move_item(oid,c);self.app.switch('place');self.assertEqual(self.app.directory_tree.folder_paths[self.app.directory_tree.parent('p'+str(oid))],c)
        manager.change_folder(b,('学校',));self.assertEqual(manager.path(self.db.records('place')[0]),('学校','教室'))
        self.db.archive_record('place',oid);self.assertEqual(self.db.records('place'),[]);self.db.archive_record('place',oid,False)
        self.assertEqual(self.db.records('place')[0]['image_data'],b'picture')
        self.db.archive_record('characters',self.a);self.assertEqual(self.db.pairs(),[]);self.assertEqual(len(self.db.export()['relationships']),1)
        self.db.archive_record('characters',self.a,False);self.assertEqual(len(self.db.pairs()),1)

    def test_readonly_form_and_all_themes(self):
        holder = tk.Frame(self.app.body)
        form = Form(holder, [dict(key='status', label='状态', type='choice', options=['旧'])],
                    THEMES['雾蓝'], lambda: None)
        form.set({'status': '现行'}, readonly=True)
        self.assertEqual(str(form.fields['status']['state']), 'disabled')
        self.assertEqual(form.get()['status'], '现行')
        for theme in THEMES:
            self.app.change_theme(theme)
            for page in ['settings', 'fixed', 'dynamic', 'relations', 'graph', 'page_settings']:
                self.app.switch(page)
                self.root.update_idletasks()


if __name__ == '__main__':
    unittest.main()
