import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from chat_backend import HistoryStore, CodexSession, TaskCancelled, ThreadLocked, THREAD_LOCKED_MESSAGE, codex_error


class BackendTests(unittest.TestCase):
    def test_persistence_and_unfinished_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            store=HistoryStore(folder);chat=store.new(folder)
            chat['threadId']='persisted-thread'
            chat['turns'].append({'status':'running','prompt':'hello'})
            store.save();reloaded=HistoryStore(folder)
            self.assertEqual(reloaded.conversations[0]['threadId'],'persisted-thread')
            self.assertEqual(reloaded.conversations[0]['turns'][0]['status'],'interrupted')

    def test_corrupt_history_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'conversations.json';path.write_text('broken')
            with self.assertRaises(RuntimeError):HistoryStore(folder)
            self.assertEqual(path.read_text(),'broken')

    def test_old_per_turn_sync_records_merge_once_with_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            def old(key,thread,created,prompt):
                return {'id':key,'title':'Codex同步 · 任务','created':created,'cwd':folder,'threadId':thread,'desktopSync':True,'desktopTurnKey':thread+':'+key,
                        'turns':[{'prompt':prompt,'created':created,'status':'completed','output':'','events':[]}],'mode':'work'}
            first=old('b','t','2026-11-28T17:03:00','第二轮');first['title']='Codex同步 · '
            original=[first,{'id':'own','title':'自己的对话','created':'x','cwd':folder,'threadId':'mine','turns':[]},
                      old('a','t','2026-11-28T17:02:00','第一轮'),old('c','u','2026-11-28T18:00:00','别的对话')]
            path=Path(folder)/'conversations.json';path.write_text(json.dumps(original,ensure_ascii=False))
            store=HistoryStore(folder)
            synced=[c for c in store.conversations if c.get('desktopSync')]
            self.assertEqual([c['threadId'] for c in synced],['t','u']);self.assertEqual(len(store.conversations),3)
            self.assertEqual([t['prompt'] for t in synced[0]['turns']],['第一轮','第二轮'])
            self.assertEqual([t['desktopTurnKey'] for t in synced[0]['turns']],['t:a','t:b'])
            self.assertNotIn('desktopTurnKey',synced[0]);self.assertEqual(synced[0]['title'],'Codex同步 · 任务')
            self.assertEqual(json.loads((Path(folder)/'conversations.json.bak').read_text()),original)
            self.assertEqual(json.loads(path.read_text()),HistoryStore(folder).conversations)

    def test_output_assembly_prefers_final_answer(self):
        s=CodexSession('.')
        s.thread_id='t'
        s.event({'method':'item/agentMessage/delta','params':{'threadId':'other','itemId':'bad','delta':'wrong'}})
        for item in [{'id':'comment','type':'agentMessage','phase':'commentary','text':'Checking…'},
                     {'id':'final','type':'agentMessage','phase':'final_answer','text':'Done'}]:
            s.event({'method':'item/completed','params':{'threadId':'t','item':item}})
        self.assertEqual(s.final_text(),'Done');self.assertEqual(s.transcript(),'Checking…\n\nDone')

    def test_missing_interaction_handler_never_auto_approves(self):
        s=CodexSession('.')
        with patch.object(s,'send') as send:
            s.answer_request({'id':12,'method':'unknown/tool','params':{}})
            self.assertIn('error',send.call_args.args[0])

    def test_cancellation_interrupts_current_turn(self):
        s=CodexSession('.',thread_id='t');s.turn_id='turn';s.cancel.set()
        with patch.object(s,'send') as send:
            with self.assertRaises(TaskCancelled):s.next(10**20)
            self.assertEqual(send.call_args.args[0]['method'],'turn/interrupt')

    def test_resume_keeps_context_and_workspace_permissions(self):
        s=CodexSession('.',thread_id='saved-thread')
        calls=[]
        def rpc(method,params,timeout=45):
            calls.append((method,params))
            if method=='initialize':return {}
            if method=='thread/resume':return {'thread':{'id':'saved-thread'}}
            if method=='turn/start':
                s.event({'method':'item/completed','params':{'item':{'id':'a','type':'agentMessage','text':'Okay','phase':'final_answer'}}})
                s.finished_turn={'status':'completed'};return {'turn':{'id':'x'}}
        with patch.object(s,'start'),patch.object(s,'close'),patch.object(s,'send'),patch.object(s,'rpc',side_effect=rpc):
            self.assertEqual(s.run('continue')['text'],'Okay')
        self.assertEqual(calls[1][0],'thread/resume')
        self.assertEqual(calls[2][1]['sandboxPolicy']['type'],'workspaceWrite')
        self.assertEqual(calls[2][1]['approvalPolicy'],'on-request')

    def test_writer_lock_error_is_explained_in_character(self):
        s=CodexSession('.',thread_id='t')
        def reply(text):return lambda deadline:{'id':s.sequence,'error':{'message':text}}
        with patch.object(s,'send'),patch.object(s,'next',side_effect=reply('thread t already has an active writer')):
            with self.assertRaises(ThreadLocked) as caught:s.rpc('thread/resume',{})
        self.assertEqual(str(caught.exception),THREAD_LOCKED_MESSAGE);self.assertNotIn('active writer',str(caught.exception))
        self.assertIsInstance(codex_error('thread t already has an active writer'),ThreadLocked)
        with patch.object(s,'send'),patch.object(s,'next',side_effect=reply('rate limited')):
            with self.assertRaises(RuntimeError) as caught:s.rpc('turn/start',{})
        self.assertNotIsInstance(caught.exception,ThreadLocked);self.assertEqual(str(caught.exception),'rate limited')


