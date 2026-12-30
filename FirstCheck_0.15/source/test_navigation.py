"""Headless regression tests of the actual Tk alarm-selection callbacks."""
import ast
import unittest
from pathlib import Path
from unittest.mock import Mock

class NavigationTests(unittest.TestCase):
    def test_alarm_navigation_preserves_active_view(self):
        source=Path(__file__).with_name('diagnostics.py').read_text(encoding='utf-8')
        gui=next(node for node in ast.parse(source).body
                 if isinstance(node,ast.FunctionDef) and node.name=='run_window')
        callbacks=[node for node in gui.body
                   if isinstance(node,ast.FunctionDef) and node.name in ('show','select','show_ladder')]
        for active in ('Technician summary','Ladder graphic','Full trace'):
            with self.subTest(active=active):
                tabs=Mock()
                current=[active]
                tabs.select.side_effect=lambda tab=None: current.__setitem__(0,tab) if tab is not None else current[0]
                tree=Mock()
                rows=[dict(number=str(i),message='Test',address='A0.'+str(i),file='demo',line=i) for i in range(2)]
                draw=Mock()
                classifier=Mock();classifier.status.return_value='Direct'
                ns=dict(classifier=classifier,tabs=tabs,summary_tab='Technician summary',tree=tree,selected=rows,
                        data={'symbols':{}},output=Mock(),detail=Mock(),ladder=Mock(),
                        ladder_note=Mock(),write_text=Mock(),concise=Mock(return_value='Summary'),
                        matching_transfers=Mock(),transfers=Mock(),candidates=lambda d,a,*_: [a],
                        draw_ladder=draw,describe_hmi=Mock(return_value=''),diagnose=Mock(return_value='Trace'),current_page=[None],current_manual=[None],
                        nav=[],current_row=[None],ladder_path=Mock(),back_button=Mock(),NO_LADDER={},cancel_click=Mock(),scale_ladder=Mock(),show_position=Mock(),show_title=Mock(),theme=Mock(),alarm_title=Mock(),alarm_sub=Mock(),alarm_name=lambda r:r['message'],signal_name=str)
                exec(compile(ast.Module(body=callbacks,type_ignores=[]),'<gui callbacks>','exec'),ns)
                for i,row in enumerate(rows):
                    tree.selection.return_value=(str(i),)
                    ns['select']()
                    self.assertEqual(current[0],active)
                    draw.assert_called_with(ns['ladder'],[row],{})
                tabs.select.assert_not_called()
                ns['show']('Import warnings')
                self.assertEqual(current[0],'Technician summary')

if __name__=='__main__':unittest.main()
