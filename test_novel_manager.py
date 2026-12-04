"""Migration, autosave, configurable fields and graph navigation checks."""
import json
import sqlite3
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from novel_manager import DB, App, Form, THEMES, parse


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
