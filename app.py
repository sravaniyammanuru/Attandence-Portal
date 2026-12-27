import json
from pathlib import Path
import re, sys, secrets, time
from datetime import date, timedelta
from getpass import getpass
from flask import Flask, request, session, jsonify, send_from_directory, abort
from werkzeug.security import generate_password_hash, check_password_hash
from pymongo import MongoClient
from io import BytesIO
from flask import send_file
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font
from pymongo.errors import DuplicateKeyError, PyMongoError

app = Flask(__name__, static_folder=None)
app.config.update(SECRET_KEY=secrets.token_hex(32), SESSION_COOKIE_SAMESITE='Strict',
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=8), MAX_CONTENT_LENGTH=8192)
db = MongoClient('mongodb://127.0.0.1:27017', serverSelectionTimeoutMS=3000).cbit_attendance
roster_file = Path(__file__).with_name('local_rosters.json')
if roster_file.exists():
    rosters = json.loads(roster_file.read_text(encoding='utf8'))
else:
    rosters = {section: [f'DEMO-{section}-{i:03}' for i in range(1, size+1)]
               for section, size in [('A',60), ('B',60), ('C',70)]}
attempts = []

@app.after_request
def headers(response):
    response.headers['Cache-Control']='no-store'
    response.headers['X-Frame-Options']='DENY'
    return response

@app.errorhandler(PyMongoError)
def offline(error):
    return jsonify(error='MongoDB unavailable. Check the local service and retry.'),503

@app.get('/')
def home():
    return send_from_directory('.', 'index.html')

