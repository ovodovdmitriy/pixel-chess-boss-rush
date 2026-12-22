import http from 'k6/http';
import {check,sleep} from 'k6';
const base='http://app-proxy:8080/api';
export const options={vus:10,duration:'30s',thresholds:{http_req_failed:['rate<0.01'],http_req_duration:['p(95)<500'],checks:['rate>0.99']}};
export function setup(){
  let nodes=new Set();
  for(let i=0;i<8;i++){const res=http.get(base+'/hello');if(res.status===200)nodes.add(res.json().node);}
  console.log('Backend nodes: '+Array.from(nodes).join(', '));
  if(nodes.size<2)throw new Error('Both backends must be healthy before load test');
  const username='load_'+Date.now(),password='k6_'+Date.now()+'_test';
  const reg=http.post(base+'/auth/register',JSON.stringify({username,password}),{headers:{'Content-Type':'application/json'}});
  if(reg.status!==201)throw new Error('Registration failed: '+reg.status);
  const login=http.post(base+'/auth/login',{username,password});
  if(login.status!==200)throw new Error('Login failed: '+login.status);
  return {token:login.json().access_token};
}
export default function(data){
  const res=http.get(base+'/games/active',{headers:{Authorization:'Bearer '+data.token}});
  check(res,{'authenticated DB read 200':r=>r.status===200,'valid list':r=>{try{return Array.isArray(r.json())}catch{return false}}});
  sleep(.2);
}
