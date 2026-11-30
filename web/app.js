const el=id=>document.getElementById(id);
let token="", repository="", review="";
async function request(path, options={}) {
  const headers = new Headers(options.headers);
  if(token) headers.set("Authorization","Bearer "+token);
  const response=await fetch(path,{...options,headers});
  if(!response.ok) throw Error(await response.text());
  return response;
}
function post(body){return {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}}
function upload(id){const body=new FormData();body.append("file",el(id).files[0]);return {method:"POST",body}}
async function poll(response){
  const {id}=await response.json();
  for(;;){
    const record=await (await request("/api/jobs/"+id)).json();
    if(record.status==="done") return record;
    if(record.status==="failed")throw Error(JSON.stringify(record.result));
    await new Promise(resolve=>setTimeout(resolve,1200));
  }
}
function action(id,fn){el(id).onclick=async()=>{el(id).disabled=true;el("notice").textContent="Working…";try{await fn();el("notice").textContent="Done"}catch(e){el("notice").textContent=e.message}finally{el(id).disabled=false}}}
const credentials=()=>post({email:el("email").value,password:el("password").value});
action("register",()=>request("/api/register",credentials()));
action("login",async()=>{token=(await (await request("/api/login",credentials())).json()).token});
action("index",async()=>{const record=await poll(await request("/api/repositories/archive",upload("archive")));repository=record.id;el("indexed").textContent=record.result.chunks+" chunks indexed"});
action("review",async()=>{const record=await poll(await request("/api/reviews",post({repository,diff:el("diff").value,standards:el("standards").value})));review=record.id;el("report").textContent=JSON.stringify(record.result,null,2)});
action("approve",async()=>{const record=await poll(await request("/api/reviews/"+review+"/approve-export",post({})));const link=document.createElement("a");link.href=URL.createObjectURL(await (await request("/api/exports/"+record.id)).blob());link.download="review.json";link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000)});
action("ask",async()=>{el("reply").textContent=(await (await request("/api/reviews/"+review+"/chat?question="+encodeURIComponent(el("question").value),post({}))).json()).answer});
action("voice",async()=>{el("reply").textContent=(await (await request("/voice/reviews/"+review+"/question",upload("audio"))).json()).answer});
action("brief",async()=>{el("player").src=URL.createObjectURL(await (await request("/voice/reviews/"+review+"/briefing",post({}))).blob());await el("player").play()});