@app.post('/api/<action>')
def api(action):
    if not request.is_json: abort(415)
    data=request.json
    if not isinstance(data,dict): abort(400)
    if action=='login':
        now=time.monotonic()
        attempts[:]=[t for t in attempts if now-t<60]
        if len(attempts)>=8: return jsonify(error='Try again in one minute.'),429
        attempts.append(now)
        user=db.faculty.find_one({'_id':str(data.get('id'))})
        if not user or not check_password_hash(user['password'],str(data.get('password'))):
            return jsonify(error='Incorrect faculty ID or password.'),401
        attempts.remove(now)
        session.clear()
        session.permanent=True
        session['id']=user['_id']
        session['version']=user.get('version',0)
    if action=='logout': session.clear()
    user=db.faculty.find_one({'_id':session['id']}) if session.get('id') else None
    if not user or session.get('version')!=user.get('version',0): session.clear()
    if action in ('login' ,'logout','status'): return jsonify(id=session.get('id'))
    if not session.get('id'): return jsonify(error='Please sign in again.'),401
    if action=='password':
        new=data.get('new','')
        if not check_password_hash(user['password'],str(data.get('old'))):
            return jsonify(error='Current password is incorrect.'),400
        if not isinstance(new,str) or len(new)<12 or new==data['old']:
            return jsonify(error='Choose a different password of at least 12 characters.'),400
        result=db.faculty.update_one({'_id':user['_id'],'password':user['password']},
                                     {'$set':{'password':generate_password_hash(new)},'$inc':{'version':1}})
        if not result.modified_count: return jsonify(error='Sign in again.'),409
        session['version']+=1
        return jsonify(ok=True)
    sem,branch,section,day,period=[str(data.get(k)) for k in ('sem','branch','section','day','period')]
    try: selected=date.fromisoformat(day)
    except ValueError: return jsonify(error='Choose a date.'),400
    if (sem not in list('12345678') or branch not in ['CSE','ECE','EEE','MECH','CIVIL']
        or section not in rosters or period not in list('12345678') or selected.isoformat()!=day or selected>date.today()):
        return jsonify(error='Check the class, date and period.'),400
    rolls=rosters[section] if branch=='CSE' else []
    group=f'{sem}-{branch}-{section}'
    key=f'{group}-{day}-{period}'
    records=db.registers
    subject=str(data.get('subject','General')).strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 &().+-]{0,39}',subject):
        return jsonify(error='Use a subject name of 1-40 letters, numbers or simple punctuation.'),400
    subjects={v.casefold():v for v in ['General','Mathematics','Programming','Physics','English']+records.distinct('subject',{'group':group})}
    subject=subjects.setdefault(subject.casefold(),subject)
    if subject!='General': key+=':'+subject.casefold()
    roster=db.rosters.find_one({'_id':group}) or {}
    members=roster.get('members',{r:r for r in rolls})
    archived=roster.get('archived',[])
    version=roster.get('version',0)
    if action in ('roster','save') and data.get('version',0)!=version:
        return jsonify(error='Roster changed. Reload this page.'),409
    if action=='roster':
        old=str(data.get('old',''))
        new=str(data.get('new','')).strip().upper()
        if old and (old not in members or old in archived):
            return jsonify(error='Student unavailable.'),400
        if not new and old:
            archived.append(old)
        elif not re.fullmatch('[A-Z0-9-]{3,24}',new):
            return jsonify(error='Enter a valid roll number (3-24 characters).'),400
        elif new in members.values():
            student=next(k for k,v in members.items() if v==new)
            if old or student not in archived: return jsonify(error='Roll number already exists.'),409
            archived.remove(student)
        else:
            members[old or secrets.token_hex(8)]=new
        try:
            result=db.rosters.update_one({'_id':group,'version':version},
                {'$set':dict(members=members,archived=archived),'$inc':{'version':1}},upsert=not version)
            if not result.matched_count and not result.upserted_id: raise DuplicateKeyError('changed')
        except DuplicateKeyError:
            return jsonify(error='Roster changed. Reload this page.'),409
        return jsonify(ok=True)
    active=[r for r in members if r not in archived]
    previous=records.find_one({'_id':key})
    rolls=previous['rolls'] if previous else active
    if action=='save':
        present=data.get('present')
        if not rolls or not isinstance(present,list) or any(r not in rolls for r in present) or len(set(present))!=len(present):
            abort(400)
        revision=data.get('revision')
        if type(revision)!=int: abort(400)
        try:
            result=records.update_one({'_id':key,'revision':revision},
                {'$set':dict(group=group,subject=subject,day=day,period=period,faculty=session['id'],rolls=rolls,present=present),
                 '$inc':{'revision':1}},upsert=revision==0)
            if not result.matched_count and not result.upserted_id: raise DuplicateKeyError('changed')
        except DuplicateKeyError:
            return jsonify(error='Register changed elsewhere. Reload before editing.'),409
    elif action not in ('load','export'): abort(404)
    counts={r:[0,0] for r in members}
    current={}
    history=[]
    for rec in records.find({'group':group}).sort([('day',-1),('period',-1)]):
        name=rec.get('subject','General')
        history.append(dict(day=rec['day'],period=rec['period'],subject=name,
                            attended=len(rec['present']),total=len(rec['rolls'])))
        if name.casefold()!=subject.casefold(): continue
        if rec['_id']==key: current=rec
        for r in rec['rolls']:
            counts[r][1]+=1
            counts[r][0]+=int(r in rec['present'])
    if action=='export':
        book=Workbook()
        sheet=book.active
        sheet.title='Attendance'
        sheet.append(['Semester','Branch','Section','Subject','Roll number','Present','Periods','Attendance','To reach 75%','Status'])
        for r,(n,t) in counts.items():
            if r in archived and not t: continue
            sheet.append([int(sem),branch,section,subject,members[r],n,t,n/t if t else None,
                          max(0,3*t-4*n) if t else None,'Archived' if r in archived else 'Active'])
            sheet.cell(sheet.max_row,8).number_format='0.00%'
        for cell in sheet[1]:
            cell.font=Font(bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='096D61')
            sheet.column_dimensions[cell.column_letter].width=42 if cell.column==4 else 22
        sheet.freeze_panes='A2'
        sheet.auto_filter.ref=sheet.dimensions
        stream=BytesIO()
        book.save(stream)
        stream.seek(0)
        return send_file(stream,as_attachment=True,download_name=f'CBIT-{group}-{subject}.xlsx')
    return jsonify(rolls=rolls,counts=counts,present=current.get('present',[]),revision=current.get('revision',0),
                   members=members,active=active,version=version,history=history,subjects=list(subjects.values()),subject=subject)

if __name__=='__main__':
    if len(sys.argv)>1:
        uid=sys.argv[1]
        password=getpass('New faculty password (12+ characters): ')
        if len(password)<12: sys.exit('Password too short')
        db.faculty.replace_one({'_id':uid},{'_id':uid,'password':generate_password_hash(password)},upsert=True)
    else:
        if not db.faculty.count_documents({}):
            password=secrets.token_urlsafe(12)
            db.faculty.insert_one({'_id':'faculty','password':generate_password_hash(password)})
            print('Initial faculty password',password,flush=True)
        app.run(port=5050)
