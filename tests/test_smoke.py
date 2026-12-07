import os
import tempfile
from pathlib import Path

# 测试库必须落在系统临时目录。用相对路径 'data/test.db' 时，一旦在老师的生产目录里跑测试，
# 就会在 data/ 下留一个 test.db（以及上课用的 teaching_resources 也被写入），看起来像污染数据。
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix='classai-test-db-'))
os.environ['ADMIN_PASSWORD']='test-admin-password'
os.environ['ADMIN_SECRET_KEY']='test-secret-key-that-is-long-enough-123456'
os.environ['LLM_API_KEY']='test-key'
os.environ['DB_PATH']=str(_TEST_DB_DIR / 'test.db')
from fastapi.testclient import TestClient
from main import app
import main as main_module

# 测试会真的上传参考答案和学习单，不能写进老师正在用的 data/reference_answers、data/task_uploads。
main_module.REFERENCE_UPLOAD_DIR = Path(tempfile.mkdtemp(prefix='classai-ref-test-'))
main_module.TASK_UPLOAD_DIR = Path(tempfile.mkdtemp(prefix='classai-worksheet-test-'))
# 教学资料同理：RESOURCE_DIR 在 import 时就 mkdir，指向生产 data/teaching_resources 会把测试文件写进去。
main_module.RESOURCE_DIR = Path(tempfile.mkdtemp(prefix='classai-resource-test-'))


def setup_classroom(client):
    assert client.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    assert client.post('/api/admin/courses',json={'name':'测试课程','grade':'六年级','quota':30}).status_code==200
    r=client.post('/api/admin/students',json={'username':'student001','password':'student-pass-123','display_name':'测试学生','class_name':'六年级1班','student_no':'001'})
    assert r.status_code==200, r.text


def test_login_and_student_scoped_course():
    c=TestClient(app)
    assert c.get('/health').json()['ok']
    assert c.get('/').status_code==200
    setup_classroom(c)
    # Course endpoint and chat must require student authentication.
    assert c.get('/api/course/current').status_code==401
    assert c.post('/api/chat/stream',json={'text':'测试'}).status_code==401
    r=c.post('/api/student/login',json={'username':'student001','password':'student-pass-123'})
    assert r.status_code==200, r.text
    assert c.get('/api/student/me').json()['student']['username']=='student001'
    course=c.get('/api/course/current')
    assert course.status_code==200 and course.json()['remaining']==30
    assert c.post('/api/student/logout').status_code==200
    assert c.get('/api/student/me').status_code==401


def test_student_admin_lifecycle():
    c=TestClient(app)
    c.post('/api/admin/login',json={'password':'test-admin-password'})
    r=c.post('/api/admin/students',json={'username':'student002','password':'student-pass-123','display_name':'第二名学生','class_name':'六年级1班'})
    assert r.status_code==200, r.text
    assert c.get('/api/admin/students').json()['students']
    sid=r.json()['student_id']
    assert c.post(f'/api/admin/students/{sid}/toggle').json()['enabled'] is False
    assert c.post('/api/student/login',json={'username':'student002','password':'student-pass-123'}).status_code==401
    assert c.post(f'/api/admin/students/{sid}/toggle').json()['enabled'] is True


def test_chat_requires_student_and_persists_history(monkeypatch):
    import main
    class FakeResponse:
        status_code=200
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"先观察现象"}}]}'
            yield 'data: [DONE]'
        async def aread(self): return b''
    class FakeClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        def stream(self,*args,**kwargs): return FakeResponse()
    monkeypatch.setattr(main.httpx,'AsyncClient',FakeClient)
    c=TestClient(app)
    c.post('/api/admin/login',json={'password':'test-admin-password'})
    c.post('/api/admin/courses',json={'name':'AI探究课','grade':'六年级','quota':3})
    c.post('/api/admin/students',json={'username':'chatstudent','password':'student-pass-123','display_name':'探究学生'})
    assert c.post('/api/student/login',json={'username':'chatstudent','password':'student-pass-123'}).status_code==200
    r=c.post('/api/chat/stream',json={'text':'为什么天空是蓝色的？','mode':'guided'})
    assert r.status_code==200 and '先观察现象' in r.text
    with main.connect() as db:
        student=db.execute("SELECT id FROM students WHERE username='chatstudent'").fetchone()['id']
        usage=db.execute('SELECT used_count FROM course_students WHERE student_id=?',(student,)).fetchone()['used_count']
        messages=db.execute("SELECT role,content FROM chat_messages m JOIN conversations v ON v.id=m.conversation_id WHERE v.student_id=? ORDER BY m.id",(student,)).fetchall()
    assert usage==1
    assert [m['role'] for m in messages]==['user','assistant']
    assert messages[-1]['content']=='先观察现象'


def test_phase3_inquiry_task_submission_and_review(monkeypatch):
    import main
    monkeypatch.setattr(main, "API_KEY", "")
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    assert c.post('/api/admin/courses',json={'name':'第三阶段探究课','grade':'六年级','quota':20}).status_code==200
    created=c.post('/api/admin/students',json={'username':'inquiry001','password':'student-pass-123','display_name':'探究学生','class_name':'六年级1班'})
    assert created.status_code==200, created.text
    assert c.get('/api/admin/tasks').status_code==200
    task=c.post('/api/admin/tasks',json={
        'title':'校园节水调查','subject':'科学','learning_objectives':'学会观察并用数据说明问题',
        'inquiry_question':'校园里哪里最浪费水？','guidance':['观察用水点','记录数据','提出改进建议'],
        'requirements':'提交观察记录、证据和建议'
    })
    assert task.status_code==200, task.text
    tid=task.json()['task_id']
    # Teachers can edit AI/manual task drafts before publishing.
    edited=c.put(f'/api/admin/tasks/{tid}',json={
        'title':'校园节水调查','subject':'科学','learning_objectives':'通过实地观察和记录形成证据',
        'inquiry_question':'校园哪些地方存在浪费水现象？','guidance':['观察用水点','记录并比较数据'],
        'requirements':'提交观察记录和改进建议','rubric':{'criteria':[{'name':'证据','points':100}]}
    })
    assert edited.status_code==200, edited.text
    draft=c.get('/api/admin/tasks').json()['tasks'][0]
    assert draft['inquiry_question']=='校园哪些地方存在浪费水现象？'
    assert draft['guidance']==['观察用水点','记录并比较数据']
    assert draft['rubric']['criteria'][0]['points']==100
    # Draft tasks are not visible to students.
    assert c.post('/api/student/login',json={'username':'inquiry001','password':'student-pass-123'}).status_code==200
    assert c.get('/api/student/tasks').json()['tasks']==[]
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    assert c.put(f'/api/admin/tasks/{tid}',json={'title':'不应修改','inquiry_question':'已发布后不能改'}).status_code==409
    tasks=c.get('/api/student/tasks').json()['tasks']
    assert len(tasks)==1 and tasks[0]['title']=='校园节水调查'
    task_chat=c.post('/api/student/conversations',json={'mode':'guided','task_id':tid})
    assert task_chat.status_code==200, task_chat.text
    with __import__('main').connect() as db:
        assert db.execute('SELECT task_id FROM conversations WHERE id=?',(task_chat.json()['conversation_id'],)).fetchone()['task_id']==tid
    import main
    captured={}
    class TaskFakeResponse:
        status_code=200
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def aiter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"先观察用水现象"}}]}'
            yield 'data: [DONE]'
        async def aread(self): return b''
    class TaskFakeClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        def stream(self,*args,**kwargs): captured.update(kwargs.get('json',{})); return TaskFakeResponse()
    monkeypatch.setattr(main.httpx,'AsyncClient',TaskFakeClient)
    main.API_KEY='test-key'
    chat=c.post('/api/chat/stream',json={'conversation_id':task_chat.json()['conversation_id'],'mode':'guided','text':'我应该先观察什么？'})
    assert chat.status_code==200 and '先观察用水现象' in chat.text
    assert '校园节水调查' in captured['messages'][0]['content']
    main.API_KEY=''  # keep the submission fixture offline; live deployments auto-grade when a key is configured
    submit=c.post(f'/api/student/tasks/{tid}/submit',json={'content':'我观察到洗手池有时一直流水，记录了三次现象。','attachments':[{'data_url':'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII='}]})
    assert submit.status_code==200, submit.text
    # Teacher view and evaluation.
    c.post('/api/student/logout')
    submissions=c.get(f'/api/admin/tasks/{tid}/submissions').json()['submissions']
    assert len(submissions)==1 and submissions[0]['content'].startswith('我观察到')
    assert len(submissions[0]['attachments'])==1
    all_submissions=c.get('/api/admin/submissions')
    assert all_submissions.status_code==200, all_submissions.text
    assert all_submissions.json()['total']==1
    assert all_submissions.json()['submissions'][0]['task_title']=='校园节水调查'
    assert all_submissions.json()['submissions'][0]['student_no'] is not None
    assert c.get('/api/admin/submission-files/'+str(submissions[0]['id'])+'/'+submissions[0]['attachments'][0]['name']).status_code==200
    sid=submissions[0]['id']
    ev=c.post(f'/api/admin/submissions/{sid}/evaluate',json={'score':92,'feedback':'证据具体，下一步可补充不同时间段的数据。'})
    assert ev.status_code==200, ev.text
    c.post('/api/student/login',json={'username':'inquiry001','password':'student-pass-123'})
    feedback=c.get(f'/api/student/tasks/{tid}/feedback')
    assert feedback.status_code==200 and feedback.json()['score']==92
    # Another student cannot read the first student's feedback or private image.
    c.post('/api/admin/students',json={'username':'inquiry002','password':'student-pass-123','display_name':'另一名学生'})
    c.post('/api/student/logout')
    assert c.post('/api/student/login',json={'username':'inquiry002','password':'student-pass-123'}).status_code==200
    assert c.get(f'/api/student/tasks/{tid}/feedback').status_code==404
    assert c.get('/api/student/submission-files/'+str(submissions[0]['id'])+'/'+submissions[0]['attachments'][0]['name']).status_code==404
    c.post('/api/student/logout')
    c.post('/api/student/login',json={'username':'inquiry001','password':'student-pass-123'})
    assert c.get('/api/student/submission-files/'+str(submissions[0]['id'])+'/'+submissions[0]['attachments'][0]['name']).status_code==200
    image_only=c.post(f'/api/student/tasks/{tid}/submit',json={'content':'','attachments':[{'data_url':'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII='}]})
    assert image_only.status_code==200, image_only.text


