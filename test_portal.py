import app, secrets
from datetime import date
client=app.db.client
app.db=client['cbit_test_'+secrets.token_hex(8)]
try:
    app.db.faculty.insert_one(dict(_id='test',password=app.generate_password_hash('secret')))
    c=app.app.test_client()
    def call(a,**kw): return c.post('/api/'+a,json=kw)
    assert call('load').status_code==401
    assert call('login',id='test',password='bad').status_code==401
    assert call('login',id='test',password='secret').status_code==200
    p=dict(day=date.today().isoformat(),branch='CSE',sem=1,section='C',period=1)
    r=call('load',**p).json['rolls'][-1]
    assert call('save',**p,present=[r],revision=0).json['counts'][r]==[1,1]
    assert call('save',**p,present=[],revision=0).status_code==409
    assert call('save',**p,present=[],revision=1).json['counts'][r]==[0,1]
    p['period']=2
    assert call('save',**p,present=[r],revision=0).json['counts'][r]==[1,2]
    p['sem']=2
    assert call('load',**p).json['counts'][r]==[0,0]
    p.update(subject='Math',period=1)
    assert call('save',**p,present=[r],revision=0).json['counts'][r]==[1,1]
    assert call('load',**dict(p,subject='General')).json['counts'][r]==[0,0]
    assert call('roster',**p,old=r,new='TEST123').status_code==200
    assert call('roster',**p,old=r,new='',version=1).status_code==200
    assert r in call('load',**p).json['rolls']
    p['period']=2
    assert r not in call('load',**p).json['rolls']
    assert call('roster',**p,old='',new='TEST123',version=2).status_code==200
    assert call('load',**p).json['counts'][r]==[1,1]
    assert call('roster',**p,old='',new='new123',version=3).status_code==200
    roster=call('load',**p).json
    sid=next(k for k,v in roster['members'].items() if v=='NEW123')
    assert sid in roster['rolls']
    assert call('roster',**p,old=sid,new='TEST123',version=4).status_code==409
    assert call('roster',**p,old=sid,new='NEW456',version=4).status_code==200
    assert call('load',**p).json['members'][sid]=='NEW456'
    from openpyxl import load_workbook
    from io import BytesIO
    sheet=load_workbook(BytesIO(call('export',**p).data)).active
    assert sheet['E71'].value=='TEST123' and sheet['H71'].value==1
    second=app.app.test_client()
    second.post('/api/login',json=dict(id='test',password='secret'))
    assert call('password',old='secret',new='test-password-2').status_code==200
    assert second.post('/api/load',json=p).status_code==401
    assert call('load',**p).status_code==200
    print('Passed')
finally:
    client.drop_database(app.db.name)
