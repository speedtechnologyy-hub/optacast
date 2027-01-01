"use strict";
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic=n=>`<svg aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enc=encodeURIComponent,view=$("#view"),dlg=$("#dlg"),au=$("#au");
const plural=(n,a,b)=>`${n} ${n===1?a:b}`,msgs=n=>plural(n,"mensagem","mensagens");
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};

/* ---------- conversa com o servidor ---------- */
async function api(path,{method="GET",body,raw}={}){
  let r;
  try{r=await fetch(path,{method,credentials:"same-origin",headers:raw?{"Content-Type":"application/octet-stream"}:{"Content-Type":"application/json"},body:raw||(body?JSON.stringify(body):undefined)})}
  catch(e){throw new Error("Sem resposta do servidor. Confira sua internet.")}
  const d=await r.json().catch(()=>null);
  if(r.status===401&&path!=="/api/login"){showLogin();throw new Error("Sua sessão expirou. Entre de novo.")}
  if(!r.ok)throw new Error((d&&typeof(d.error||d.detail)==="string"&&(d.error||d.detail))||"O servidor não conseguiu concluir. Tente de novo.");
  return d;
}
function toast(m,bad){const t=document.createElement("div");t.className="toast"+(bad?" bad":"");t.textContent=m;$("#toasts").append(t);setTimeout(()=>t.remove(),bad?6000:3500)}
/* roda uma ação num botão: trava enquanto espera e mostra o erro se falhar */
async function act(b,label,fn){const h=b.innerHTML;b.disabled=true;if(label)b.textContent=label;
  try{return await fn()}catch(e){toast(e.message,true)}finally{if(b.isConnected){b.disabled=false;b.innerHTML=h}}}
async function copy(t){try{await navigator.clipboard.writeText(t)}catch(e){const i=document.createElement("textarea");i.value=t;(dlg.open?dlg:document.body).append(i);i.select();document.execCommand("copy");i.remove()}toast("Link copiado")}

/* ---------- datas ---------- */
const hm=ts=>new Date(ts*1000).toLocaleTimeString("pt-BR",{hour:"2-digit",minute:"2-digit"});
function dayName(ts){const d=new Date(ts*1000),z=x=>new Date(x.getFullYear(),x.getMonth(),x.getDate()).getTime(),n=Math.round((z(d)-z(new Date()))/864e5);
  if(n===0)return"hoje";if(n===-1)return"ontem";if(n===1)return"amanhã";
  return n>1&&n<7?d.toLocaleDateString("pt-BR",{weekday:"long"}).replace("-feira",""):d.toLocaleDateString("pt-BR",{day:"numeric",month:"long"})}
const cap=s=>s.charAt(0).toUpperCase()+s.slice(1),when=ts=>`${dayName(ts)} às ${hm(ts)}`;
const ago=m=>m==null?"":m<2?"agora há pouco":m<60?`há ${m} min`:m<2880?`há ${Math.floor(m/60)} h`:`há ${Math.floor(m/1440)} dias`;
const iso=d=>{const z=n=>String(n).padStart(2,"0");return`${d.getFullYear()}-${z(d.getMonth()+1)}-${z(d.getDate())}T${z(d.getHours())}:${z(d.getMinutes())}`};
const clock=s=>isFinite(s)?`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,"0")}`:"";

/* ---------- janelas ---------- */
function openDlg(title,html){dlg.innerHTML=`<div class="dh"><h2>${esc(title)}</h2><button class="icon" data-close aria-label="Fechar">${ic("x")}</button></div><div class="db">${html}</div>`;
  if(!dlg.open)dlg.showModal();dlg.scrollTop=0;return $(".db",dlg)}
dlg.addEventListener("click",e=>{if(e.target===dlg||e.target.closest("[data-close]"))dlg.close()});
function ask(title,text,yes,red){return new Promise(res=>{const b=openDlg(title,`<p class="dim">${esc(text)}</p><div class="btns"><button class="btn ${red?"red":""}" id="yes">${esc(yes)}</button><button class="btn soft" data-close>Cancelar</button></div>`);
  let ok=false;$("#yes",b).onclick=()=>{ok=true;dlg.close()};dlg.addEventListener("close",()=>res(ok),{once:true})})}

/* ---------- tocador único (não para quando a tela atualiza) ---------- */
const waves={};let now=null;
function playBtn(e,s){const on=now&&now.id===e.id&&!au.paused;return`<button class="play ${s||""}" data-play="${e.id}" aria-label="${on?"Pausar":"Ouvir"}">${ic(on?"pause":"play")}</button>`}
const EPS={};const keep=e=>{if(e)EPS[e.id]=e;return e};
function toggle(id){const e=EPS[id];if(!e)return;
  if(!now||now.id!==e.id){now=e;au.src=e.audio}
  au.paused?au.play().catch(()=>toast("Não consegui tocar esse áudio.",true)):au.pause()}
function paint(){
  $$("[data-play]").forEach(b=>{const on=now&&now.id===+b.dataset.play&&!au.paused;b.innerHTML=ic(on?"pause":"play");b.setAttribute("aria-label",on?"Pausar":"Ouvir")});
  const f=now&&au.duration?au.currentTime/au.duration:0;
  $$("[data-wave]").forEach(w=>{const me=now&&now.id===+w.dataset.wave,n=w.children.length;[...w.children].forEach((b,i)=>b.classList.toggle("on",me&&i/n<f));
    const t=$(`[data-time="${w.dataset.wave}"]`),d=waves[w.dataset.wave];if(t)t.textContent=me&&au.currentTime?clock(au.currentTime):d?clock(d.seconds):""});
  const dock=$("#dock");dock.hidden=!now||!!$(`[data-wave="${now.id}"]`)||$("#app").hidden;
  if(!dock.hidden){if(dock.dataset.id!=now.id){dock.dataset.id=now.id;dock.innerHTML=`${playBtn(now,"s")}<div class="g"><b>${esc(now.group)}</b><span class="dim small" id="dt"></span></div><button class="icon" id="dx" aria-label="Fechar o tocador">${ic("x")}</button>`;
      $("#dx").onclick=()=>{au.pause();now=null;delete dock.dataset.id;paint()};return paint()}
    $("#dt").textContent=`${clock(au.currentTime)}${au.duration?" de "+clock(au.duration):""}`}
}
["play","pause","timeupdate","ended","loadedmetadata"].forEach(n=>au.addEventListener(n,paint));
document.addEventListener("click",e=>{const p=e.target.closest("[data-play]");if(p){e.preventDefault();return toggle(+p.dataset.play)}
  const w=e.target.closest("[data-wave]");if(w){const id=+w.dataset.wave,r=w.getBoundingClientRect(),f=(e.clientX-r.left)/r.width;
    if(!now||now.id!==id)toggle(id);const go=()=>{au.currentTime=f*au.duration};au.duration?go():au.addEventListener("loadedmetadata",go,{once:true})}});
async function drawWaves(){for(const w of $$("[data-wave]")){const id=w.dataset.wave;
    try{waves[id]=waves[id]||await api(`/api/episodes/${id}/wave`)}catch(e){waves[id]={peaks:Array(120).fill(.12),who:[],seconds:NaN}}
    if(!w.children.length)w.innerHTML=waves[id].peaks.map((p,i)=>`<i class="${waves[id].who[i]?"b":""}" style="height:${Math.round(p*100)}%"></i>`).join("")}paint()}
const waveBox=e=>`<div class="wave" data-wave="${e.id}" title="Clique para pular"></div><span class="time" data-time="${e.id}"></span>`;

/* ---------- navegação ---------- */
let tick=null,leave=null,dirty=false,S=null,lastHash="";
const ROUTES={inicio:home,episodios:episodes,grupos:groups,ajustes:settings};
const GO={episodes:"#/episodios",groups:"#/grupos"};
const link=g=>g.startsWith("settings/")?"#/ajustes/"+g.slice(9):GO[g]||"#/inicio";
async function route(){
  if($("#app").hidden)return;
  if(dirty&&location.hash!==lastHash){const to=location.hash;history.replaceState(null,"",lastHash);
    if(!await ask("Sair sem salvar?","As mudanças que você fez neste grupo vão ser perdidas.","Sair sem salvar",true))return;dirty=false;location.hash=to;return}
  lastHash=location.hash;clearInterval(tick);if(leave)leave();leave=null;
  const [p,...rest]=location.hash.replace(/^#\//,"").split("/").map(decodeURIComponent);const page=ROUTES[p]?p:"inicio";
  $$("nav a").forEach(a=>a.getAttribute("href")==="#/"+page?a.setAttribute("aria-current","page"):a.removeAttribute("aria-current"));
  view.innerHTML='<div class="sk"></div><div class="sk"></div><div class="sk"></div>';window.scrollTo(0,0);
  const token=lastHash;
  try{await ROUTES[page](...rest)}catch(e){if(token===lastHash&&!$("#app").hidden){view.innerHTML=`<div class="empty"><h2>Não consegui abrir esta tela</h2><p>${esc(e.message)}</p><button class="btn" id="again">Tentar de novo</button></div>`;$("#again").onclick=route}}
  const t=$(".tabs [aria-current]");if(t)t.parentNode.scrollLeft=t.offsetLeft-t.parentNode.offsetLeft-60;
  paint();
}
window.addEventListener("hashchange",route);
window.addEventListener("beforeunload",e=>{if(dirty)e.preventDefault()});
const here=h=>location.hash===h||(!location.hash&&h==="#/inicio");
/* atualiza a tela sozinho, mas só quando algo mudou */
async function live(load,draw,ms){const h=location.hash;let old="";
  const step=async()=>{const d=await load();if(location.hash!==h)return;const j=JSON.stringify(d);if(j===old)return;old=j;draw(d);drawWaves()};
  await step();if(location.hash===h)tick=setInterval(()=>{if(!document.hidden)step().catch(()=>{})},ms);return()=>{old="";return step()}}
async function status(){S=await api("/api/status");const bad=S.accounts.find(a=>a.state!=="open"),wait=bad&&bad.state==="connecting";
  $("#conn").innerHTML=`<span class="dot ${bad?wait?"wait":"bad":""}"></span>${bad?wait?"Conectando":"Desconectado":"Conectado"}`;$("#conn").title="Conexão do WhatsApp";return S}

/* ---------- início ---------- */
async function home(){
  let redo;const draw=s=>{
    if(!s.groups.length){view.innerHTML=`${s.problems.map(problem).join("")}<div class="empty"><h1 style="color:var(--ink);margin-bottom:12px">Escolha o primeiro grupo</h1><p>Ligue um grupo do WhatsApp e o Caio e a Bia passam a resumir a conversa dele todo dia.</p><a class="btn" href="#/grupos">Escolher grupo</a></div>`;return}
    view.innerHTML=`<h1 style="margin-bottom:24px">Início</h1>${s.problems.map(problem).join("")}`+s.groups.map(g=>{
      const w=keep(g.waiting),e=keep(g.last_sent);
      const title=g.running?"Criando episódio":g.next?"Sai "+when(g.next):"Sem horário marcado";
      const base=g.after_last?"desde o último episódio":"nas últimas 24 horas";
      const text=g.running?`${esc(cap(g.stage||"preparando"))}. Leva alguns minutos, pode sair desta tela.`:
        `<b>${g.pending?msgs(g.pending):"Nenhuma mensagem"}</b> ${base}${g.last_msg_min!=null?`, a última ${ago(g.last_msg_min)}`:""}.${g.next&&g.pending<s.min_messages?` O episódio só sai com pelo menos ${s.min_messages}.`:""}${g.review?" O episódio espera sua aprovação antes de ir para o grupo.":""}`;
      return`<article class="hero"><div class="who"><span>${esc(g.name)}</span><a href="#/grupos/${enc(g.jid)}">Configurar</a></div>
        <div class="when">${esc(title)}</div>${g.running?`<div class="live" aria-hidden="true">${"<i></i>".repeat(14)}</div>`:""}<p>${text}</p>
        ${g.running?"":`<div class="btns"><button class="btn" data-new="${esc(g.jid)}">Gerar para ouvir</button><button class="btn quiet" data-new="${esc(g.jid)}" data-direct="1">Gerar e enviar</button>${g.paused_today||g.next&&dayName(g.next)==="hoje"?`<button class="btn quiet" data-pause="${esc(g.jid)}">${g.paused_today?"Retomar hoje":"Pular hoje"}</button>`:""}</div>`}</article>
      ${w?epPanel(w,"Esperando sua aprovação",`<button class="btn" data-send="${w.id}">Enviar ao grupo</button>`):""}
      ${e?epPanel(e,"Último episódio enviado",""):""}`}).join("");
    $$("[data-new]").forEach(b=>b.onclick=()=>create(s.groups.find(g=>g.jid===b.dataset.new),s.min_messages,redo,!!b.dataset.direct));
    $$("[data-pause]").forEach(b=>b.onclick=()=>{const g=s.groups.find(x=>x.jid===b.dataset.pause);act(b,"",async()=>{await api("/api/groups/"+enc(g.jid),{method:"PUT",body:{pause_today:!g.paused_today}});toast(g.paused_today?"O episódio de hoje voltou":"Hoje não sai episódio automático");await redo()})});
    epActions(()=>redo())};
  redo=await live(status,draw,6000)}
const problem=p=>`<div class="problem" role="status">${ic("warn")}<div><b>${esc(p.title)}</b><p>${esc(p.text)}</p></div><a class="btn min red" style="background:var(--b-text);color:var(--bg)" href="${link(p.go)}">${esc(p.label)}</a></div>`;
const range=e=>e.start?`${msgs(e.messages)}, de ${when(e.start)} até ${when(e.end)}`:msgs(e.messages);
function epPanel(e,title,extra){return`<div class="panel" style="margin-bottom:18px"><div class="eptitle"><h2>${title}</h2><span class="dim small">${cap(when(e.created_at))}</span></div>
  ${e.audio?`<div class="player">${playBtn(e)}${waveBox(e)}</div>`:""}<div class="foot"><span class="dim small">${range(e)}</span><div class="btns">${extra}${e.audio?`<button class="btn text" data-script="${e.id}">Ler roteiro</button>`:""}</div></div></div>`}

/* ---------- criar episódio ---------- */
function create(g,min,after,direct){
  const first="last",y=new Date();y.setHours(Math.max(0,y.getHours()-6),0,0,0);
  const b=openDlg(direct?"Gerar e enviar ao grupo":"Gerar para ouvir",`<fieldset><legend>Quais mensagens entram?</legend><div class="pick">
    ${opt("last",g.after_last?"Desde o último episódio":"Todas as novas",cap(when(g.since))+" até agora",g.pending)}
    ${opt("since","A partir de uma hora que eu escolher",g.after_last?"Antes do último episódio, repete assunto que já saiu":"","")}</div></fieldset>
    <div id="sw" hidden style="margin-top:12px"><input type="datetime-local" id="sd" aria-label="Data e hora de início" value="${iso(y)}" max="${iso(new Date())}"></div>
    <p class="hint" id="cw" role="status"></p>
    <p class="hint">${direct?"Vai para o grupo assim que ficar pronto, sem você ouvir antes.":"Nada vai para o grupo. Quando ficar pronto, você ouve em Episódios e envia de lá se gostar."}</p><div class="btns"><button class="btn" id="cl">${direct?"Gerar e enviar ao grupo":"Gerar para ouvir"}</button></div>`);
  function opt(v,t,s,n){return`<label><input type="radio" name="per" value="${v}" ${v===first?"checked":""}><span><span><b>${t}</b><small>${s}</small></span><span class="count" data-n="${v}">${n===""?"":n+"<small>mensagens</small>"}</span></span></label>`}
  const n={last:g.pending,day:g.day,since:null};let seq=0;
  const cur=()=>$("[name=per]:checked",b).value;
  const show=()=>{const v=cur(),k=n[v];$("#sw",b).hidden=v!=="since";$("#cl",b).disabled=!k;
    $("#cw",b).textContent=k===null?"Contando mensagens…":k===0?"Não há mensagens guardadas nesse período. Se o grupo teve conversa, importe em Ajustes.":k<min?`São só ${msgs(k)}. O episódio vai sair bem curto.`:""};
  const count=async()=>{const me=++seq,v=$("#sd",b).value;n.since=null;show();if(!v)return;try{const r=await api(`/api/groups/${enc(g.jid)}/count?since=${enc(v)}`);if(me!==seq||!b.isConnected)return;n.since=r.count;$("[data-n=since]",b).innerHTML=`${r.count}<small>mensagens</small>`;show()}catch(e){toast(e.message,true)}};
  $$("[name=per]",b).forEach(i=>i.onchange=()=>cur()==="since"?count():show());$("#sd",b).onchange=count;show();
  const run=send=>async e=>{const v=cur(),q=v==="since"?"since="+enc($("#sd",b).value):"period="+v;
    await act(e.target,"Começando…",async()=>{await api(`/api/groups/${enc(g.jid)}/run?send=${send}&${q}`,{method:"POST"});dlg.close();toast(send?"Criando. Vai para o grupo assim que ficar pronto.":"Criando. Aparece em Episódios quando ficar pronto.");if(here("#/inicio"))setTimeout(()=>after&&after(),700);else location.hash="#/inicio"})};
  $("#cl",b).onclick=run(!!direct)}

/* ---------- episódios ---------- */
let filter="todos",openEp=null;
function epState(e){if(e.status==="gerando")return["Criando","wait"];if(e.sent)return["Enviado","ok"];if(e.status==="revisar")return["Aguarda aprovação","wait"];if(e.status==="erro")return["Falhou","bad"];return e.error&&/desconectado/.test(e.error)?["Não enviado","bad"]:["Só para ouvir",""]}
async function episodes(){
  let redo;const draw=all=>{all.forEach(keep);const many=new Set(all.map(e=>e.jid)).size>1;
    const l=all.filter(e=>filter==="todos"?e.group_on:filter==="enviados"?e.sent:!e.sent);
    view.innerHTML=`<div class="top"><h1>Episódios</h1><div class="seg" role="group" aria-label="Filtrar">${[["todos","Todos"],["enviados","Enviados"],["nao","Não enviados"]].map(([k,t])=>`<button data-f="${k}" aria-pressed="${filter===k}">${t}</button>`).join("")}</div></div>
    ${l.length?`<div class="list">${l.map(e=>{const [t,c]=epState(e),o=openEp===e.id;return`<div class="item"><div class="line">${e.audio?playBtn(e,"s"):'<span style="width:44px"></span>'}
      <button class="g" data-open="${e.id}" aria-expanded="${o}"><b>${cap(when(e.created_at))}</b><br><span class="dim">${many?esc(e.group)+", ":""}${msgs(e.messages)}${e.trigger==="auto"?", automático":""}${e.liked?", ★ modelo":""}</span></button>
      <span class="tag ${c}">${t}</span></div>
      ${o?`<div class="more">${e.error?`<div class="note">${esc(e.error)}</div>`:""}${e.audio?`<div class="player">${waveBox(e)}</div>`:""}<p class="dim small" style="margin-bottom:16px">${e.status==="gerando"?esc(cap(e.stage||"preparando")):range(e)}</p>
        <div class="btns">${e.audio&&!e.sent&&e.status!=="gerando"?`<button class="btn" data-send="${e.id}">Enviar ao grupo</button>`:""}${e.audio?`<button class="btn soft" data-like="${e.id}" aria-pressed="${e.liked}">${e.liked?"★ É modelo":"☆ Usar como modelo"}</button><button class="btn soft" data-script="${e.id}">Ler roteiro</button><button class="btn soft" data-page="${e.id}" data-has="${e.jornal?1:""}">${e.jornal?"Ver jornal":"Criar jornal"}</button><button class="btn soft" data-pick="${e.id}">Escolher histórias</button>`:""}${e.share_token?`<button class="btn soft" data-copy="${esc(e.share_token)}">Copiar link</button>`:""}${!e.sent&&e.status!=="gerando"?`<button class="btn text" style="color:var(--b-text)" data-del="${e.id}">Apagar</button>`:""}</div></div>`:""}</div>`}).join("")}</div>`
    :`<div class="empty"><h2>${filter==="todos"?"Nenhum episódio ainda":"Nada neste filtro"}</h2><p>${filter==="todos"?"Quando o primeiro ficar pronto, ele aparece aqui.":"Troque o filtro para ver os outros episódios."}</p></div>`}`;
    $$("[data-f]").forEach(b=>b.onclick=()=>{filter=b.dataset.f;redo()});
    $$("[data-open]").forEach(b=>b.onclick=()=>{const i=+b.dataset.open;openEp=openEp===i?null:i;redo().then(()=>{const x=$(`[data-open="${i}"]`);if(x)x.focus()})});
    $$("[data-copy]").forEach(b=>b.onclick=()=>copy(location.origin+"/e/"+b.dataset.copy));
    $$("[data-del]").forEach(b=>b.onclick=async()=>{if(!await ask("Apagar este episódio?","O áudio e o roteiro são apagados e não dá para recuperar.","Apagar",true))return;
      try{await api("/api/episodes/"+b.dataset.del,{method:"DELETE"});if(now&&now.id==b.dataset.del){au.pause();now=null}toast("Episódio apagado");await redo()}catch(e){toast(e.message,true)}});
    epActions(()=>redo())};
  redo=await live(()=>api("/api/episodes"),draw,6000);status().catch(()=>{})}
function epActions(after){
  $$("[data-send]").forEach(b=>b.onclick=async()=>{const e=EPS[b.dataset.send];if(!await ask("Enviar ao grupo?",`Vai agora para ${e.group}, com ${msgs(e.messages)}. ${e.trigger==="manual"?"O episódio automático de hoje é pulado.":""}`,"Enviar ao grupo"))return;
    await act(b,"Enviando…",async()=>{await api(`/api/episodes/${e.id}/send`,{method:"POST"});toast("Enviado ao grupo")});after()});
  $$("[data-like]").forEach(b=>b.onclick=()=>act(b,"",async()=>{const e=EPS[b.dataset.like];await api(`/api/episodes/${e.id}/like?on=${!e.liked}`,{method:"POST"});toast(e.liked?"Deixou de ser modelo":"Os próximos deste grupo seguem o estilo dele")}).then(after));
  $$("[data-page]").forEach(b=>b.onclick=()=>b.dataset.has?page(+b.dataset.page):act(b,"Desenhando…",async()=>{await api(`/api/episodes/${b.dataset.page}/jornal`,{method:"POST"});b.dataset.has=1;b.textContent="Ver jornal";page(+b.dataset.page)}));
  $$("[data-pick]").forEach(b=>b.onclick=()=>act(b,"",()=>pickStories(+b.dataset.pick)));
  $$("[data-script]").forEach(b=>b.onclick=()=>act(b,"",()=>script(+b.dataset.script)))}
function page(id){const u=`/api/episodes/${id}/jornal?v=${Date.now()}`,b=openDlg("Jornal do dia",`<img class="page" src="${u}" alt="Jornal do dia deste episódio"><div class="btns pickbar"><a class="btn" href="${u}" download="jornal-do-dia.jpg">Baixar imagem</a><button class="btn soft" id="rp">Refazer</button></div>`);
  $("#rp",b).onclick=()=>act($("#rp",b),"Desenhando…",async()=>{await api(`/api/episodes/${id}/jornal`,{method:"POST"});$(".page",b).src=`/api/episodes/${id}/jornal?v=${Date.now()}`})}
async function pickStories(id){const l=await api(`/api/episodes/${id}/moments`);
  const b=openDlg("Escolher histórias",`<p class="dim">${l.length?"Isto é o que o sistema achou no dia. Marque as mais engraçadas, de 5 a 10, e ele grava outro episódio só com elas.":"Este episódio não guardou as histórias do dia. Escreva abaixo o que você quer que entre, ou gere um novo."}</p>
  <form id="pf"><div class="moments">${l.map((m,i)=>`<label class="moment"><input type="checkbox" value="${i}"><span><small>${esc(m.when)}</small>${m.text.split("\n").map(x=>{const k=x.indexOf(": ");return`<span class="ml">${k>0?`<b>${esc(x.slice(0,k))}</b> `:""}${esc(k>0?x.slice(k+2):x)}</span>`}).join("")}</span></label>`).join("")}</div>
  <label class="field" style="margin-top:24px"><span>Faltou alguma?</span><textarea id="pw" rows="3" placeholder="Um pedaço da frase, do jeito que a pessoa escreveu"></textarea><small>Uma por linha. O sistema procura na conversa e pega o que veio em volta. Frase que não existir é ignorada.</small></label>
  <div class="btns pickbar"><button class="btn" id="pg">Gerar com estas</button><span class="dim small" id="pc" role="status"></span></div></form>`);
  const sel=()=>$$(".moment input:checked",b).map(i=>+i.value),lines=()=>$("#pw",b).value.split("\n").map(x=>x.trim()).filter(x=>x.length>5);
  const show=()=>{const n=sel().length+lines().length;$("#pg",b).disabled=!n;$("#pc",b).textContent=n?`${n} ${n===1?"escolhida":"escolhidas"}`:"Nenhuma escolhida"};
  b.oninput=show;show();
  $("#pf",b).onsubmit=e=>{e.preventDefault();act($("#pg",b),"Começando…",async()=>{await api(`/api/episodes/${id}/remake`,{method:"POST",body:{picks:sel(),wanted:lines()}});dlg.close();toast("Criando. Nada vai para o grupo sem você enviar.");location.hash="#/inicio"})}}
const FX={},fxName=n=>/^audio_/.test(n)?"Áudio real do grupo":/^x_pagode/.test(n)?"Pagode":FX[n]||"Som";const fxLoad=async()=>{for(const x of await api("/api/sfx"))FX[x.name]="Som: "+x.label};
async function script(id){const [d]=await Promise.all([api(`/api/episodes/${id}/script`),fxLoad().catch(()=>{})]),names=[...new Set(d.turns.map(t=>t.speaker))];
  openDlg("Roteiro",`${d.warn?`<div class="note">${esc(d.warn)}</div>`:""}${d.turns.map(t=>`<div class="say ${names.indexOf(t.speaker)%2?"b":""}"><b>${esc(t.speaker)}</b><p>${esc(t.text.replace(/<laugh>/gi,"(risos)").replace(/<[^>]+>\s*/g,""))}${t.sfx?`<span class="fx">${esc(fxName(t.sfx))}</span>`:""}</p></div>${d.song&&d.song.versos&&/^x_pagode/.test(t.sfx)?["versos","refrao"].map((k,i)=>`<div class="say ${i?"b":""}"><b>${i?"Refrão":"Pagode"}</b><p>${d.song[k].map(esc).join("<br>")}</p></div>`).join(""):""}`).join("")}
    <div class="btns"><button class="btn" id="ed">Editar e regravar</button><button class="btn soft" id="ct">Copiar texto</button></div>`);
  $("#ed").onclick=()=>editScript(id,d.turns,names);
  $("#ct").onclick=()=>copy(d.turns.map(t=>`${t.speaker}: ${t.text.replace(/<(short pause|sigh)>\s*/gi,"")}${t.sfx?` [${fxName(t.sfx)}]`:""}${d.song&&d.song.versos&&/^x_pagode/.test(t.sfx)?"\n\n"+[...d.song.versos,"",...d.song.refrao].join("\n")+"\n":""}`).join("\n")).then(()=>{$("#toasts").lastChild.textContent="Roteiro copiado"})}

function editScript(id,turns,names){let l=turns.map(t=>({...t,text:t.text.replace(/<laugh>/gi,"(risos)").replace(/<[^>]+>\s*/g,"")}));
  const b=openDlg("Editar roteiro",`<p class="dim">Mude o que quiser e regrave. Só gasta voz, não gasta a IA do texto. Escreva (risos) onde eles devem rir.</p><form id="ef"><div id="el"></div><div class="btns pickbar"><button class="btn" id="eg">Regravar</button><span class="dim small" id="ec" role="status"></span></div></form>`);
  const count=()=>{const n=l.reduce((s,t)=>s+t.text.split(/\s+/).filter(Boolean).length,0),sec=Math.round(n/2.5);$("#ec",b).textContent=`Perto de ${Math.floor(sec/60)}min${String(sec%60).padStart(2,"0")}`};
  const draw=f=>{$("#el",b).innerHTML=l.map((t,i)=>`<div class="eline"><div class="ehead"><button type="button" class="btn min text" data-w="${i}" aria-label="Trocar quem fala">${esc(t.speaker)}</button>${t.sfx?`<span class="fx">${esc(fxName(t.sfx))}</span>`:""}<span class="g"></span><button type="button" class="btn min text" data-n="${i}">Fala abaixo</button><button type="button" class="btn min text" style="color:var(--b-text)" data-x="${i}">Tirar</button></div><textarea data-t="${i}" rows="3" aria-label="Fala de ${esc(t.speaker)}">${esc(t.text)}</textarea></div>`).join("");
    $$("[data-t]",b).forEach(x=>x.oninput=()=>{l[+x.dataset.t].text=x.value;count()});
    const other=w=>names.find(n=>n!==w)||w;
    $$("[data-w]",b).forEach(x=>x.onclick=()=>{const t=l[+x.dataset.w];t.speaker=other(t.speaker);draw()});
    $$("[data-n]",b).forEach(x=>x.onclick=()=>{const i=+x.dataset.n;l.splice(i+1,0,{speaker:other(l[i].speaker),style:"debochado",text:"",sfx:"",transition:false});draw(i+1)});
    $$("[data-x]",b).forEach(x=>x.onclick=()=>{const i=+x.dataset.x;if(l[i].transition&&l[i+1])l[i+1].transition=true;l.splice(i,1);draw()});
    if(f!=null)$(`[data-t="${f}"]`,b).focus();count()};draw();
  $("#ef",b).onsubmit=e=>{e.preventDefault();act($("#eg",b),"Começando…",async()=>{await api(`/api/episodes/${id}/revoice`,{method:"POST",body:{turns:l.filter(t=>t.text.trim()).map(t=>({...t,text:t.text.replace(/\(risos\)/gi,"<laugh>")}))}});dlg.close();toast("Regravando. Aparece em Episódios quando ficar pronto.");location.hash="#/inicio"})}}

/* ---------- grupos ---------- */
const DAYS=["Seg","Ter","Qua","Qui","Sex","Sáb","Dom"];
async function groups(jid,tab){
  if(jid)return group(jid,tab||"programacao");
  const [d,s]=await Promise.all([api("/api/groups/saved"),status()]);if(!here("#/grupos"))return;
  view.innerHTML=`<div class="top"><h1>Grupos</h1><button class="btn" id="add">Ligar um grupo</button></div>${d.groups.length?`<div class="list">${d.groups.map(g=>{const x=s.groups.find(y=>y.jid===g.jid)||{};return`<a class="item line" href="#/grupos/${enc(g.jid)}"><div class="g"><b>${esc(g.name)}</b><br><span class="dim">${x.next?"Próximo episódio "+when(x.next):"Sem episódio marcado"}${d.accounts.length>1?", pelo "+esc(g.account_label):""}</span></div><span class="tag">Configurar</span></a>`}).join("")}</div>`
    :`<div class="empty"><h2>Nenhum grupo ligado</h2><p>Só os grupos que você ligar têm as mensagens guardadas. Os outros não são lidos.</p></div>`}`;
  $("#add").onclick=pickGroup}
async function pickGroup(){const b=openDlg("Ligar um grupo",`<input type="search" id="q" placeholder="Buscar pelo nome" aria-label="Buscar grupo"><div id="gl" style="margin-top:14px"><p class="dim">Buscando os grupos no WhatsApp…</p></div>`);
  let all;try{const r=await api("/api/groups?refresh=1");if(r.error&&!r.groups.length)throw new Error(r.error);all=r.groups.filter(g=>!g.enabled)}catch(e){if(b.isConnected)$("#gl",b).innerHTML=`<p>${esc(e.message)}</p>`;return}
  if(!b.isConnected)return;
  const draw=()=>{const q=$("#q",b).value.toLowerCase(),l=all.filter(g=>g.name.toLowerCase().includes(q));
    $("#gl",b).innerHTML=l.slice(0,60).map(g=>`<div class="item line" style="min-height:62px"><div class="g"><b>${esc(g.name)}</b>${g.size?`<br><span class="dim">${plural(g.size,"participante","participantes")}</span>`:""}</div><button class="btn min soft" data-on="${esc(g.jid)}">Ligar</button></div>`).join("")+(l.length>60?'<p class="hint">Digite o nome para achar os outros.</p>':"")||'<p class="dim">Nenhum grupo com esse nome.</p>';
    $$("[data-on]",b).forEach(x=>x.onclick=()=>act(x,"Ligando…",async()=>{const g=all.find(y=>y.jid===x.dataset.on);await api("/api/groups/"+enc(g.jid),{method:"PUT",body:{enabled:true,name:g.name,account:g.account}});dlg.close();toast("Grupo ligado. As mensagens já estão sendo guardadas.");location.hash="#/grupos/"+enc(g.jid)}))};
  $("#q",b).oninput=draw;draw()}

const GTABS=[["programacao","Programação"],["apresentacao","Apresentação"],["texto","Textos"],["atividade","Atividade"]];
async function group(jid,tab){
  const h=location.hash,d=await api("/api/groups/saved"),g=d.groups.find(x=>x.jid===jid),f=d.defaults;if(location.hash!==h)return;
  if(!g){view.innerHTML='<div class="empty"><h2>Este grupo não está ligado</h2><p>Ligue o grupo para configurar o podcast dele.</p><a class="btn" href="#/grupos">Ver grupos</a></div>';return}
  const base="#/grupos/"+enc(jid);
  const voices=(sel,def)=>`<option value="">${esc(d.voices[def]||def)} (padrão)</option>`+Object.entries(d.voices).filter(([k])=>k!==def).map(([k,l])=>`<option value="${esc(k)}" ${sel===k?"selected":""}>${esc(l)}</option>`).join("");
  const sw=(n,on,t,s)=>`<label class="sw"><span><b>${t}</b><small>${s}</small></span><input type="checkbox" role="switch" name="${n}" ${on?"checked":""}></label>`;
  const inp=(n,l,v,ph,hint,max)=>`<label class="field"><span>${l}</span><input name="${n}" value="${esc(v)}" placeholder="${esc(ph||"")}" maxlength="${max||60}">${hint?`<small>${hint}</small>`:""}</label>`;
  const T={
   programacao:()=>`<div class="two"><label class="field"><span>Horário do episódio</span><input type="time" name="time" value="${g.time}" required></label>
     ${d.accounts.length>1?`<label class="field"><span>Número que lê e envia</span><select name="account">${d.accounts.map(a=>`<option value="${esc(a.instance)}" ${a.instance===g.account?"selected":""}>${esc(a.label)}</option>`).join("")}</select></label>`:""}</div>
     <fieldset><legend>Dias com episódio</legend><div class="days">${DAYS.map((n,i)=>`<label><input type="checkbox" name="day" value="${i}" ${g.skip_days.includes(i)?"":"checked"}><span>${n}</span></label>`).join("")}</div></fieldset>
     <fieldset><legend>Tom da conversa</legend><div class="pick cols">${[["zoeira","Zoeira","Piada, provocação e sons de efeito"],["","Animado","Leve, com bom humor"],["informativo","Informativo","Direto, como um jornal"],["serio","Sério","Profissional, sem brincadeira"]].map(([v,t,s])=>`<label><input type="radio" name="tone" value="${v}" ${g.tone===v?"checked":""}><span><span><b>${t}</b><small>${s}</small></span></span></label>`).join("")}</div></fieldset>
     <fieldset><legend>Ritmo da fala</legend><div class="pick cols3">${[["","Natural"],["medio","Um pouco rápido"],["rapido","Acelerado"]].map(([v,t])=>`<label><input type="radio" name="pace" value="${v}" ${g.pace===v?"checked":""}><span><b>${t}</b></span></label>`).join("")}</div></fieldset>
     ${sw("review",g.review,"Ouvir antes de enviar","O episódio automático espera você aprovar. O aviso chega no seu WhatsApp.")}
     ${sw("sfx_on",g.sfx_on,"Sons de efeito","Desligado, o episódio sai só com as vozes. Ligado, toca um por episódio, na melhor piada, revezando os que você colocou em Ajustes, Sons. Só no tom Zoeira.")}
     ${sw("jornal",g.jornal,"Jornal do dia em imagem","Uma página ilustrada com as notícias daquele episódio, enviada junto com o áudio.")}
     ${sw("text_summary",g.text_summary,"Mandar resumo escrito","Uma lista curta dos assuntos vai junto com o áudio.")}`,
   apresentacao:()=>`${inp("podcast_name","Nome do podcast",g.podcast_name,g.default_podcast)}${inp("spoken_name","Como eles chamam o grupo",g.spoken_name,g.name,"Em branco, falam o nome do grupo.")}
     <div class="host">${inp("host_a_name","Quem abre o programa",g.host_a_name,f.host_a_name,"",30)}<label class="field"><span>Voz</span><select name="host_a_voice">${voices(g.host_a_voice,f.host_a_voice)}</select></label></div>
     <div class="host b">${inp("host_b_name","Quem responde",g.host_b_name,f.host_b_name,"",30)}<label class="field"><span>Voz</span><select name="host_b_voice">${voices(g.host_b_voice,f.host_b_voice)}</select></label></div>`,
   texto:()=>`<label class="field"><span>Quem é quem no grupo</span><textarea name="about" maxlength="2000" rows="6" placeholder="Criartes: o careca, DEV do servidor">${esc(g.about)}</textarea><small>Uma pessoa ou assunto por linha: cargo, apelido, guild, rival. A IA usa para entender e zoar certo. Vale só para este grupo.</small></label>
     <label class="field"><span>Mensagem que vai junto do áudio</span><textarea name="intro_text" maxlength="1500" rows="6" placeholder="${esc(f.intro_text)}">${esc(g.intro_text)}</textarea><small>Escreva {podcast} ou {grupo} para o nome entrar sozinho.</small></label>
     <label class="field"><span>Como falar nomes difíceis</span><textarea name="pronunciations" maxlength="1500" placeholder="Jool = Djul">${esc(g.pronunciations)}</textarea><small>Um por linha: como se escreve = como se fala.</small></label>
     <div class="field"><span>Ouvir em aplicativo de podcast</span><div class="btns"><button type="button" class="btn soft" id="feed">${g.feed_token?"Copiar link":"Criar link"}</button></div><small>Só quem tem o link consegue ouvir.</small></div>`};
  view.innerHTML=`<a class="back" href="#/grupos">${ic("back")}Grupos</a><div class="top"><h1>${esc(g.name)}</h1></div>
    <div class="tabs">${GTABS.map(([k,t])=>`<a href="${base}/${k}" ${k===tab?'aria-current="page"':""}>${t}</a>`).join("")}</div><div id="gt"></div>`;
  const box=$("#gt");
  if(!T[tab]){const a=(await api("/api/activity")).find(x=>x.jid===jid);if(location.hash!==h)return;const mx=Math.max(1,...a.days.map(x=>x.n)),rk=Math.max(1,...a.ranking.map(x=>x.n));
    box.innerHTML=`<h2 style="margin-bottom:20px">${msgs(a.total)} nos últimos 7 dias</h2><div class="bars">${a.days.map(x=>`<div><b>${x.n}</b><i style="height:${Math.round(x.n/mx*68)}%"></i>${esc(x.d)}</div>`).join("")}</div>
      <section><h2>Quem mais falou</h2>${a.ranking.length?`<div class="rank">${a.ranking.map(x=>`<span title="${esc(x.who)}">${esc(x.who)}</span><i style="width:${Math.round(x.n/rk*100)}%"></i><b>${x.n}</b>`).join("")}</div>`:'<p class="dim">Ainda sem mensagens.</p>'}</section>
      <section><h2>Desligar o podcast</h2><p class="dim" style="margin-bottom:16px">Para de guardar mensagens e de criar episódios deste grupo. A configuração fica salva.</p><button class="btn red" id="off">Desligar neste grupo</button></section>`;
    $("#off").onclick=async()=>{if(!await ask("Desligar neste grupo?",`O ${g.name} para de ter episódio. Você pode ligar de novo quando quiser.`,"Desligar",true))return;try{await api("/api/groups/"+enc(jid),{method:"PUT",body:{enabled:false}});toast("Podcast desligado neste grupo");location.hash="#/grupos"}catch(e){toast(e.message,true)}};return}
  box.innerHTML=`<form class="form" id="gf">${T[tab]()}</form><div class="savebar" id="sb" hidden><span>Mudanças não salvas</span><div class="btns"><button class="btn text" id="undo">Desfazer</button><button class="btn" form="gf" id="save">Salvar</button></div></div>`;
  const F=$("#gf"),read=()=>{const o={};for(const e of F.elements){if(!e.name||e.name==="day")continue;if(e.type==="radio"){if(e.checked)o[e.name]=e.value}else o[e.name]=e.type==="checkbox"?e.checked:e.value.trim()}
    if(tab==="programacao")o.skip_days=$$("[name=day]",F).filter(x=>!x.checked).map(x=>+x.value);return o};
  let start=JSON.stringify(read());const chk=()=>{dirty=JSON.stringify(read())!==start;$("#sb").hidden=!dirty};
  F.oninput=F.onchange=chk;leave=()=>{dirty=false};$("#undo").onclick=()=>{dirty=false;route()};
  F.onsubmit=e=>{e.preventDefault();act($("#save"),"Salvando…",async()=>{await api("/api/groups/"+enc(jid),{method:"PUT",body:read()});start=JSON.stringify(read());chk();toast("Salvo")})};
  const fb=$("#feed");if(fb)fb.onclick=()=>act(fb,"",async()=>{if(!g.feed_token)g.feed_token=(await api(`/api/groups/${enc(jid)}/feed`,{method:"POST"})).token;await copy(`${location.origin}/feed/${g.feed_token}.xml`)})}

/* ---------- ajustes ---------- */
const STABS=[["whatsapp","WhatsApp"],["nomes","Nomes"],["sons","Sons"],["importar","Importar conversa"],["sistema","Sistema"]];
async function settings(tab="whatsapp"){
  if(!STABS.some(t=>t[0]===tab))tab="whatsapp";
  view.innerHTML=`<div class="top"><h1>Ajustes</h1></div><div class="tabs">${STABS.map(([k,t])=>`<a href="#/ajustes/${k}" ${k===tab?'aria-current="page"':""}>${t}</a>`).join("")}</div><div id="st"><div class="sk"></div><div class="sk"></div></div>`;
  status().catch(()=>{});await({whatsapp:setWa,nomes:setNames,sons:setSounds,importar:setImport,sistema:setSystem})[tab]($("#st"))}

const STEPS="<ol><li>No celular desse número, abra o WhatsApp</li><li>Toque em Aparelhos conectados</li><li>Toque em Conectar aparelho e aponte para o código</li></ol>";
async function setWa(box){
  const [ac,w]=await Promise.all([api("/api/accounts"),api("/api/waha").catch(()=>({configured:false}))]);if(!box.isConnected)return;
  const c=w.ultimas_24h||{},one=ac.length===1;
  box.innerHTML=ac.map(a=>`<div class="link" data-a="${esc(a.instance)}"><span class="dot wait"></span><div class="g"><h3>${esc(a.label)}</h3><p class="dim" data-t>Verificando…</p><div data-q></div></div><div class="btns"><button class="btn min" data-qr hidden>Conectar</button><button class="btn min soft" data-m>Opções</button></div></div>`).join("")
   +`<div class="link" id="bk"><span class="dot wait"></span><div class="g"><h3>Conexão reserva</h3><p class="dim" data-t></p><div data-q></div></div><div class="btns"><button class="btn min" data-qr hidden>Conectar</button><button class="btn min soft" data-off hidden>Desligar</button></div></div>
   <div style="margin-top:28px"><button class="btn soft" id="newn">Adicionar outro número</button></div>`;
  const deaf=()=>one&&w.status==="WORKING"&&c.evo===0&&c.waha>=10;
  const qrs={};let gone=false;const stop=leave;leave=()=>{gone=true;Object.values(qrs).forEach(clearInterval);stop&&stop()};
  const showQr=(el,r)=>{$("[data-q]",el).innerHTML=r&&r.base64?`<div class="qr"><img alt="Código QR para conectar" src="${esc(r.base64)}">${STEPS}</div>`:'<p class="hint">Preparando o código…</p>'};
  const startQr=(el,key,get)=>{clearInterval(qrs[key]);showQr(el);const f=async()=>{try{const r=await get();if(!gone&&qrs[key]&&r.base64)showQr(el,r)}catch(e){}};qrs[key]=setInterval(f,20000);return f()};
  const endQr=(el,key)=>{clearInterval(qrs[key]);delete qrs[key];$("[data-q]",el).innerHTML=""};
  const seen={};
  const setState=(el,key,st)=>{const ok=st==="open",wait=st==="connecting";$(".dot",el).className="dot "+(ok?"":wait?"wait":"bad");
    $("[data-t]",el).textContent=ok?deaf()?"Conectado e enviando o podcast, mas não está recebendo mensagens. A conexão reserva está guardando todas, não precisa refazer nada.":"Conectado. Lê as mensagens e envia o podcast.":wait?"Conectando. Se demorar mais de um minuto, toque em Conectar.":st==="erro"?"O serviço do WhatsApp no servidor não respondeu.":"Desconectado. O podcast não consegue ser enviado.";
    $("[data-qr]",el).hidden=ok||!!qrs[key];if(ok&&qrs[key]){endQr(el,key);toast("WhatsApp conectado")}seen[key]=st};
  const check=async()=>{for(const el of $$("[data-a]",box)){const i=el.dataset.a;const s=await api("/api/connect/state?instance="+enc(i)).catch(()=>({state:"erro"}));if(gone)return;setState(el,i,s.state)}
    if(qrs.waha){const x=await api("/api/waha").catch(()=>null);if(gone||!x)return;if(x.status==="WORKING"){endQr($("#bk"),"waha");toast("Conexão reserva ligada");drawBk(x)}}};
  const drawBk=x=>{const el=$("#bk"),ok=x.status==="WORKING",k=x.ultimas_24h||{};$(".dot",el).className="dot "+(ok?"":x.configured?"bad":"wait");
    $("[data-t]",el).textContent=!x.configured?"Não instalada no servidor. Ela guarda as mensagens que a principal perder.":ok?`Ligada. Só lê, nunca envia. ${k.evo_perdeu?`Nas últimas 24 horas salvou ${msgs(k.evo_perdeu)} que a principal perdeu.`:"Nas últimas 24 horas a principal não perdeu nenhuma mensagem."}`:x.reachable===false?"O serviço da conexão reserva não respondeu.":"Desligada. Ligue para não perder mensagem quando a principal falhar.";
    $("[data-qr]",el).hidden=!x.configured||ok||!!qrs.waha;$("[data-off]",el).hidden=!ok};
  drawBk(w);
  $$("[data-a]",box).forEach(el=>{const i=el.dataset.a,a=ac.find(x=>x.instance===i);
    $("[data-qr]",el).onclick=()=>act($("[data-qr]",el),"Abrindo…",()=>{const p=startQr(el,i,()=>api("/api/connect/qr?instance="+enc(i),{method:"POST"}));return p}).then(()=>{$("[data-qr]",el).hidden=true});
    $("[data-m]",el).onclick=()=>{const b=openDlg(a.label,`<label class="field"><span>Nome deste número no painel</span><input id="lb" maxlength="40" value="${esc(a.label)}"></label><div class="btns"><button class="btn" id="ls">Salvar nome</button></div>
      <section><h2>Refazer a conexão</h2><p class="dim">Desconecta o número e mostra um código novo. Use quando aparece conectado mas as mensagens não chegam.</p><div class="btns" style="margin-top:14px"><button class="btn soft" id="lr">Refazer conexão</button></div></section>
      ${a.default?"":'<section><h2>Tirar do painel</h2><p class="dim">O número continua conectado no servidor, só sai daqui.</p><div class="btns" style="margin-top:14px"><button class="btn red" id="lx">Tirar do painel</button></div></section>'}`);
      $("#ls",b).onclick=e=>act(e.target,"Salvando…",async()=>{const v=$("#lb",b).value.trim();if(!v)throw new Error("Escreva um nome para o número.");await api("/api/accounts/"+enc(i),{method:"PUT",body:{label:v}});dlg.close();toast("Nome salvo");route()});
      $("#lr",b).onclick=async()=>{if(!await ask("Refazer a conexão?","O número é desconectado agora. Tenha o celular dele na mão para ler o código.","Refazer conexão",true))return;
        try{showQr(el);const r=await api("/api/connect/relink?instance="+enc(i),{method:"POST"});qrs[i]=setInterval(async()=>{try{const x=await api("/api/connect/qr?instance="+enc(i),{method:"POST"});if(!gone&&qrs[i]&&x.base64)showQr(el,x)}catch(e){}},20000);if(r.base64)showQr(el,r)}catch(e){endQr(el,i);toast(e.message,true)}};
      const x=$("#lx",b);if(x)x.onclick=async()=>{if(!await ask("Tirar do painel?",`O ${a.label} sai da lista.`,"Tirar do painel",true))return;try{await api("/api/accounts/"+enc(i),{method:"DELETE"});route()}catch(e){toast(e.message,true)}}}});
  $("#bk [data-qr]").onclick=()=>act($("#bk [data-qr]"),"Abrindo…",async()=>{await api("/api/waha/start",{method:"POST",body:{}});const get=()=>api("/api/waha/qr");startQr($("#bk"),"waha",get);for(let n=0;n<8&&!gone&&!$("#bk .qr");n++){await new Promise(r=>setTimeout(r,1500));try{const r=await get();if(r.base64&&!gone&&qrs.waha)showQr($("#bk"),r)}catch(e){}}}).then(()=>{if(!gone)$("#bk [data-qr]").hidden=!!qrs.waha});
  $("#bk [data-off]").onclick=async()=>{if(!await ask("Desligar a conexão reserva?","A principal continua funcionando, mas o que ela perder não é recuperado.","Desligar",true))return;try{await api("/api/waha/logout",{method:"POST",body:{}});toast("Conexão reserva desligada");route()}catch(e){toast(e.message,true)}};
  $("#newn").onclick=()=>{const b=openDlg("Adicionar outro número",`<label class="field"><span>Nome para reconhecer o número</span><input id="nn" maxlength="40" placeholder="Ex.: Comercial"></label><div class="btns"><button class="btn" id="ng">Adicionar</button></div>`);
    $("#ng",b).onclick=e=>act(e.target,"Adicionando…",async()=>{const v=$("#nn",b).value.trim();if(!v)throw new Error("Escreva um nome para o número.");await api("/api/accounts",{method:"POST",body:{label:v}});dlg.close();toast("Número adicionado. Toque em Conectar.");route()})};
  tick=setInterval(()=>{if(!document.hidden)check()},4000);await check()}

async function setNames(box){const l=await api("/api/people");if(!box.isConnected)return;
  const no=l.filter(p=>p.nameless&&!p.nickname),yes=l.filter(p=>!p.nameless||p.nickname),tel=p=>p.tel.replace(/\D/g,"").slice(-4);
  const row=p=>`<form class="item" data-p="${esc(p.pid)}" style="padding:18px 0"><p><b style="font-weight:600">${esc(!p.nameless?p.shown:tel(p)?"Final "+tel(p):"Sem nome no perfil")}</b> <span class="dim">${msgs(p.count)}</span></p>${p.example?`<p class="dim" style="margin-top:2px;overflow-wrap:anywhere">“${esc(p.example)}”</p>`:""}<div style="display:flex;gap:10px;margin-top:12px"><input value="${esc(p.nickname)}" maxlength="60" placeholder="${p.nameless?"Nome ou apelido":"Chamar de outro jeito"}" aria-label="Como chamar ${esc(p.shown)}"><button class="btn soft">Salvar</button></div></form>`;
  box.innerHTML=l.length?`<p class="dim" style="max-width:62ch">O podcast fala só o primeiro nome. Se você escrever um nome aqui, ele sai do jeito que você escreveu. Sem isso, vale o nome do perfil, depois o contato salvo, depois a etiqueta do grupo e, por último, os 4 últimos números do telefone.</p>
   ${no.length?`<section style="margin-top:30px"><h2>Sem nome</h2><div class="list">${no.map(row).join("")}</div></section>`:""}${yes.length?`<section><h2>Já têm nome</h2><div class="list">${yes.map(row).join("")}</div></section>`:""}`
   :'<div class="empty"><h2>Ninguém falou nos últimos 3 dias</h2><p>Quem falar no grupo aparece aqui para você escolher como chamar.</p></div>';
  $$("[data-p]",box).forEach(f=>f.onsubmit=e=>{e.preventDefault();act($("button",f),"Salvando…",async()=>{await api("/api/people",{method:"POST",body:{pid:f.dataset.p,name:$("input",f).value.trim()}});toast("Nome salvo")})})}

async function setSounds(box){
  const [m,l]=await Promise.all([api("/api/music"),api("/api/sfx")]);if(!box.isConnected)return;
  const row=(k,t,s,custom,src,un)=>`<div class="item line">${custom?`<button class="play s" data-pre="${src}" aria-label="Ouvir ${esc(t)}">${ic("play")}</button>`:""}<div class="g"><b>${esc(t)}</b><br><span class="dim">${esc(s)}</span></div><div class="btns">${custom?`<button class="btn min text" data-rm="${k}">${un}</button>`:""}<label class="btn min soft" tabindex="0" role="button">${custom?"Trocar":"Enviar som"}<input type="file" accept="audio/*,.mp3,.wav,.m4a,.ogg" data-up="${k}" hidden></label></div></div>`;
  box.innerHTML=`<h2 style="margin-bottom:14px">Música de fundo</h2><div class="list">${row("music",m.custom?"Sua música":"Música padrão",m.custom?`Dura ${clock(m.seconds)} e repete se precisar`:"Feita pelo sistema",m.custom,"/api/music/audio","Usar a padrão")}</div>
   <section><h2>Sons de efeito</h2><p class="dim" style="margin:-6px 0 14px">Cada episódio usa um só, na melhor piada, sem repetir o do anterior. Só tocam nos grupos com os sons ligados em Programação. Quanto mais sons, menos repete. Som com o nome começando em Pagode é diferente: toca só no final, depois do Troféu Vacilão do Dia. Se começar com Pagode base, é só a banda, que entra por baixo do troféu e fecha o episódio.</p><div class="list">${l.map(x=>row(x.name,x.label,"Quando "+x.when+(x.custom?"":x.builtin?" (som do sistema)":" (sem arquivo, não toca)"),x.custom,`/api/sfx/${x.name}/audio`,x.builtin?"Usar o do sistema":"Remover")).join("")}</div><button class="btn" id="ns" style="margin-top:22px">Adicionar som de zoeira</button></section>`;
  $("#ns").onclick=()=>newSound(()=>{leave();setSounds(box)});
  const url=k=>k==="music"?"/api/music":"/api/sfx/"+k,pre=new Audio();leave=()=>pre.pause();
  const icons=()=>$$("[data-pre]",box).forEach(b=>b.innerHTML=ic(!pre.paused&&pre.dataset.k===b.dataset.pre?"pause":"play"));["play","pause","ended"].forEach(n=>pre.addEventListener(n,icons));
  $$("[data-pre]",box).forEach(b=>b.onclick=()=>{if(!pre.paused&&pre.dataset.k===b.dataset.pre)return pre.pause();au.pause();pre.dataset.k=b.dataset.pre;pre.src=b.dataset.pre+"?"+Date.now();pre.play().catch(()=>toast("Não consegui tocar esse som.",true))});
  $$("label[role=button]",box).forEach(b=>b.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();$("input",b).click()}});
  $$("[data-up]",box).forEach(i=>i.onchange=async()=>{const f=i.files[0];if(!f)return;const b=i.closest("label");b.firstChild.textContent="Enviando…";try{await api(url(i.dataset.up),{method:"POST",raw:f});toast("Som trocado");leave();setSounds(box)}catch(e){toast(e.message,true);setSounds(box)}});
  $$("[data-rm]",box).forEach(b=>b.onclick=()=>act(b,"",async()=>{await api(url(b.dataset.rm),{method:"DELETE"});toast("Pronto");leave();await setSounds(box)}))}

function newSound(after){const b=openDlg("Adicionar som de zoeira",`<form id="nf" style="display:grid;gap:20px"><label class="field"><span>Nome do som</span><input id="nl" maxlength="40" placeholder="Ex.: Vaia da torcida" required></label>
  <label class="field"><span>Quando ele toca</span><input id="nw" maxlength="140" placeholder="Ex.: alguém passou vergonha ou perdeu feio" required><small>É isso que a IA lê para escolher a hora certa.</small></label>
  <label class="field"><span>Arquivo de áudio</span><input type="file" id="na" accept="audio/*,.mp3,.wav,.m4a,.ogg" required><small>Usamos os primeiros 8 segundos (20 se o nome começar com Pagode, 45 se for Pagode base). Os curtinhos, de 1 a 3, funcionam melhor.</small></label>
  <div class="btns" style="margin-top:0"><button class="btn">Adicionar som</button><button type="button" class="btn soft" data-close>Cancelar</button></div></form>`);
  $("#nf",b).onsubmit=e=>{e.preventDefault();act($("#nf .btn",b),"Enviando…",async()=>{const {name}=await api("/api/sfx",{method:"POST",body:{label:$("#nl",b).value,when:$("#nw",b).value}});
    try{await api("/api/sfx/"+name,{method:"POST",raw:$("#na",b).files[0]})}catch(x){await api("/api/sfx/"+name,{method:"DELETE"}).catch(()=>{});throw x}dlg.close();toast("Som adicionado");after()})}}

async function setImport(box){const l=await api("/api/import/groups");if(!box.isConnected)return;
  if(!l.length){box.innerHTML='<div class="empty"><h2>Ligue um grupo primeiro</h2><p>A conversa importada precisa de um grupo ligado.</p><a class="btn" href="#/grupos">Ver grupos</a></div>';return}
  box.innerHTML=`<div class="form"><p class="dim">Use para recuperar mensagens que não chegaram. No celular, abra o grupo, toque em Exportar conversa, escolha Sem mídia e traga o arquivo para cá. O que já existe não repete.</p>
   <div class="two"><label class="field"><span>Grupo</span><select id="ig">${l.length>1?'<option value="">Escolha o grupo</option>':""}${l.map(g=>`<option value="${esc(g.jid)}">${esc(g.name)}</option>`).join("")}</select></label>
   <label class="field"><span>Trazer mensagens</span><select id="ip"><option value="0">De hoje</option><option value="1" selected>De ontem para cá</option><option value="3">Dos últimos 3 dias</option><option value="7">Dos últimos 7 dias</option></select></label></div>
   <label class="drop" id="dr"><input type="file" id="if" accept=".zip,.txt,application/zip,text/plain"><b>Escolher o arquivo da conversa</b><p class="dim small">.zip ou .txt</p></label><div id="ir" role="status"></div></div>`;
  const send=async f=>{if(!f)return;const jid=$("#ig").value;if(!jid)return toast("Escolha de qual grupo é a conversa.",true);const name=l.find(g=>g.jid===jid).name;
    if(!await ask("Conferir o grupo",`O arquivo "${f.name}" é a conversa do ${name}?`,"Sim, importar"))return;
    const d=new Date();d.setHours(0,0,0,0);d.setDate(d.getDate()-+$("#ip").value);$("#ir").innerHTML='<p class="dim">Importando…</p>';
    try{const r=await api(`/api/import?jid=${enc(jid)}&since=${enc(iso(d))}`,{method:"POST",raw:f});$("#ir").innerHTML=r.importadas?`<h2>${msgs(r.importadas)} ${r.importadas===1?"recuperada":"recuperadas"}</h2><p class="dim" style="margin:6px 0 16px">Já entram no próximo episódio.</p><a class="btn" href="#/inicio">Ir para o Início</a>`:"<h2>Nada faltava</h2><p class=\"dim\" style=\"margin-top:6px\">Todas as mensagens desse período já estavam guardadas.</p>"}
    catch(e){$("#ir").innerHTML=`<div class="note">${esc(e.message)}</div>`}};
  $("#if").onchange=e=>{send(e.target.files[0]);e.target.value=""};const dr=$("#dr");
  dr.ondragover=e=>{e.preventDefault();dr.classList.add("over")};dr.ondragleave=()=>dr.classList.remove("over");dr.ondrop=e=>{e.preventDefault();dr.classList.remove("over");send(e.dataTransfer.files[0])}}

async function setSystem(box){const [s,ks]=await Promise.all([S||status(),api("/api/keys")]);if(!box.isConnected)return;const dark=document.documentElement.dataset.theme==="dark";
  const kr=k=>`<div class="item line"><div class="g"><b>${k.slot==="1"?"Chave principal do Gemini":"Chave reserva do Gemini"}</b><br><span class="dim">${k.set?`Termina em ${esc(k.tail)}`:k.slot==="2"?"Nenhuma. É usada quando a principal falha ou fica sem cota.":"Nenhuma. O podcast não funciona sem ela."}</span></div><div class="btns">${k.source==="painel"?`<button class="btn min text" data-kd="${k.slot}">Remover</button>`:""}<button class="btn min soft" data-kc="${k.slot}">${k.set?"Trocar":"Colocar"}</button></div></div>`;
  box.innerHTML=`<div class="list">${ks.map(kr).join("")}<div class="item line"><div class="g"><b>Voz dos apresentadores</b><br><span class="dim" id="vt">Confira se a voz do Gemini está respondendo. O teste gasta uma das vozes grátis do dia.</span></div><button class="btn min soft" id="vb">Testar</button></div>
   <div class="item line"><div class="g"><b>Cópia de segurança</b><br><span class="dim">${s.backup_h==null?"A primeira é feita nesta madrugada.":s.backup_h<1?"Feita agora há pouco.":`Feita há ${s.backup_h} h. Uma nova sai toda madrugada.`}</span></div></div>
   <label class="item line sw"><span class="g"><b>Tema escuro</b></span><input type="checkbox" role="switch" id="th" ${dark?"checked":""}></label></div>
   <div style="margin-top:28px"><button class="btn soft" id="out">Sair do painel</button></div>`;
  $$("[data-kc]").forEach(b=>b.onclick=()=>{const sl=b.dataset.kc,d=openDlg(sl==="1"?"Chave principal":"Chave reserva",`<form id="kf"><label class="field"><span>Cole a chave do Gemini</span><input type="password" id="kv" autocomplete="off" spellcheck="false" required><small>Conferimos com o Google antes de salvar. Depois de salva, ela não aparece mais inteira em lugar nenhum.</small></label><div class="btns"><button class="btn">Salvar chave</button><button type="button" class="btn soft" data-close>Cancelar</button></div></form>`);
    $("#kv",d).focus();$("#kf",d).onsubmit=e=>{e.preventDefault();act($("#kf .btn",d),"Conferindo…",async()=>{await api("/api/keys/"+sl,{method:"PUT",body:{key:$("#kv",d).value.trim()}});dlg.close();toast("Chave salva. Já está valendo.");setSystem(box)})}});
  $$("[data-kd]").forEach(b=>b.onclick=async()=>{if(!await ask("Remover esta chave?","Se houver uma chave configurada no servidor, ela volta a valer.","Remover",true))return;try{await api("/api/keys/"+b.dataset.kd,{method:"DELETE"});toast("Chave removida");setSystem(box)}catch(e){toast(e.message,true)}});
  $("#th").onchange=e=>{const t=e.target.checked?"dark":"light";document.documentElement.dataset.theme=t;store.set("theme",t)};
  $("#vb").onclick=e=>act(e.target,"Testando…",async()=>{const r=await api("/api/tts-test",{method:"POST"});$("#vt").textContent=r.ok?"A voz está funcionando.":/429|quota|exhausted|rate/i.test(r.error||"")?"A cota grátis de hoje acabou. Volta amanhã; até lá sai com a voz reserva.":"A voz não respondeu agora. Tente de novo em alguns minutos."});
  $("#out").onclick=async()=>{await api("/api/logout",{method:"POST"}).catch(()=>{});showLogin()}}

/* ---------- entrada ---------- */
function showLogin(){clearInterval(tick);au.pause();now=null;dirty=false;if(dlg.open)dlg.close();$("#app").hidden=true;$("#login").hidden=false;$("#dock").hidden=true;$("#pw").focus()}
function showApp(){$("#login").hidden=true;$("#app").hidden=false;route()}
$("#loginForm").onsubmit=async e=>{e.preventDefault();$("#loginErr").textContent="";const b=$("#loginForm button");b.disabled=true;
  try{await api("/api/login",{method:"POST",body:{password:$("#pw").value}});$("#pw").value="";showApp()}catch(x){$("#loginErr").textContent=x.message}b.disabled=false};
api("/api/me").then(showApp).catch(showLogin);