def test_phase4_learning_dashboard_profile_and_report():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'第四阶段学习分析课','grade':'六年级','quota':20})
    created=c.post('/api/admin/students',json={'username':'phase4student','password':'student-pass-123','display_name':'成长档案学生','class_name':'六年级2班'})
    assert created.status_code==200, created.text
    sid=created.json()['student_id']
    dashboard=c.get('/api/admin/dashboard?days=30')
    assert dashboard.status_code==200, dashboard.text
    assert dashboard.json()['enabled_students'] >= 1
    profile=c.get(f'/api/admin/students/{sid}/learning-profile?days=90')
    assert profile.status_code==200 and profile.json()['student']['username']=='phase4student'
    saved=c.put(f'/api/admin/students/{sid}/learning-profile',json={
        'strengths':['观察细致','善于合作'],'interests':['科学实验'],'teacher_notes':'能够主动收集证据。'
    })
    assert saved.status_code==200, saved.text
    report=c.post(f'/api/admin/students/{sid}/learning-reports',json={'days':30,'teacher_summary':'继续加强数据比较。'})
    assert report.status_code==200, report.text
    assert report.json()['report']['teacher_summary']=='继续加强数据比较。'
    history=c.get(f'/api/admin/students/{sid}/learning-reports')
    assert history.status_code==200 and len(history.json()['reports'])==1
    # Student can see their own learning record, but not internal teacher notes.
    c.post('/api/student/login',json={'username':'phase4student','password':'student-pass-123'})
    own=c.get('/api/student/learning-profile?days=90')
    assert own.status_code==200, own.text
    assert 'teacher_notes' not in own.json()['profile']
    assert len(own.json()['reports'])==1
    assert 'teacher_notes' not in own.json()['reports'][0]['report']
    c.post('/api/student/logout')
    assert c.get('/api/student/learning-profile').status_code==401
    student_only=TestClient(app)
    student_only.post('/api/student/login',json={'username':'phase4student','password':'student-pass-123'})
    assert student_only.get('/api/admin/dashboard').status_code==401


def test_phase5_resource_upload_publish_and_student_access():
    from fastapi.testclient import TestClient
    c=TestClient(app)
    # Create a fresh classroom identity for this isolated resource-access scenario.
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'资源测试课程','grade':'六年级','quota':30})
    created=c.post('/api/admin/students',json={'username':'resource_stu','password':'student-pass-123','display_name':'资源测试学生','class_name':'六年级2班'})
    assert created.status_code==200,created.text
    # Resource endpoints are teacher-only.
    assert c.get('/api/admin/resources').status_code==200
    up=c.post('/api/admin/resources',data={'title':'水循环教材摘录','subject':'科学','grade':'六年级','unit_name':'水循环'},files={'file':('water.txt','水循环包括蒸发、凝结和降水。请观察校园积水如何变化。'.encode(),'text/plain')})
    assert up.status_code==200,up.text
    rid=up.json()['resource_id']
    assert up.json()['extracted_chars']>0
    # Student sees only published material and must be enrolled in the active course.
    assert c.post('/api/student/login',json={'username':'resource_stu','password':'student-pass-123'}).status_code==200
    assert c.get('/api/student/resources').status_code==200
    assert c.get('/api/student/resources').json()['resources']==[]
    assert c.get(f'/api/student/resources/{rid}/download').status_code==404
    c.post('/api/student/logout')
    assert c.post(f'/api/admin/resources/{rid}/publish').status_code==200
    assert c.post('/api/student/login',json={'username':'resource_stu','password':'student-pass-123'}).status_code==200
    listed=c.get('/api/student/resources')
    assert listed.status_code==200 and listed.json()['resources'][0]['title']=='水循环教材摘录'
    downloaded=c.get(f'/api/student/resources/{rid}/download')
    assert downloaded.status_code==200 and '水循环'.encode() in downloaded.content
    assert TestClient(app).get(f'/api/admin/resources/{rid}/preview').status_code==401


def test_phase5_reject_unsupported_and_oversized_resources():
    c=TestClient(app)
    c.post('/api/admin/login',json={'password':'test-admin-password'})
    bad=c.post('/api/admin/resources',files={'file':('malware.exe',b'not executable','application/octet-stream')})
    assert bad.status_code==415
    mismatch=c.post('/api/admin/resources',files={'file':('fake.pdf',b'not a pdf','application/pdf')})
    assert mismatch.status_code==400


def test_phase5_ai_planner_creates_teacher_review_draft(monkeypatch):
    import main
    from fastapi.testclient import TestClient
    proposal={'title':'校园水循环观察','subject':'科学','learning_objectives':'用观察记录描述水的变化','inquiry_question':'雨后校园的积水去了哪里？','guidance':['记录积水位置','连续观察水量变化','用蒸发和渗透解释证据'],'requirements':'提交观察记录和证据','rubric':{'criteria':[{'name':'观察记录','description':'记录清晰','points':40},{'name':'证据推理','description':'解释有依据','points':40},{'name':'表达交流','description':'表达完整','points':20}]}}
    class FakeResponse:
        status_code=200
        text=''
        def json(self): return {'choices':[{'message':{'content':__import__('json').dumps(proposal,ensure_ascii=False)}}]}
    class FakeClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def post(self,*args,**kwargs): return FakeResponse()
    monkeypatch.setattr(main.httpx,'AsyncClient',FakeClient)
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'AI备课测试课','grade':'六年级','quota':20})
    up=c.post('/api/admin/resources',files={'file':('lesson.txt','教材内容：水会蒸发。'.encode(),'text/plain')})
    assert up.status_code==200,up.text
    rid=up.json()['resource_id']
    result=c.post(f'/api/admin/resources/{rid}/generate-task',json={'grade':'六年级','subject':'科学','focus':'观察雨后积水'})
    assert result.status_code==200,result.text
    assert result.json()['status']=='draft'
    task_id=result.json()['task_id']
    with main.connect() as db:
        row=db.execute('SELECT status,source_resource_id,rubric_json FROM tasks WHERE id=?',(task_id,)).fetchone()
    assert row['status']=='draft' and row['source_resource_id']==rid
    assert __import__('json').loads(row['rubric_json'])['criteria'][0]['points']==40


def test_v31_default_password_and_removed_batch_generator():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    r=c.post('/api/admin/students',json={'username':'default123','display_name':'默认密码学生'})
    assert r.status_code==200, r.text
    assert c.post('/api/student/login',json={'username':'default123','password':'123456'}).status_code==200
    c.post('/api/student/logout')
    removed=c.post('/api/admin/students/generate',json={'count':50,'prefix':'v31student','password':'123456'})
    assert removed.status_code==404


def test_v31_rubric_weights_must_total_100():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    settings=c.get('/api/admin/evaluation-settings')
    assert settings.status_code==200 and len(settings.json()['criteria'])==5
    criteria=settings.json()['criteria']
    criteria[0]['weight']=30
    bad=c.put('/api/admin/evaluation-settings',json={'criteria':criteria})
    assert bad.status_code==400
    criteria[1]['weight']=10
    good=c.put('/api/admin/evaluation-settings',json={'criteria':criteria})
    assert good.status_code==200, good.text
    assert sum(x['weight'] for x in good.json()['criteria'])==100


def test_v31_student_can_change_default_password_voluntarily():
    c=TestClient(app)
    c.post('/api/admin/login',json={'password':'test-admin-password'})
    created=c.post('/api/admin/students',json={'username':'selfchange1','display_name':'可改密学生'})
    assert created.status_code==200
    assert c.post('/api/student/login',json={'username':'selfchange1','password':'123456'}).status_code==200
    changed=c.post('/api/student/change-password',json={'old_password':'123456','new_password':'newpass789'})
    assert changed.status_code==200, changed.text
    c.post('/api/student/logout')
    assert c.post('/api/student/login',json={'username':'selfchange1','password':'123456'}).status_code==401
    assert c.post('/api/student/login',json={'username':'selfchange1','password':'newpass789'}).status_code==200