from PySide6.QtWidgets import QApplication,QLabel,QPushButton
from PySide6.QtCore import QPoint,Qt
from PySide6.QtTest import QTest
from pet import Pet
from chat_ui import ChatController,TaskWorker

app=QApplication.instance() or QApplication([])


class ChatUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.pet=Pet();cls.pet.show()
        cls.controller=ChatController(cls.pet,cls.temp.name);cls.pet.chat=cls.controller

    @classmethod
    def tearDownClass(cls):
        cls.controller.shutdown();cls.pet.tick.stop();cls.pet.bubble.hide();cls.pet.hide()
        cls.temp.cleanup()

    def tearDown(self):
        self.controller.hide();self.controller.window.hide();self.pet.bubble.hide()

    def test_menu_submenus_and_idle_preview(self):
        menu=self.pet.context_menu();actions={a.text():a for a in menu.actions()}
        self.assertEqual(len(actions['互动差分动画'].menu().actions()),15)
        self.assertEqual(len(actions['工作差分动画'].menu().actions()),5)
        self.assertTrue(actions['工作差分动画'].menu().actions()[0].isEnabled())
        idle=actions['待机差分动画'].menu().actions()
        self.assertEqual(idle[1].text(),'待机动作02');idle[1].trigger()
        self.assertEqual(self.pet.current,self.pet.idles[1]);menu.deleteLater()

    def test_startup_picks_last_used_conversation_not_sync_record(self):
        with tempfile.TemporaryDirectory() as folder:
            store=HistoryStore(folder);first=store.new(folder);second=store.new(folder)
            first['title']='写报告';second['title']='查额度'
            sync=store.new(folder);sync.update(desktopSync=True,title='Codex同步 · 任务');store.save()
            c=ChatController(self.pet,folder)
            try:
                self.assertEqual(c.active['id'],second['id'])
                self.assertIn('查额度',c.composer.chat_label.text())
                c.select(first['id']);c.flush()
            finally:c.shutdown()
            c=ChatController(self.pet,folder)
            try:
                self.assertEqual(c.active['id'],first['id'])
                self.assertIn('写报告',c.composer.chat_label.text())
            finally:c.shutdown()

    def test_switches_within_one_second_keep_their_order(self):
        from datetime import datetime as real
        with tempfile.TemporaryDirectory() as folder:
            store=HistoryStore(folder);first=store.new(folder);second=store.new(folder);store.save()
            c=ChatController(self.pet,folder)
            try:
                with patch('chat_backend.datetime') as clock:
                    clock.now.return_value=real(2026,11,30,12,0,0,100000);c.select(first['id'])
                    clock.now.return_value=real(2026,11,30,12,0,0,900000);c.select(second['id'])
                c.flush()
            finally:c.shutdown()
            c=ChatController(self.pet,folder)
            try:self.assertEqual(c.active['id'],second['id'])
            finally:c.shutdown()

    def test_folder_change_announces_new_conversation(self):
        c=self.controller
        with tempfile.TemporaryDirectory() as folder,patch('chat_ui.QFileDialog.getExistingDirectory',return_value=folder):
            c.choose_folder()
            self.assertEqual(c.active['cwd'],str(Path(folder).resolve()))
            self.assertIn('新文件夹',c.composer.status.text());self.assertIn('新文件夹',c.window.status.text())
            self.assertIn('新的对话',c.composer.chat_label.text())

    def test_composer_stays_below_pet_at_screen_edges(self):
        c=self.controller;c.toggle()
        self.pet.move(self.pet.constrained_position(QPoint(99999,99999)))
        app.processEvents();c.position()
        area=app.primaryScreen().availableGeometry()
        self.assertEqual(c.composer.y(),self.pet.y()+self.pet.height()+8)
        self.assertTrue(area.contains(c.composer.frameGeometry()))
        c.composer.close();self.assertFalse(c.enabled)

    def test_long_result_details_and_full_history(self):
        c=self.controller;chat=c.store.new(c.temp.name if hasattr(c,'temp') else self.temp.name)
        text='完整结果，不能丢失。\n'*80
        turn={'prompt':'test','created':'now','status':'running','output':'','events':[]}
        chat['turns'].append(turn);c.active=chat;c.running_chat=chat;c.running_turn=turn
        c.completed({'threadId':'x','text':text,'transcript':text})
        app.processEvents()
        labels=self.pet.bubble.findChildren(QLabel)
        self.assertEqual(labels[0].text(),'主人，完成啦！')
        buttons=[b for b in self.pet.bubble.findChildren(QPushButton) if b.text()=='详情']
        self.assertEqual(len(buttons),1);buttons[0].click()
        self.assertTrue(c.window.isVisible());self.assertIn(text.strip(),c.window.view.toPlainText())
        self.assertEqual(HistoryStore(self.temp.name).conversations[-1]['turns'][-1]['result'],text)

    def test_failure_does_not_claim_success(self):
        c=self.controller;chat=c.store.new(self.temp.name)
        turn={'prompt':'test','created':'now','status':'running','output':'','events':[]}
        chat['turns'].append(turn);c.active=chat;c.running_chat=chat;c.running_turn=turn
        c.failed('模拟连接中断',False)
        self.assertEqual(turn['status'],'failed')
        self.assertNotIn('任务完成啦',self.pet.bubble.findChildren(QLabel)[0].text())

    def test_close_history_keeps_pet_and_draft(self):
        c=self.controller;c.open_history();c.window.editor.setPlainText('未发送的草稿')
        c.window.close();app.processEvents()
        self.assertFalse(c.window.isVisible());self.assertTrue(self.pet.isVisible())
        self.assertEqual(c.window.editor.toPlainText(),'未发送的草稿')

    def test_async_worker_does_not_block_and_preserves_thread(self):
        c=self.controller;c.active=c.store.new(self.temp.name)
        with patch('quota.find_codex',return_value='codex'),patch('chat_ui.CodexSession.run',return_value={'threadId':'returned','text':'答复','transcript':'答复'}):
            c.submit('测试后台')
            self.assertTrue(c.busy)
            for _ in range(30):
                QTest.qWait(30)
                if not c.busy:break
            self.assertFalse(c.busy)
            self.assertEqual(c.active['threadId'],'returned')
            self.assertEqual(c.active['turns'][-1]['status'],'completed')


if __name__=='__main__':unittest.main()
