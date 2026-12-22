"""Live REST integration (internal test profile; WAF checked separately)."""
import uuid, pathlib, httpx
base='http://app-proxy:8080/api'
c=httpx.Client(base_url=base,timeout=15,trust_env=False)
def expect(res,code):
    assert res.status_code==code,(res.status_code,res.text)
    return res.json()
def login(user,pw):
    token=expect(c.post('/auth/login',data={'username':user,'password':pw}),200)['access_token']
    return {'Authorization':'Bearer '+token}
def register():
    u='test_'+uuid.uuid4().hex[:12];p=uuid.uuid4().hex
    expect(c.post('/auth/register',json={'username':u,'password':p}),201)
    return login(u,p)
a,b=register(),register()
admin=login('admin',pathlib.Path('/run/chess-secrets/admin_pw').read_text().strip())
g=expect(c.post('/games/bot',headers=a,json={'elo':500}),201)
gid=g['id'];assert g['version']==0 and 'e2e4' in g['legal_moves_uci']
expect(c.get('/games/'+gid,headers=b),404)
expect(c.post('/games/'+gid+'/move',headers=a,json={'move':'e2e5','version':0}),400)
g=expect(c.post('/games/'+gid+'/move',headers=a,json={'move':'e2e4','version':0}),200)
assert g['moves'][0]=='e2e4' and len(g['moves'])==2 and g['version']==1
expect(c.post('/games/'+gid+'/move',headers=a,json={'move':'d2d4','version':0}),409)
assert expect(c.get('/games/'+gid,headers=a),200)==g
assert expect(c.get('/games/'+gid,headers=a),200)==g
uid=expect(c.get('/me',headers=a),200)['id']
expect(c.get('/admin/users',headers=b),403)
expect(c.patch('/admin/users/'+str(uid),headers=admin,json={'role':'viewer'}),200)
expect(c.post('/games/bot',headers=a,json={'elo':500}),403)
expect(c.patch('/admin/users/'+str(uid),headers=admin,json={'role':'player'}),200)
expect(c.post('/games/'+gid+'/resign',headers=a),200)
expect(c.delete('/games/'+gid,headers=a),200)
expect(c.get('/games/'+gid,headers=a),404)
print('PASS: register/login, CRUD, ownership, legal/illegal/stale move, cache path, role changes, resign/delete')