def test_v31_excel_import_students_generates_class_student_accounts_and_template():
    import io
    from openpyxl import Workbook, load_workbook
    c=TestClient(app)
    c.post('/api/admin/login',json={'password':'test-admin-password'})
    template=c.get('/api/admin/students/import-template')
    assert template.status_code==200
    template_wb=load_workbook(io.BytesIO(template.content),read_only=True)
    assert template_wb['学生名单'].cell(1,1).value=='学生姓名'
    assert template_wb['学生名单'].cell(1,2).value=='班级'
    assert template_wb['学生名单'].cell(1,3).value=='学号'
    wb=Workbook(); ws=wb.active; ws.title='学生名单'
    ws.append(['学生姓名','班级','学号'])
    ws.append(['导入学生一','六年级1班','60101'])
    ws.append(['导入学生二','六年级1班','60102'])
    ws.append(['导入学生三','六年级2班','60201'])
    data=io.BytesIO(); wb.save(data); data.seek(0)
    r=c.post('/api/admin/students/import-excel',files={'file':('students.xlsx',data.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert r.status_code==200, r.text
    result=r.json()
    assert result['created']==3
    row_1a=next(x for x in result['students'] if x['class_name']=='六年级1班' and x['student_no']=='60101')
    row_1b=next(x for x in result['students'] if x['class_name']=='六年级1班' and x['student_no']=='60102')
    row_2a=next(x for x in result['students'] if x['class_name']=='六年级2班' and x['student_no']=='60201')
    assert row_1a['username']=='xs60101'
    assert row_1b['username']=='xs60102'
    assert row_2a['username']=='xs60201'
    assert c.post('/api/student/login',json={'username':'xs60101','password':'123456'}).status_code==200
    duplicate=io.BytesIO(); wb2=Workbook(); w2=wb2.active; w2.title='学生名单'; w2.append(['学生姓名','班级','学号']); w2.append(['重复学生','六年级1班','60101']); wb2.save(duplicate); duplicate.seek(0)
    dup=c.post('/api/admin/students/import-excel',files={'file':('duplicate.xlsx',duplicate.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert dup.status_code==200 and dup.json()['created']==0 and len(dup.json()['skipped'])==1


def test_deepseek_base_url_normalization():
    import main
    assert main.normalize_api_base('https://api.deepseek.com/v1') == 'https://api.deepseek.com'
    assert main.normalize_api_base('https://api.deepseek.com/') == 'https://api.deepseek.com'
    assert main.normalize_api_base('https://example.com/v1/') == 'https://example.com'


def test_teacher_model_connectivity_test(monkeypatch):
    import main
    class FakeResponse:
        status_code = 200
        text = ''
        def json(self):
            return {'choices': [{'message': {'content': '连接成功'}}]}
    class FakeClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def post(self, url, **kwargs):
            assert url == main.CHAT_COMPLETIONS_URL
            assert kwargs['json']['model'] == main.MODEL_TEXT
            return FakeResponse()
    monkeypatch.setattr(main.httpx, 'AsyncClient', FakeClient)
    monkeypatch.setattr(main, 'API_KEY', 'test-key')
    c = TestClient(app)
    assert c.post('/api/admin/model-test').status_code == 401
    c.post('/api/admin/login', json={'password': 'test-admin-password'})
    result = c.post('/api/admin/model-test')
    assert result.status_code == 200, result.text
    assert result.json()['ok'] is True


def test_api_key_smart_quotes_are_sanitized_and_non_ascii_rejected(monkeypatch):
    import main
    # A key pasted with Chinese smart quotes around it is normalized safely.
    assert main.clean_api_key('  “test-key”  ') == 'test-key'
    assert main.clean_api_key('“test-key') == 'test-key'
    monkeypatch.setattr(main, 'API_KEY', 'test-key')
    main.validate_api_key_header()
    monkeypatch.setattr(main, 'API_KEY', '“test-key')
    from fastapi import HTTPException
    try:
        main.validate_api_key_header()
    except HTTPException as exc:
        assert exc.status_code == 503
        assert '非 ASCII' in exc.detail
    else:
        raise AssertionError('non-ASCII API key must be rejected with a clear message')


def test_teacher_admin_independent_pages_navigation():
    c = TestClient(app)
    for view in ('home', 'create-students', 'dashboard', 'portfolio', 'quotas', 'devices', 'resources', 'tasks', 'rubric', 'submissions'):
        response = c.get('/admin', params={'view': view})
        assert response.status_code == 200
        assert 'adminLayout' in response.text
        assert f'data-page="{view}"' in response.text
    page = c.get('/admin', params={'view': 'create-students'}).text
    assert '创建学生账号' in page and '下载Excel样例文件' in page and '自动生成50个学生账号' not in page
    nav = page.split('<nav id="adminNav">',1)[1].split('</nav>',1)[0]
    assert nav.index('学生作品与评价') < nav.index('创建学生账号') < nav.index('学习成长驾驶舱') < nav.index('设备登记情况')
    assert "if(name==='submissions')loadAllSubmissions()" in page
    assert "api('/api/admin/submissions')" in page
    assert 'submissionSearch' in page
    student_page = c.get('/').text
    assert 'font-size:25px' in student_page and 'font-size:19px' in student_page
    assert '编辑草稿' in page


def test_teacher_publish_student_download_fill_and_submit_worksheet():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    assert c.post('/api/admin/courses',json={'name':'学习单流程课','grade':'六年级','quota':20}).status_code==200
    stu=c.post('/api/admin/students',json={'username':'worksheet001','password':'student-pass-123','display_name':'学习单学生','class_name':'六年级1班','student_no':'60101'})
    assert stu.status_code==200,stu.text
    task=c.post('/api/admin/tasks',json={'title':'植物观察记录','subject':'科学','inquiry_question':'观察植物生长有什么变化？','requirements':'下载学习单填写后上传'})
    assert task.status_code==200,task.text
    tid=task.json()['task_id']
    pdf=b'%PDF-1.4\n% worksheet test\n'
    up=c.post(f'/api/admin/tasks/{tid}/worksheet',files={'file':('植物观察学习单.pdf',pdf,'application/pdf')})
    assert up.status_code==200,up.text
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    assert c.post('/api/student/login',json={'username':'worksheet001','password':'student-pass-123'}).status_code==200
    tasks=c.get('/api/student/tasks').json()['tasks']
    assert tasks and tasks[0]['worksheet_original_name']=='植物观察学习单.pdf'
    dl=c.get(f'/api/student/tasks/{tid}/worksheet')
    assert dl.status_code==200 and dl.content.startswith(b'%PDF-')
    filled=b'%PDF-1.4\n% completed worksheet\n'
    submitted=c.post(f'/api/student/tasks/{tid}/submit-worksheet',files={'file':('已填写学习单.pdf',filled,'application/pdf')},data={'content':'补充说明：观察了三天'})
    assert submitted.status_code==200,submitted.text
    rows=c.get('/api/admin/submissions')
    assert rows.status_code==200 and rows.json()['total']>=1
    current=next(x for x in rows.json()['submissions'] if x['task_id']==tid and x['username']=='worksheet001')
    att=current['attachments'][0]
    assert att['kind']=='worksheet' and att['original_name']=='已填写学习单.pdf'
    assert c.get(f"/api/admin/submission-files/{submitted.json()['submission_id']}/{att['name']}").content==filled
    assert submitted.json()['attempt']==1
    assert c.get('/api/student/tasks').json()['tasks'][0]['submission_attempts']==1
    # Each task allows three worksheet submissions; the fourth is rejected server-side.
    for expected_attempt in (2, 3):
        r=c.post(f'/api/student/tasks/{tid}/submit-worksheet',files={'file':('再次提交.pdf',filled,'application/pdf')})
        assert r.status_code==200 and r.json()['attempt']==expected_attempt
    denied=c.post(f'/api/student/tasks/{tid}/submit-worksheet',files={'file':('第4次.pdf',filled,'application/pdf')})
    assert denied.status_code==429
    assert c.get('/api/student/tasks').json()['tasks'][0]['submission_attempts']==3


def test_task_reactivate_and_safe_delete():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    assert c.post('/api/admin/courses',json={'name':'任务启停测试课','grade':'六年级','quota':20}).status_code==200
    task=c.post('/api/admin/tasks',json={'title':'启停测试任务','inquiry_question':'如何观察？'})
    tid=task.json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    assert c.post(f'/api/admin/tasks/{tid}/close').status_code==200
    assert c.post(f'/api/admin/tasks/{tid}/reactivate').status_code==200
    row=next(x for x in c.get('/api/admin/tasks').json()['tasks'] if x['id']==tid)
    assert row['status']=='published'
    assert c.delete(f'/api/admin/tasks/{tid}').status_code==200


def test_student_task_page_only_worksheet_submission_and_task_context_default():
    c=TestClient(app)
    page=c.get('/').text
    assert '上传并提交学习单' in page
    assert 'task-submission-input' not in page
    assert '输入你的问题，也可以选择图片' in page
    assert 'newConversation(taskId=currentTaskId)' in page
    assert '当前AI对话围绕本任务' not in page and '围绕此任务提问' not in page
    assert '最多提交3次' in page and 'submission_attempts' in page
    assert 'chatImage' in page and 'image_url' in page and '添加图片' in page
    assert 'student-identity' in page
    assert 'topIdentity' in page and 'id="student"' in page and 'id="device"' in page
    assert 'id="quota"' in page and 'quota-inline' in page
    assert '启发式模式：AI会通过提示和追问帮助你自己思考' not in page
    assert 'modeHint' not in page
    # 学生任务卡片只展示标题/AI学科/学习目标及学习单提交操作，不再展示旧的详情字段。
    assert '探究问题：' not in page
    assert '思考步骤：' not in page
    assert '提交要求：' not in page
    assert '学习目标：' in page
    # 我的学习成长应为固定定位的弹出面板，不再插入主页面底部。
    assert 'class=\"learning-overlay hidden\"' in page
    assert 'position:fixed' in page
    assert 'closeMyLearning()' in page


def test_submission_document_text_extraction(tmp_path, monkeypatch):
    import main
    from docx import Document
    doc=Document()
    doc.add_paragraph('学生观察记录：植物每天长高2厘米。')
    file=tmp_path/'answer.docx'
    doc.save(file)
    monkeypatch.setattr(main,'TASK_UPLOAD_DIR',tmp_path)
    text=main._extract_submission_document_text([{'name':'answer.docx','original_name':'学生学习单.docx','mime':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}])
    assert '植物每天长高2厘米' in text


def test_admin_task_editor_only_exposes_title_subject_and_objectives():
    c=TestClient(app)
    page=c.get('/admin').text
    assert '学科（AI自动判定）' in page
    assert 'taskTitle' in page and 'taskSubject' in page and 'taskObjectives' in page
    assert 'taskQuestion' not in page and 'taskGuidance' not in page
    assert 'taskRequirements' not in page and 'taskRubric' not in page
    assert 'readonly' in page


def test_task_can_be_created_and_edited_with_only_visible_fields():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    assert c.post('/api/admin/courses',json={'name':'精简任务表单测试','grade':'六年级','quota':20}).status_code==200
    created=c.post('/api/admin/tasks',json={'title':'校园节水调查','subject':'科学','learning_objectives':'能够观察用水现象并记录数据'})
    assert created.status_code==200, created.text
    tid=created.json()['task_id']
    row=next(x for x in c.get('/api/admin/tasks').json()['tasks'] if x['id']==tid)
    assert row['inquiry_question']=='能够观察用水现象并记录数据'
    edited=c.put(f'/api/admin/tasks/{tid}',json={'title':'校园节水探究','subject':'科学','learning_objectives':'能够基于证据提出节水建议'})
    assert edited.status_code==200, edited.text
    row=next(x for x in c.get('/api/admin/tasks').json()['tasks'] if x['id']==tid)
    assert row['title']=='校园节水探究'
    assert row['learning_objectives']=='能够基于证据提出节水建议'
    assert row['inquiry_question']=='能够观察用水现象并记录数据'


def test_admin_can_edit_student_profile_but_not_login_account():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'学生信息编辑课','grade':'六年级','quota':10})
    created=c.post('/api/admin/students',json={'username':'editstudent','password':'student-pass-123','display_name':'改名前','class_name':'六年级3班','student_no':'30301'})
    assert created.status_code==200, created.text
    sid=created.json()['student_id']
    # A client cannot change the login account or the id.
    updated=c.put(f'/api/admin/students/{sid}',json={'display_name':'张三','class_name':'六年级4班','student_no':'30302','username':'hacked','id':999})
    assert updated.status_code==200, updated.text
    assert updated.json()['student']['username']=='editstudent'
    rows={s['id']:s for s in c.get('/api/admin/students').json()['students']}
    assert rows[sid]['username']=='editstudent'
    assert rows[sid]['display_name']=='张三'
    assert rows[sid]['class_name']=='六年级4班'
    assert rows[sid]['student_no']=='30302'
    # Blank display name is rejected.
    assert c.put(f'/api/admin/students/{sid}',json={'display_name':'  ','class_name':'六年级4班','student_no':'30302'}).status_code==400
    # Unknown student id is a 404.
    assert c.put('/api/admin/students/999999',json={'display_name':'无此人','class_name':'','student_no':''}).status_code==404
    # The original login account still works and sees the new display name.
    student=TestClient(app)
    assert student.post('/api/student/login',json={'username':'editstudent','password':'student-pass-123'}).status_code==200
    assert student.get('/api/student/me').json()['student']['display_name']=='张三'
    student.post('/api/student/logout')
    # Editing requires a teacher session.
    assert TestClient(app).put(f'/api/admin/students/{sid}',json={'display_name':'x','class_name':'','student_no':''}).status_code==401


def test_duplicate_student_number_within_class_is_rejected_on_edit():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'学号唯一性校验课','grade':'六年级','quota':10})
    first=c.post('/api/admin/students',json={'username':'uniqueno1','display_name':'甲','class_name':'六年级5班','student_no':'50101'}).json()['student_id']
    second=c.post('/api/admin/students',json={'username':'uniqueno2','display_name':'乙','class_name':'六年级5班','student_no':'50102'}).json()['student_id']
    conflict=c.put(f'/api/admin/students/{second}',json={'display_name':'乙','class_name':'六年级5班','student_no':'50101'})
    assert conflict.status_code==409, conflict.text
    # Keeping its own number is fine, and an empty number never conflicts.
    assert c.put(f'/api/admin/students/{second}',json={'display_name':'乙','class_name':'六年级5班','student_no':'50102'}).status_code==200
    assert c.put(f'/api/admin/students/{second}',json={'display_name':'乙','class_name':'六年级5班','student_no':''}).status_code==200
    assert c.put(f'/api/admin/students/{first}',json={'display_name':'甲','class_name':'六年级5班','student_no':'50101'}).status_code==200


def test_dashboard_exposes_class_and_subject_analysis_data():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'班级学科分析课','grade':'六年级','quota':10})
    c.post('/api/admin/students',json={'username':'analystu','display_name':'分析学生','class_name':'六年级6班','student_no':'60106'})
    tid=c.post('/api/admin/tasks',json={'title':'水循环观察','subject':'科学','learning_objectives':'观察水循环现象'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    student=TestClient(app)
    assert student.post('/api/student/login',json={'username':'analystu','password':'123456'}).status_code==200
    assert student.post(f'/api/student/tasks/{tid}/submit',json={'content':'周一至周五的观察记录'}).status_code==200
    payload=c.get('/api/admin/dashboard?days=30')
    assert payload.status_code==200, payload.text
    body=payload.json()
    assert 'class_subjects' in body and body['class_subjects']
    cell=next(x for x in body['class_subjects'] if x['class_name']=='六年级6班' and x['subject']=='科学')
    assert cell['submissions']>=1
    cls=next(x for x in body['classes'] if x['class_name']=='六年级6班')
    assert 'questions' in cls and 'avg_score' in cls and cls['submissions']>=1
    # The dashboard page renders the analysis containers instead of plain lists.
    page=c.get('/admin',params={'view':'dashboard'}).text
    assert 'dashMatrix' in page and 'renderClassSubjectMatrix' in page and '班级 × 学科' in page


def test_dashboard_period_supports_half_year_and_year_and_class_csv():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'周期扩展课','grade':'六年级','quota':10})
    c.post('/api/admin/students',json={'username':'periodstu','display_name':'周期学生','class_name':'六年级7班','student_no':'70107'})
    tid=c.post('/api/admin/tasks',json={'title':'四季观察','subject':'科学','learning_objectives':'观察四季变化'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    student=TestClient(app)
    assert student.post('/api/student/login',json={'username':'periodstu','password':'123456'}).status_code==200
    assert student.post(f'/api/student/tasks/{tid}/submit',json={'content':'春夏秋冬观察记录'}).status_code==200
    for days in (7,30,90,180,365):
        r=c.get(f'/api/admin/dashboard?days={days}')
        assert r.status_code==200, r.text
        assert r.json()['period_days']==days
    # Class CSV export must succeed and include the class header row.
    for days in (180,365):
        csv=c.get(f'/api/admin/dashboard/class-report.csv?days={days}')
        assert csv.status_code==200, csv.text
        assert '班级' in csv.text and '六年级7班' in csv.text
    # Out-of-range period is rejected.
    assert c.get('/api/admin/dashboard?days=0').status_code==400
    assert c.get('/api/admin/dashboard?days=400').status_code==400


def test_learning_report_respects_period_and_ai_flag():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'报告周期课','grade':'六年级','quota':10})
    sid=c.post('/api/admin/students',json={'username':'reportstu','display_name':'报告学生','class_name':'六年级8班','student_no':'80108'}).json()['student_id']
    tid=c.post('/api/admin/tasks',json={'title':'植物生长','subject':'科学','learning_objectives':'观察植物生长'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    student=TestClient(app)
    assert student.post('/api/student/login',json={'username':'reportstu','password':'123456'}).status_code==200
    assert student.post(f'/api/student/tasks/{tid}/submit',json={'content':'植物每天长高记录'}).status_code==200
    # With ai_generate=False, the report saves without calling the LLM.
    r=c.post(f'/api/admin/students/{sid}/learning-reports',json={'days':180,'ai_generate':False,'teacher_summary':'本阶段进步明显'})
    assert r.status_code==200, r.text
    body=r.json()
    assert body['report']['period_days']==180
    assert body['report']['ai_generated'] is False
    assert body['report']['teacher_summary']=='本阶段进步明显'
    # The report is persisted and listable.
    listed=c.get(f'/api/admin/students/{sid}/learning-reports').json()
    assert any(x['report']['period_days']==180 for x in listed['reports'])
    # With ai_generate=True and no real key, it should raise 502 (not silently save).
    r2=c.post(f'/api/admin/students/{sid}/learning-reports',json={'days':365,'ai_generate':True})
    assert r2.status_code in (502,503), r2.text


def test_dashboard_class_and_subject_filters_actually_narrow_statistics():
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'筛选分析课','grade':'六年级','quota':10})
    # Two classes, two subjects so filters have something to separate.
    c.post('/api/admin/students',json={'username':'filtera','display_name':'甲','class_name':'筛选甲班','student_no':'A1'})
    c.post('/api/admin/students',json={'username':'filterb','display_name':'乙','class_name':'筛选乙班','student_no':'B1'})
    t_sci=c.post('/api/admin/tasks',json={'title':'科学任务','subject':'筛选科学','learning_objectives':'观察'}).json()['task_id']
    t_chi=c.post('/api/admin/tasks',json={'title':'语文任务','subject':'筛选语文','learning_objectives':'阅读'}).json()['task_id']
    for t in (t_sci,t_chi): assert c.post(f'/api/admin/tasks/{t}/publish').status_code==200
    s=TestClient(app)
    assert s.post('/api/student/login',json={'username':'filtera','password':'123456'}).status_code==200
    assert s.post(f'/api/student/tasks/{t_sci}/submit',json={'content':'甲的科学作业'}).status_code==200
    assert s.post(f'/api/student/tasks/{t_chi}/submit',json={'content':'甲的语文作业'}).status_code==200
    s2=TestClient(app)
    assert s2.post('/api/student/login',json={'username':'filterb','password':'123456'}).status_code==200
    assert s2.post(f'/api/student/tasks/{t_sci}/submit',json={'content':'乙的科学作业'}).status_code==200
    # Options are exposed for the dropdowns.
    base=c.get('/api/admin/dashboard?days=30').json()
    assert '筛选甲班' in base['filters']['classes'] and '筛选乙班' in base['filters']['classes']
    assert '筛选科学' in base['filters']['subjects'] and '筛选语文' in base['filters']['subjects']
    # Filtering by class narrows student/submission counts to that class only.
    only_a=c.get('/api/admin/dashboard?days=30&class_name=筛选甲班').json()
    assert only_a['enabled_students']==1
    assert only_a['submissions']==2
    assert {x['class_name'] for x in only_a['classes']}=={'筛选甲班'}
    assert all(x['class_name']=='筛选甲班' for x in only_a['class_subjects'])
    # Filtering by subject narrows submissions to that subject across classes.
    only_sci=c.get('/api/admin/dashboard?days=30&subject=筛选科学').json()
    assert only_sci['submissions']==2
    assert {x['subject'] for x in only_sci['subjects']}=={'筛选科学'}
    assert {x['subject'] for x in only_sci['class_subjects']}=={'筛选科学'}
    # Class + subject together is the intersection.
    both=c.get('/api/admin/dashboard?days=30&class_name=筛选甲班&subject=筛选科学').json()
    assert both['submissions']==1
    cell=next(x for x in both['class_subjects'] if x['class_name']=='筛选甲班' and x['subject']=='筛选科学')
    assert cell['submissions']==1
    # The class chart keeps the selected class even if the subject removes all its work.
    empty=c.get('/api/admin/dashboard?days=30&class_name=筛选乙班&subject=筛选语文').json()
    assert empty['submissions']==0
    assert [x['class_name'] for x in empty['classes']]==['筛选乙班']
    # CSV export honours the same filters.
    csv=c.get('/api/admin/dashboard/class-report.csv?days=30&class_name=筛选甲班&subject=筛选科学')
    assert csv.status_code==200 and '筛选甲班' in csv.text
    assert '筛选乙班' not in csv.text
    # The dashboard page exposes the filter controls.
    page=c.get('/admin',params={'view':'dashboard'}).text
    assert 'dashClass' in page and 'dashSubject' in page and 'fillDashFilterOptions' in page


def test_every_admin_page_is_a_sibling_of_page_content():
    """All admin pages must sit directly under #pageContent.

    showPage() only toggles the ``active`` class on .admin-page elements. If a
    page ever gets nested inside another page container (a stray unclosed div
    does it), clicking its nav link sets it active while its parent stays
    display:none - the click looks like it does nothing. This guards that by
    checking every page container sits at the same div depth, one level below
    #pageContent.
    """
    import re

    page=TestClient(app).get('/admin',params={'view':'home'}).text
    tag=re.compile(r'<div\b[^>]*>|</div>')
    depth=0; page_content_depth=None; pages={}
    for m in tag.finditer(page):
        tok=m.group(0)
        if tok=='</div>':
            depth-=1
            assert depth>=0, 'unbalanced </div> in admin page'
            continue
        if 'id="pageContent"' in tok:
            page_content_depth=depth
        hit=re.search(r'data-page="([^"]+)"',tok)
        if hit:
            pages[hit.group(1)]=depth
        depth+=1
    assert depth==0, f'unclosed div left open (depth={depth})'
    expected={'home','create-students','dashboard','portfolio','quotas','devices','resources','tasks','rubric','submissions'}
    assert set(pages)==expected
    assert page_content_depth is not None
    wrong={name:d for name,d in pages.items() if d!=page_content_depth+1}
    assert not wrong, f'pages not directly under #pageContent: {wrong}'
    # The four pages that were previously swallowed must render their headings.
    for name,heading in [('resources','AI教学资源库'),('tasks','探究任务管理'),
                         ('rubric','AI作品评价设置'),('submissions','学生作品与评价')]:
        assert heading in page.split(f'data-page="{name}"',1)[1][:400], name


def test_published_resources_stay_visible_after_a_new_course_starts():
    """Published teaching materials are a shared library for students.

    Regression: the student resource list used to filter on the *active*
    course id, so material the teacher published during an earlier lesson
    silently disappeared once a new course was started - students saw an
    empty list and hitting "刷新资料" appeared to do nothing.
    """
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'共享资料第一课','grade':'六年级','quota':30})
    assert c.post('/api/admin/students',json={'username':'shared_stu','password':'student-pass-123','display_name':'共享资料学生','class_name':'六年级3班'}).status_code==200
    up=c.post('/api/admin/resources',data={'title':'跨课程共享教材','subject':'科学','grade':'六年级'},
              files={'file':('shared.txt','这是一份跨课程共享的教学资料。'.encode(),'text/plain')})
    assert up.status_code==200, up.text
    rid=up.json()['resource_id']
    # Private material must not leak to students.
    s=TestClient(app)
    assert s.post('/api/student/login',json={'username':'shared_stu','password':'student-pass-123'}).status_code==200
    assert all(x['id']!=rid for x in s.get('/api/student/resources').json()['resources'])
    assert s.get(f'/api/student/resources/{rid}/download').status_code==404
    assert c.post(f'/api/admin/resources/{rid}/publish').status_code==200
    # Other test cases may have published their own material into the shared
    # library, so check presence rather than an exact list.
    assert any(x['id']==rid for x in s.get('/api/student/resources').json()['resources'])
    # The teacher starts the next lesson: the resource must remain available.
    assert c.post('/api/admin/courses',json={'name':'共享资料第二课','grade':'六年级','quota':30}).status_code==200
    listed=s.get('/api/student/resources')
    assert listed.status_code==200, listed.text
    assert any(x['id']==rid for x in listed.json()['resources']), listed.json()
    assert s.get(f'/api/student/resources/{rid}/download').status_code==200
    # Unpublishing still hides it again.
    assert c.post(f'/api/admin/resources/{rid}/unpublish').status_code==200
    assert all(x['id']!=rid for x in s.get('/api/student/resources').json()['resources'])
    assert s.get(f'/api/student/resources/{rid}/download').status_code==404


def test_student_resource_page_reports_refresh_state():
    """The student page must always give visible feedback on refresh."""
    page=TestClient(app).get('/').text
    assert '刷新资料' in page and '刷新中…' in page
    assert '共 ' in page and '份资料 · 更新于' in page
    # A failure path exists instead of silently doing nothing.
    assert '资料加载失败' in page and 'cache:' in page.replace(' ','')


def test_running_the_file_directly_registers_every_phase():
    """`python main.py` must serve all routes, not just phase 1-3.

    Regression: the ``if __name__ == '__main__'`` block used to sit in the
    middle of main.py, so everything declared after it (phase 4 dashboard and
    phase 5 library/task/rubric routes) was never registered when the file was
    started directly - the teacher backend silently 404'd on those pages.
    """
    source=(Path(__file__).resolve().parent.parent/'main.py').read_text(encoding='utf-8')
    marker=source.find("if __name__=='__main__'")
    assert marker>0, 'entry block missing'
    # Nothing executable may follow the entry block: no new route decorators,
    # no schema setup. That keeps `python main.py` identical to importing.
    after=source[marker:]
    assert '@app.' not in after.split('uvicorn.run',1)[-1], 'routes declared after the __main__ block'
    assert 'CREATE TABLE' not in after, 'schema setup after the __main__ block'
    # And the routes the backend pages rely on are really registered.
    paths={getattr(r,'path','') for r in app.routes}
    for path in ['/api/admin/resources','/api/admin/tasks','/api/admin/evaluation-settings',
                 '/api/admin/dashboard','/api/admin/submissions','/api/student/resources']:
        assert path in paths, path


def test_batch_ai_evaluate_clears_the_pending_queue(monkeypatch):
    """The review page must be able to grade many submissions in one action.

    One failing item inside a batch must never abort the rest, otherwise a
    single unreadable worksheet would block the whole pending queue.
    """
    import json
    import main
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'批量评价课','grade':'六年级','quota':10})
    for i,username in enumerate(['batchstu1','batchstu2','batchstu3']):
        created=c.post('/api/admin/students',json={'username':username,'password':'student-pass-123',
                        'display_name':'批量学生'+str(i+1),'class_name':'六年级9班','student_no':'90%03d'%(i+1)})
        assert created.status_code==200, created.text
    tid=c.post('/api/admin/tasks',json={'title':'批量评价任务','subject':'信息科技',
              'learning_objectives':'学会用AI辅助实现算法'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    for username in ('batchstu1','batchstu2'):
        assert c.post('/api/student/login',json={'username':username,'password':'student-pass-123'}).status_code==200
        assert c.post(f'/api/student/tasks/{tid}/submit',json={'content':'我照着流程图核对了循环条件。'}).status_code==200
        c.post('/api/student/logout')
    submission_ids=[s['submission_id'] for s in c.get('/api/admin/submissions').json()['submissions'] if s['task_id']==tid]
    assert len(submission_ids)==2
    # Pin the rubric so the fake AI scores line up with whatever an earlier test left behind.
    rubric=c.put('/api/admin/evaluation-settings',json={'criteria':[
        {'name':'维度'+str(i+1),'weight':20,'description':'维度说明'} for i in range(5)]})
    assert rubric.status_code==200, rubric.text
    counts=c.get('/api/admin/submissions').json()['counts']
    assert counts['pending']>=2 and counts['all']==counts['pending']+counts['reviewed']
    # An empty selection or an oversized batch is rejected before costing API calls.
    assert c.post('/api/admin/submissions/batch-ai-evaluate',json={'submission_ids':[]}).status_code==400
    assert c.post('/api/admin/submissions/batch-ai-evaluate',json={'submission_ids':list(range(1,26))}).status_code==400
    payload={'criteria':[{'name':'维度','score':16} for _ in range(5)],'feedback':'结构清晰',
             'strengths':['写清了验证过程'],'improvements':['补上边界数据']}
    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'choices':[{'message':{'content':json.dumps(payload,ensure_ascii=False)}}]}
    class FakeClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def post(self,*args,**kwargs): return FakeResponse()
    monkeypatch.setattr(main.httpx,'AsyncClient',FakeClient)
    batch=c.post('/api/admin/submissions/batch-ai-evaluate',json={'submission_ids':submission_ids+[999999]})
    assert batch.status_code==200, batch.text
    body=batch.json()
    assert body['total']==3 and body['succeeded']==2 and body['failed']==1
    failures=[r for r in body['results'] if not r['ok']]
    assert failures and failures[0]['submission_id']==999999 and failures[0]['error']
    assert all(abs(r['score']-80)<0.01 for r in body['results'] if r['ok'])
    refreshed={s['submission_id']:s for s in c.get('/api/admin/submissions').json()['submissions']}
    for submission_id in submission_ids:
        assert refreshed[submission_id]['status']=='reviewed'
        assert refreshed[submission_id]['score']==80


def test_teacher_can_delete_a_student_account_after_second_confirmation():
    """Deleting an account must remove its work, evaluation and enrolment.

    The preview endpoint feeds the second confirmation dialog, so it has to
    report the real amount of data that will be destroyed.
    """
    import main
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'删除账号课','grade':'六年级','quota':10})
    created=c.post('/api/admin/students',json={'username':'deletestu','password':'student-pass-123',
                    'display_name':'待删除学生','class_name':'六年级8班','student_no':'80801'})
    assert created.status_code==200, created.text
    sid=created.json()['student_id']
    tid=c.post('/api/admin/tasks',json={'title':'删除测试任务','subject':'科学','learning_objectives':'观察现象'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    assert c.post('/api/student/login',json={'username':'deletestu','password':'student-pass-123'}).status_code==200
    assert c.post(f'/api/student/tasks/{tid}/submit',json={'content':'这是我的作品说明。'}).status_code==200
    c.post('/api/student/logout')
    mine=[s for s in c.get('/api/admin/submissions').json()['submissions'] if s['student_id']==sid]
    assert len(mine)==1
    assert c.post(f"/api/admin/submissions/{mine[0]['submission_id']}/evaluate",
                  json={'score':88,'feedback':'证据充分'}).status_code==200
    preview=c.get(f'/api/admin/students/{sid}/deletion-preview')
    assert preview.status_code==200, preview.text
    body=preview.json()
    assert body['student']['username']=='deletestu'
    assert body['counts']['submissions']==1 and body['counts']['evaluations']==1
    assert body['counts']['courses']>=1
    # Only a signed-in teacher may delete, and unknown ids are a 404.
    assert TestClient(app).delete(f'/api/admin/students/{sid}').status_code==401
    assert c.delete('/api/admin/students/999999').status_code==404
    deleted=c.delete(f'/api/admin/students/{sid}')
    assert deleted.status_code==200, deleted.text
    assert deleted.json()['counts']['submissions']==1
    assert all(s['id']!=sid for s in c.get('/api/admin/students').json()['students'])
    assert all(s['student_id']!=sid for s in c.get('/api/admin/submissions').json()['submissions'])
    assert c.get(f'/api/admin/students/{sid}/deletion-preview').status_code==404
    assert c.post('/api/student/login',json={'username':'deletestu','password':'student-pass-123'}).status_code==401
    with main.connect() as db:
        assert db.execute('SELECT COUNT(*) n FROM course_students WHERE student_id=?',(sid,)).fetchone()['n']==0
        assert db.execute('SELECT COUNT(*) n FROM learning_profiles WHERE student_id=?',(sid,)).fetchone()['n']==0
        # The audit trail of the deletion itself is kept on purpose.
        assert db.execute("SELECT COUNT(*) n FROM audit_logs WHERE action='student_deleted' AND target_id=?",(sid,)).fetchone()['n']==1


def test_teacher_reference_answer_becomes_the_grading_basis(tmp_path, monkeypatch):
    """An uploaded teacher worksheet must be fed to the model and drive scores.

    Without it the model still grades on its own; with it the prompt has to say
    so explicitly, otherwise the reference is just wasted context.
    """
    import io, json
    import main
    from docx import Document
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'参考答案课','grade':'六年级','quota':10})
    created=c.post('/api/admin/students',json={'username':'refstu','password':'student-pass-123',
                    'display_name':'参考学生','class_name':'六年级7班','student_no':'70701'})
    assert created.status_code==200, created.text
    tid=c.post('/api/admin/tasks',json={'title':'参考答案任务','subject':'科学',
              'learning_objectives':'观察植物生长','inquiry_question':'植物每天长高多少？'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    assert c.post('/api/student/login',json={'username':'refstu','password':'student-pass-123'}).status_code==200
    assert c.post(f'/api/student/tasks/{tid}/submit',json={'content':'我的记录：每天约2厘米。'}).status_code==200
    c.post('/api/student/logout')
    submission_id=[s['submission_id'] for s in c.get('/api/admin/submissions').json()['submissions']
                   if s['task_id']==tid][0]
    # Nothing uploaded yet: the API has to say so instead of inventing a reference.
    empty=c.get(f'/api/admin/tasks/{tid}/reference-answer')
    assert empty.status_code==200 and empty.json()['reference'] is None
    assert c.delete(f'/api/admin/tasks/{tid}/reference-answer').status_code==404
    # Unsupported file types and unusable content are rejected immediately.
    assert c.post(f'/api/admin/tasks/{tid}/reference-answer',
                  files={'file':('photo.png',b'\x89PNG\r\n','image/png')}).status_code==400
    assert c.post(f'/api/admin/tasks/{tid}/reference-answer',
                  files={'file':('blank.docx',b'','application/vnd.openxmlformats-officedocument.wordprocessingml.document')}).status_code==400
    blank=io.BytesIO(); Document().save(blank)
    assert c.post(f'/api/admin/tasks/{tid}/reference-answer',
                  files={'file':('blank.docx',blank.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}).status_code==422
    doc=Document(); doc.add_paragraph('参考答案：植物每天长高2厘米，连续观察五天共长高10厘米。')
    doc.add_paragraph('结论：光照充足的实验组生长更快，说明阳光影响植物生长速度。')
    buf=io.BytesIO(); doc.save(buf)
    uploaded=c.post(f'/api/admin/tasks/{tid}/reference-answer',
                    files={'file':('教师参考答案.docx',buf.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
    assert uploaded.status_code==200, uploaded.text
    body=uploaded.json()['reference']
    assert body['original_name']=='教师参考答案.docx' and body['chars']>=30
    assert '植物每天长高2厘米' in body['preview']
    tasks={t['id']:t for t in c.get('/api/admin/tasks').json()['tasks']}
    assert tasks[tid]['reference_original_name']=='教师参考答案.docx'
    prompts=[]
    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {'choices':[{'message':{'content':json.dumps({
            'criteria':[{'name':'维度','score':16} for _ in range(5)],'feedback':'与参考答案一致',
            'strengths':['数据记录完整'],'improvements':['补充单位']},ensure_ascii=False)}}]}
    class FakeClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def post(self,url,**kwargs):
            prompts.append(json.dumps(kwargs.get('json',{}),ensure_ascii=False)); return FakeResponse()
    monkeypatch.setattr(main.httpx,'AsyncClient',FakeClient)
    graded=c.post(f'/api/admin/submissions/{submission_id}/ai-evaluate')
    assert graded.status_code==200, graded.text
    assert graded.json()['reference_used'] is True
    assert graded.json()['rubric']['reference']['original_name']=='教师参考答案.docx'
    assert '教师参考答案' in prompts[0] and '植物每天长高2厘米' in prompts[0]
    assert '评分基准' in prompts[0]
    # The review list tells the page which cards were graded against a reference.
    row=[s for s in c.get('/api/admin/submissions').json()['submissions'] if s['submission_id']==submission_id][0]
    assert row['reference_used'] is True and row['has_reference'] is True
    # Downloading keeps the teacher's original file name.
    download=c.get(f'/api/admin/tasks/{tid}/reference-answer/file')
    assert download.status_code==200 and download.content==buf.getvalue()
    # Replacing the file keeps one row per task, not a growing pile.
    second=Document(); second.add_paragraph('修订版参考答案：植物每天约1.8厘米。')
    buf2=io.BytesIO(); second.save(buf2)
    again=c.post(f'/api/admin/tasks/{tid}/reference-answer',
                 files={'file':('修订版.docx',buf2.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
    assert again.status_code==200, again.text
    assert c.get('/api/admin/reference-answers').json()['count']>=1
    # After deleting it the model falls back to grading on its own.
    assert c.delete(f'/api/admin/tasks/{tid}/reference-answer').status_code==200
    assert c.get(f'/api/admin/tasks/{tid}/reference-answer').json()['reference'] is None
    prompts.clear()
    fallback=c.post(f'/api/admin/submissions/{submission_id}/ai-evaluate')
    assert fallback.status_code==200, fallback.text
    assert fallback.json()['reference_used'] is False
    assert '教师参考答案' not in prompts[0]
    assert c.post(f'/api/admin/tasks/999999/reference-answer',
                  files={'file':('x.docx',buf2.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}).status_code==404


def test_identical_worksheet_earns_full_marks_against_its_own_reference(monkeypatch):
    """Submitting the teacher's own worksheet must score 100, without asking the model.

    Reproduction of the reported bug: the teacher uploaded a filled worksheet as the
    reference, then the same file was submitted as a student work, and the model
    returned 73. With the reference as the pass line, identical work is by
    definition a full-marks answer, so no model judgement is involved at all.
    """
    import io, json
    import main
    from docx import Document
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    c.post('/api/admin/courses',json={'name':'满分核对课','grade':'六年级','quota':10})
    created=c.post('/api/admin/students',json={'username':'samefile','password':'student-pass-123',
                    'display_name':'同文件学生','class_name':'六年级6班','student_no':'60601'})
    assert created.status_code==200, created.text
    tid=c.post('/api/admin/tasks',json={'title':'满分核对任务','subject':'信息科技',
              'learning_objectives':'用同余法解韩信点兵'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code==200
    doc=Document()
    doc.add_paragraph('任务一：剩下的人数在1000到1100之间，除以3余2、除以5余3、除以7余2，三个条件要同时满足。')
    doc.add_paragraph('任务三：range(1000,1100) 取不到1100，判断条件应该用 and 而不是 or。')
    buf=io.BytesIO(); doc.save(buf); payload=buf.getvalue()
    uploaded=c.post(f'/api/admin/tasks/{tid}/reference-answer',
                    files={'file':('教师参考答案.docx',payload,'application/vnd.openxmlformats-officedocument.wordprocessingml.document')})
    assert uploaded.status_code==200, uploaded.text
    assert c.post('/api/student/login',json={'username':'samefile','password':'student-pass-123'}).status_code==200
    submitted=c.post(f'/api/student/tasks/{tid}/submit-worksheet',
                     files={'file':('教师参考答案.docx',payload,'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
                     data={'content':''})
    assert submitted.status_code==200, submitted.text
    submission_id=submitted.json()['submission_id']
    c.post('/api/student/logout')
    calls=[]
    class FakeClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def post(self,*args,**kwargs):
            calls.append(kwargs.get('json',{})); raise AssertionError('完全相同的学习单不该调用模型')
    monkeypatch.setattr(main.httpx,'AsyncClient',FakeClient)
    graded=c.post(f'/api/admin/submissions/{submission_id}/ai-evaluate')
    assert graded.status_code==200, graded.text
    body=graded.json()
    assert calls==[], 'identical worksheet must not be sent to the model'
    assert body['score']==100 and body['reference_identical'] is True and body['reference_match']==1.0
    assert all(ct['score']==ct['weight'] for ct in body['rubric']['criteria'])
    assert body['rubric']['reference']['identical'] is True
    assert '一致' in body['feedback']
    row=[s for s in c.get('/api/admin/submissions').json()['submissions'] if s['submission_id']==submission_id][0]
    assert row['reference_identical'] is True and row['score']==100
    # A merely similar (not identical) worksheet still goes through the model, and the
    # prompt must forbid deducting for things the reference itself does not contain.
    other=Document(); other.add_paragraph('任务一：剩下的人数在1000到1100之间，除以3余2、除以5余3。')
    buf2=io.BytesIO(); other.save(buf2)
    assert c.post('/api/student/login',json={'username':'samefile','password':'student-pass-123'}).status_code==200
    assert c.post(f'/api/student/tasks/{tid}/submit-worksheet',
                  files={'file':('我的任务单.docx',buf2.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
                  data={'content':''}).status_code==200
    c.post('/api/student/logout')
    class ScoringClient:
        def __init__(self,*args,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): return False
        async def post(self,url,**kwargs):
            calls.append(kwargs.get('json',{}))
            return type('R',(),{'raise_for_status':lambda self: None,
                'json':lambda self: {'choices':[{'message':{'content':json.dumps({
                    'criteria':[{'name':'维度','score':16} for _ in range(5)],'feedback':'与参考答案基本一致'},ensure_ascii=False)}}]}})()
    monkeypatch.setattr(main.httpx,'AsyncClient',ScoringClient)
    again=c.post(f'/api/admin/submissions/{submission_id}/ai-evaluate')
    assert again.status_code==200, again.text
    assert len(calls)==1
    prompt=calls[0]['messages'][1]['content'][0]['text']
    assert '达标样本' in prompt and '不许扣分' in prompt
    # 维度批注会原样显示给学生，所以提示词要求那里只诊断问题、不给答案
    assert '禁止写出正确答案' in prompt
    assert 'comment 会原样显示给学生' in prompt
    assert again.json()['reference_identical'] is False
    assert 0.5<again.json()['reference_match']<0.995


def test_dimension_comment_never_spells_out_the_answer():
    import main
    raw=('范围一栏你写的是“10 到 1100”，应为“1000 到 1100”；'
         '第三空你写的是空白，应为“同时”。范围起点少了两个 0，会让后面所有推算都落在错误区间里。')
    cleaned=main._strip_answer_hints(raw)
    assert '应为' not in cleaned and '1000 到 1100' not in cleaned
    assert '少了两个 0' in cleaned
    # 本来就没写答案的批注要原样保留
    plain='三个余数条件你都抓准了，这是解题的关键。'
    assert main._strip_answer_hints(plain)==plain
    # “你的判断是正确的”这类叙述不能被误当成“正确答案是”
    keep='你的判断是正确的，但只记了一组数据。'
    assert main._strip_answer_hints(keep)==keep
    # 整段都在给答案时退回一句可用的提示，不能留空盒子
    assert main._strip_answer_hints('应为“同余法”。')==main._FALLBACK_COMMENT


def test_student_view_orders_score_summary_then_dimensions():
    import main
    rubric={'criteria':[{'name':'探究','weight':20,'score':10,
                         'comment':'这一空没有填，应为“同时”。'}],
            'improvements':['任务一第 1 空 → 这样改：改为“1000 到 1100”'],
            'student_feedback':'你抓住了三个余数条件，方向是对的。'}
    view=main._student_evaluation_view(rubric,'教师看的完整评语',70)
    assert '应为' not in view['dimensions'][0]['comment']
    page=Path(main.__file__).with_name('static').joinpath('student.html').read_text(encoding='utf-8')
    # 总评必须排在分数之后、五维度之前，且直接展开（没有 details 折叠）
    order=[page.index("className='eval-score'"),page.index("textContent='总评'"),
           page.index("'五维度评价'")]
    assert order==sorted(order), order
    assert '查看总评' not in page and "'总评'" in page
    assert "'需要修改的地方'" not in page, '五维度批注已含修改建议，不再单列清单'
    assert 't.revisions' not in page


def test_text_similarity_ignores_spacing_and_punctuation():
    import main
    assert main._text_similarity('任务一：1000 到 1100。','任务一 1000到1100')==1.0
    assert main._text_similarity('','任何内容')==0.0
    assert main._text_similarity('完全不同的内容','另一个答案')<0.5
    assert 0<main._text_similarity('任务一：1000到1100之间','任务一：1000到1100之间，并说明原因')<1


def test_student_side_never_sees_the_reference_answer(monkeypatch):
    """The reference worksheet is a teacher-side tool, and students must not read it.

    The reported problem: a student who answered differently got feedback that said
    "参考答案为……，你写的是……", which hands over the answer instead of the method.
    Student payloads keep only score → five dimensions → what to fix, and the
    dimension comments, improvement list and summary are all filtered.
    """
    import io, json
    import main
    from docx import Document

    # Filter unit: the clause that names the reference disappears, the diagnosis stays.
    assert main._strip_reference_mentions('你在任务一写对了判断条件。参考答案为 range(1000,1101)。') == '你在任务一写对了判断条件。'
    assert main._strip_reference_mentions('与参考答案相比，任务二只验算了一组。其余步骤完整。') == '任务二只验算了一组。其余步骤完整。'
    # A quoted value that itself contains a stop must not be cut in half.
    assert main._strip_reference_mentions('“比同余法多算多少次”处，参考答案为“枚举法；约290次”，学生写的是“600”，扣5分。') \
        == '“比同余法多算多少次”处，学生写的是“600”，扣5分。'
    assert not main._broken_fragment(main._strip_reference_mentions(
        '“比同余法多算多少次”处，参考答案为“枚举法；约290次”，学生写的是“600”，扣5分。'))
    assert main._strip_reference_mentions('任务三的提示词写反了，应该先问条件。') == '任务三的提示词写反了，应该先问条件。'
    assert main._strip_reference_mentions('参考答案是唯一评分基准。') == ''
    # A full-mark dimension must never be told it "didn't do enough".
    full = main._student_evaluation_view({'criteria':[{'name':'表达','weight':20,'score':20,
             'comment':'与参考答案一致。'}]}, '整体不错。', 100)
    assert full['dimensions'][0]['comment'] == main._FULL_COMMENT
    assert '没做到位' not in full['dimensions'][0]['comment']
    # When nothing survives, the student still gets a usable summary built from the fixes.
    view = main._student_evaluation_view({'improvements':['任务二：只验算了一组 → 这样改：换个数字再算一次']},
                                         '参考答案为 range(1000,1101)。', 63)
    assert '参考答案' not in view['summary'] and '63' in view['summary'] and '任务二' in view['summary']

    c = TestClient(app)
    assert c.post('/api/admin/login', json={'password':'test-admin-password'}).status_code == 200
    c.post('/api/admin/courses', json={'name':'参考答案不回流课','grade':'六年级','quota':10})
    assert c.post('/api/admin/students', json={'username':'norefstudent','password':'student-pass-123',
                   'display_name':'对照学生','class_name':'六年级7班','student_no':'70701'}).status_code == 200
    tid = c.post('/api/admin/tasks', json={'title':'韩信点兵对照任务','subject':'信息科技',
                 'learning_objectives':'用同余法解韩信点兵'}).json()['task_id']
    assert c.post(f'/api/admin/tasks/{tid}/publish').status_code == 200
    ref = Document(); ref.add_paragraph('任务三：range(1000,1101) 才能取到 1100，判断条件用 and。')
    ref_buf = io.BytesIO(); ref.save(ref_buf)
    assert c.post(f'/api/admin/tasks/{tid}/reference-answer',
                  files={'file':('教师参考答案.docx', ref_buf.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}).status_code == 200
    work = Document(); work.add_paragraph('任务三：range(1000,1100) 里 1100 取不到，条件要用 and。')
    work_buf = io.BytesIO(); work.save(work_buf)
    assert c.post('/api/student/login', json={'username':'norefstudent','password':'student-pass-123'}).status_code == 200
    submitted = c.post(f'/api/student/tasks/{tid}/submit-worksheet',
                       files={'file':('我的任务单.docx', work_buf.getvalue(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},
                       data={'content':''})
    assert submitted.status_code == 200, submitted.text
    submission_id = submitted.json()['submission_id']
    c.post('/api/student/logout')

    class ScoringClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def post(self, url, **kwargs):
            reply = {'criteria':[
                        {'name':'维度%d'%i,'score':14,
                         'comment':'参考答案为 range(1000,1101)，你写的是 range(1000,1100)。' if i==1 else '这一项写得对。'}
                        for i in range(5)],
                     'total_score':70,
                     'feedback':'与参考答案相比，任务三的 range 少了一位；其余步骤完整。',
                     'student_feedback':'你在任务三发现了 1100 取不到，这一点判断是对的。把 range 的结束值改成 1101 就更完整了。',
                     'strengths':['任务三判断条件用对了'],
                     'improvements':['任务三：range 结束值写成 1100 → 这样改：改成 range(1000,1101)',
                                     '参考答案里没有写检验过程，可以先不用管']}
            return type('R',(),{'raise_for_status':lambda self: None,
                'json':lambda self: {'choices':[{'message':{'content':json.dumps(reply,ensure_ascii=False)}}]}})()
    monkeypatch.setattr(main.httpx, 'AsyncClient', ScoringClient)
    graded = c.post(f'/api/admin/submissions/{submission_id}/ai-evaluate')
    assert graded.status_code == 200, graded.text
    body = graded.json()
    # The teacher still sees the reference comparison — that is the grading record.
    assert '参考答案' in body['feedback']
    assert '参考答案' in body['rubric']['criteria'][1]['comment']
    assert body['rubric']['student_feedback'].startswith('你在任务三')

    # Student list: score first, then the overall comment, then five dimensions. No reference,
    # and no duplicated "things to fix" list — each dimension's comment carries the fix.
    assert c.post('/api/student/login', json={'username':'norefstudent','password':'student-pass-123'}).status_code == 200
    tasks = c.get('/api/student/tasks').json()['tasks']
    mine = [t for t in tasks if t['id'] == tid][0]
    assert mine['score'] == 70
    assert len(mine['criteria']) == 5 and mine['criteria'][0]['weight'] == 20
    assert mine['feedback'] == body['rubric']['student_feedback']
    assert 'revisions' not in mine
    assert 'reference' not in mine and 'evaluation_rubric' not in mine
    dumped = json.dumps(mine, ensure_ascii=False)
    assert '参考答案' not in dumped and '评分基准' not in dumped
    detail = c.get(f'/api/student/tasks/{tid}/feedback').json()
    assert '参考答案' not in json.dumps(detail, ensure_ascii=False)
    assert 'improvements' not in detail['rubric']
    profile = c.get('/api/student/learning-profile?days=90').json()
    assert all('参考答案' not in (t['feedback'] or '') for t in profile['tasks'])
    c.post('/api/student/logout')


def test_review_pages_render_score_then_summary_then_dimensions():
    """Both pages show the number first, then the overall comment, then the five dimensions.
    Neither page repeats a separate "things to fix" list."""
    student_page = TestClient(app).get('/').text
    assert 'function renderEvaluation' in student_page and 'renderEvaluation(t)' in student_page
    assert "'五维度评价'" in student_page and "'总评'" in student_page
    assert "'需要修改的地方'" not in student_page and 't.revisions' not in student_page
    admin_page = TestClient(app).get('/admin').text
    assert 'function renderAdminEvaluation' in admin_page and 'renderAdminEvaluation(s)' in admin_page
    assert "'五维度评价'" in admin_page
    assert "'需要修改的地方'" not in admin_page and 'rubric.improvements' not in admin_page


def test_student_evaluation_state_fires_after_teacher_reviews_again():
    """学生重交 → 教师重评：状态指纹变化，学生端据此自动刷新，且不回放上一轮评价。"""
    import io
    from docx import Document
    admin = TestClient(app)
    assert admin.post('/api/admin/login', json={'password':'test-admin-password'}).status_code == 200
    assert admin.post('/api/admin/courses', json={'name':'自动刷新课','grade':'六年级','quota':30}).status_code == 200
    created = admin.post('/api/admin/students', json={'username':'autorefresh01','password':'student-pass-123',
                         'display_name':'刷新学生','class_name':'六年级8班','student_no':'80801'})
    assert created.status_code == 200, created.text
    tid = admin.post('/api/admin/tasks', json={'title':'自动刷新任务','subject':'信息科技',
                     'learning_objectives':'测试评价刷新'}).json()['task_id']
    assert admin.post(f'/api/admin/tasks/{tid}/publish').status_code == 200

    def worksheet(text):
        d = Document(); d.add_paragraph(text); buf = io.BytesIO(); d.save(buf); return buf.getvalue()
    docx_mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

    student = TestClient(app)
    assert student.post('/api/student/login', json={'username':'student001','password':'student-pass-123'}).status_code == 200
    first = student.post(f'/api/student/tasks/{tid}/submit-worksheet',
                         files={'file':('第一次.docx', worksheet('任务一：1000 到 1100。'), docx_mime)},
                         data={'content':''})
    assert first.status_code == 200, first.text
    sid = first.json()['submission_id']
    before = student.get('/api/student/evaluation-state').json()
    assert before['pending'] == 1 and before['reviewed'] == 0

    rubric = {'criteria':[{'name':'维度%d'%i,'weight':20,'score':18,
                           'comment':'第 %d 项写清了思路。'%i} for i in range(1,6)]}
    assert admin.post(f'/api/admin/submissions/{sid}/evaluate',
                      json={'score':88,'feedback':'整体完成度好。','rubric':rubric}).status_code == 200
    graded = student.get('/api/student/evaluation-state').json()
    assert graded['reviewed'] == 1 and graded['stamp'] != before['stamp']
    mine = [t for t in student.get('/api/student/tasks').json()['tasks'] if t['id'] == tid][0]
    assert mine['score'] == 88 and len(mine['criteria']) == 5 and 'revisions' not in mine

    # 学生更新学习单：回到待评价，旧分数不再冒充本次结果
    second = student.post(f'/api/student/tasks/{tid}/submit-worksheet',
                          files={'file':('第二次.docx', worksheet('任务一：1000 到 1100，并说明原因。'), docx_mime)},
                          data={'content':''})
    assert second.status_code == 200, second.text
    waiting = student.get('/api/student/evaluation-state').json()
    assert waiting['pending'] == 1 and waiting['reviewed'] == 0 and waiting['stamp'] != graded['stamp']
    assert student.get(f'/api/student/tasks/{tid}/feedback').json()['score'] is None

    # 教师重新评价：指纹再次变化，学生端据此刷新一次
    assert admin.post(f'/api/admin/submissions/{sid}/evaluate',
                      json={'score':92,'feedback':'补充说明后更完整。','rubric':rubric}).status_code == 200
    again = student.get('/api/student/evaluation-state').json()
    assert again['reviewed'] == 1 and again['stamp'] != waiting['stamp']
    assert again['latest_eval_at'] >= graded['latest_eval_at']
    mine = [t for t in student.get('/api/student/tasks').json()['tasks'] if t['id'] == tid][0]
    assert mine['score'] == 92

    page = student.get('/').text
    assert '/api/student/evaluation-state' in page and 'startEvaluationWatch' in page


def test_review_page_offers_status_filter_bulk_ai_and_delete_confirmation():
    """The teacher backend must expose the new review and deletion controls."""
    page=TestClient(app).get('/admin').text
    for hook in ('submissionStatusSeg','setSubmissionStatusFilter','submissionSelectAll',
                 'toggleSelectAllVisible','batchAIButton','batchAIEvaluate','batch-ai-evaluate',
                 'submissionTaskFilter','batchAIProgressBar','studentDeleteMask','openStudentDelete',
                 'confirmStudentDelete','syncStudentDeleteButton','deletion-preview',
                 'referenceAnswerMask','referenceAnswerNote','openReferenceAnswer',
                 'uploadReferenceAnswer','deleteReferenceAnswer','loadReferenceAnswer',
                 'syncReferenceBar','reference-answers'):
        assert hook in page, hook
    assert page.count('id="studentDeleteBtn"')==1
    # Filtering by state and by task must be reflected in the visible cards.
    assert "submissionStatusFilter==='pending'" in page and "submissionStatusFilter==='reviewed'" in page


def test_chat_prompt_asks_for_plain_text_instead_of_latex():
    """The student chat box renders plain text, so the model must not emit LaTeX.

    Without this rule the model answers maths questions with \\( \\) / \\pmod /
    \\frac, and all a sixth-grader sees is a wall of backslashes.
    """
    import main
    for mode in ('guided', 'normal'):
        prompt = main.chat_system_prompt(mode)
        assert 'LaTeX' in prompt and '不要使用' in prompt
        assert '（mod 3）' not in prompt  # 提示词里给的是半角写法，避免示范错
        assert 'N ≡ 2 (mod 3)' in prompt
    assert main.chat_system_prompt('guided') != main.chat_system_prompt('normal')
    assert main.strip_math_delimiters('设 \\(N\\) 满足 \\[N\\equiv 2\\pmod 3\\]') == '设 N 满足 N\\equiv 2\\pmod 3'
    assert main.strip_math_delimiters('') == '' and main.strip_math_delimiters(None) == ''


def test_student_page_converts_leftover_math_markup_before_rendering():
    """Old messages in the database may still hold LaTeX; the page must clean them."""
    page = TestClient(app).get('/').text
    assert 'function plainMath' in page
    # 渲染入口都接上了转换：AI 气泡、流式分段、教师反馈
    assert "textContent=who==='ai'?plainMath(text):text" in page
    assert 'plainMath(answer)' in page
    assert 'plainMath(t.feedback' in page.replace('\n', '')
    assert r"\pmod" in page and '(mod $1)' in page  # 规则本身要在页面里
    admin = TestClient(app).get('/admin').text
    assert 'function plainMath' in admin
    assert 'plainMath(report.ai_report)' in admin
    assert 'plainMath(s.feedback)' in admin


def test_top_bar_rows_and_admin_session_survive_refresh():
    """顶栏分两行对齐；教师端刷新时先探测会话，别把人踢回登录框。"""
    student = TestClient(app).get('/').text
    # 第一行是标题+操作按钮，学生信息单独一行：靠 .top-row 把 identity 挪出第一行
    assert '<div class="top-row"><strong>' in student.replace('\n', '')
    assert '</div></div><div class="top-identity hidden" id="topIdentity">' in student.replace('\n', '')
    assert student.index('top-row') < student.index('id="topIdentity"')
    assert '.top{background:#173b68;color:white;padding:14px' in student
    assert 'flex-direction:column' in student

    admin = TestClient(app).get('/admin').text
    # 刷新后要有会话探测，否则 cookie 有效也会停在登录框
    assert 'async function boot' in admin and "DOMContentLoaded',boot" in admin
    assert "await api('/api/admin/overview')" in admin
    # 探测成功要真正切到后台界面，而不是只把数据塞进去
    assert "$('login').classList.add('hidden');$('app').classList.remove('hidden');" in admin


def test_course_classes_scope_edit_and_resume():
    """创建课堂时按班级加入；之后可编辑加入的班级；停用的课堂能重新启用。"""
    c=TestClient(app)
    assert c.post('/api/admin/login',json={'password':'test-admin-password'}).status_code==200
    for username,name,cls,no in [('cls1a','甲一','六年级1班','1101'),('cls1b','甲二','六年级1班','1102'),
                                 ('cls2a','乙一','六年级2班','2201'),('nocls','丙一','','3301')]:
        r=c.post('/api/admin/students',json={'username':username,'password':'student-pass-123',
                                             'display_name':name,'class_name':cls,'student_no':no})
        assert r.status_code==200, r.text

    classes={x['name']:x for x in c.get('/api/admin/classes').json()['classes']}
    assert '未分班' in classes and classes['六年级1班']['enabled']>=2

    # 只让六年级1班加入
    r=c.post('/api/admin/courses',json={'name':'按班建课','grade':'六年级','quota':20,'classes':['六年级1班']})
    assert r.status_code==200, r.text
    cid=r.json()['course_id']
    overview=c.get('/api/admin/overview').json()
    assert overview['course']['id']==cid
    enrolled={x['username'] for x in overview['students']}
    assert {'cls1a','cls1b'} <= enrolled
    assert 'cls2a' not in enrolled and 'nocls' not in enrolled

    # 编辑：把六年级2班也加进来
    r=c.put(f'/api/admin/courses/{cid}/classes',json={'classes':['六年级1班','六年级2班']})
    assert r.status_code==200, r.text
    assert r.json()['added']>=1 and r.json()['removed']==0
    enrolled={x['username'] for x in c.get('/api/admin/overview').json()['students']}
    assert 'cls2a' in enrolled and 'nocls' not in enrolled
    assert len(enrolled)==classes['六年级1班']['enabled']+classes['六年级2班']['enabled']

    # 再编辑：移出六年级1班，名单只留 2 班；额度记录不清零
    r=c.put(f'/api/admin/courses/{cid}/classes',json={'classes':['六年级2班']})
    assert r.status_code==200, r.text
    assert r.json()['removed']>=2
    overview=c.get('/api/admin/overview').json()
    enrolled={x['username'] for x in overview['students']}
    assert {'cls1a','cls1b','nocls'} & enrolled == set(), enrolled
    assert len(enrolled)==classes['六年级2班']['enabled']
    assert c.put(f'/api/admin/courses/{cid}/classes',json={'classes':[]}).status_code==400

    # 停用 → 重新启用
    assert c.post(f'/api/admin/courses/{cid}/end').status_code==200
    assert c.get('/api/admin/overview').json()['course'] is None
    assert c.post(f'/api/admin/courses/{cid}/resume').status_code==200
    assert c.get('/api/admin/overview').json()['course']['id']==cid

    # 新建第二节后重新启用旧的，会把新的自动停用
    cid2=c.post('/api/admin/courses',json={'name':'第二节','quota':15,'classes':['六年级2班']}).json()['course_id']
    resumed=c.post(f'/api/admin/courses/{cid}/resume').json()
    assert resumed['ended_other']==1
    assert c.get('/api/admin/overview').json()['course']['id']==cid

    rows={x['id']:x for x in c.get('/api/admin/courses').json()['courses']}
    assert rows[cid]['status']=='active' and rows[cid]['classes']==['六年级2班']
    assert rows[cid2]['status']=='ended'
    assert rows[cid]['student_count']==classes['六年级2班']['enabled']

    # 不传班级时保持旧行为：全部启用学生加入
    all_enabled=c.post('/api/admin/courses',json={'name':'全部学生','quota':10}).json()
    assert all_enabled['classes'], '未指定班级时应记录当时的班级快照'
    overview=c.get('/api/admin/overview').json()
    assert overview['student_count']>=4
