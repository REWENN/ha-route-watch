// Local HA web component. Only static HTML is passed to innerHTML.
const styles = `
:host{display:block;height:100%;overflow:auto;color:var(--primary-text-color,#182b35);background:var(--primary-background-color,#f4f7fa);font:14px/1.5 var(--paper-font-body1_-_font-family,system-ui,sans-serif);--card:var(--card-background-color,#fff);--line:var(--divider-color,#dde5ea);--muted:var(--secondary-text-color,#607480);--green:#087869;--amber:#94550d;--pale:#fff2d9}
*{box-sizing:border-box}
main{max-width:1250px;padding:30px 4% 48px;margin:auto}
header,nav,.bar,.row,.top{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,.row,.top{justify-content:space-between}
h1,h2,p{margin:0}h1{font-size:clamp(24px,3vw,32px);letter-spacing:-1px}h2{font-size:16px}small,.muted{color:var(--muted);font-size:13px}
button,input,select{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:9px;padding:9px 14px;max-width:100%}
button,select{cursor:pointer}button{font-weight:600}button:hover{filter:brightness(.96)}button:disabled{cursor:wait;opacity:.6}
#refresh{background:#096c60;color:white;border:0;padding:12px 19px}#menu{border:0;padding:5px;background:transparent;font-size:22px}
#cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:24px 0 14px}
article,section{background:var(--card);border:1px solid var(--line);border-radius:15px;overflow:hidden}article{padding:18px}
.route{font-weight:650;font-size:21px;margin:13px 0 4px;letter-spacing:-.5px}
.line{display:flex;height:5px;border-radius:6px;background:var(--line);margin:14px 0 12px;overflow:hidden}
.line i{background:#19a38a}.line b{background:#e6a144}
.toggle{display:flex;gap:8px;align-items:center;padding:3px;border:none;color:var(--muted);font-weight:500;font-size:13px}
.toggle:after{content:'';border-radius:14px;width:32px;height:18px;background:radial-gradient(circle at 9px,white 6px,transparent 7px),#97a9b4}
.toggle[aria-checked=true]:after{background:radial-gradient(circle at 23px,white 6px,transparent 7px),var(--green)}
#hint,#notice{border-radius:10px;padding:12px 16px;color:var(--amber);background:var(--pale);margin-bottom:14px;overflow-wrap:anywhere}
#notice:empty,#hint:empty{display:none}
nav{border-bottom:1px solid var(--line);gap:18px;padding:0 20px}
nav button{padding:15px 0 13px;border:0;border-bottom:3px solid transparent;border-radius:0;color:var(--muted)}
nav .active{color:inherit;border-color:#169882}
.bar{padding:16px 20px;gap:10px}.bar input{flex:1;min-width:140px}
.item{display:grid;grid-template-columns:2.2fr 1fr 1.2fr 1fr;gap:12px;border-top:1px solid var(--line);padding:14px 20px;overflow-wrap:anywhere;align-items:start}
.heading{font-size:12px;letter-spacing:.5px;text-transform:uppercase;color:var(--muted);font-weight:600;background:var(--primary-background-color,#f4f7fa);padding-block:10px}
.badge{border-radius:8px;background:#dff5ec;color:#12614e;font-size:12px;font-weight:650;padding:4px 9px;width:max-content;max-width:100%}
.conflict,.error{background:var(--pale);color:var(--amber)}.empty{background:var(--primary-background-color,#edf2f7);color:var(--muted)}
.reason{grid-column:1/-1;font-size:13px;overflow-wrap:anywhere}
details{margin-top:5px;color:var(--muted);font-size:13px}summary{cursor:pointer}
code{display:block;margin:4px 0;overflow-wrap:anywhere}
.event{padding:15px 20px;border-top:1px solid var(--line);overflow-wrap:anywhere}
footer{margin:16px 2px;color:var(--muted);font-size:13px}
.choice{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 0 0;grid-column:1/-1;font-size:13px}
.choice button{padding:6px 10px;font-size:13px}.choice button[aria-pressed=true]{background:#096c60;border-color:#096c60;color:white}
.choice strong{overflow-wrap:anywhere}.choice p{width:100%;color:var(--muted)}
nav{row-gap:0}
[hidden]{display:none!important}
@media(max-width:780px){main{padding:16px 12px}#cards{grid-template-columns:1fr;gap:8px;margin-top:16px}article{padding:12px 15px}.route{font-size:17px;margin:5px 0}.line{margin:8px 0}.heading{display:none}.item{grid-template-columns:1fr auto;gap:6px 12px;padding:14px}.bar{padding:12px}.bar input{flex-basis:100%}.bar select{flex:1;min-width:0}nav{gap:14px;padding:0 12px}nav button{font-size:13px}.top{gap:4px}#refresh{padding:10px 14px}}
`;
const countries = {SG:'Сингапур',LV:'Латвия',other:'Другой выход',unknown:'Неизвестно',unreachable:'Недоступно'};
const labels = {ok:'В норме', conflict:'Конфликт', error:'Проверить', empty:'Нет IPv4'};
const title = via => countries[via] || 'Нет маршрута';
function quantity(n,one,few,many){
  const last=n%10;
  return n+' '+(n%100>=11&&n%100<=14?many:last===1?one:last>=2&&last<=4?few:many);
}
const localTime = at => at ? new Date(at).toLocaleString('ru-RU') : 'Ожидание результата';
function add(parent, tag, text, cls=''){
  const el=document.createElement(tag);
  el.textContent=text; el.className=cls; parent.append(el); return el;
}
class RouteWatch extends HTMLElement {
  constructor(){
    super();
    this.attachShadow({mode:'open'});
    this.shadowRoot.innerHTML='<style>'+styles+'</style>'+ `
    <main><header><div class="top"><button id="menu" aria-label="Открыть меню">☰</button>
    <div><h1>Маршруты VPN</h1><p class="muted" id="when">Подключение к Home Assistant…</p></div></div>
    <button id="refresh">↻  Проверить сейчас</button></header>
    <div id="cards"></div><div id="notice" role="alert"></div><div id="hint" aria-live="polite"></div><div id="voice"></div>
    <section><nav><button data-tab="routes">Домены</button><button data-tab="issues">Отклонения</button><button data-tab="priorities">Приоритеты</button><button data-tab="history">Журнал</button></nav>
    <div class="bar"><input id="search" type="search" placeholder="Найти домен или IP" aria-label="Домен или IP">
    <select id="list" aria-label="Список"></select><select id="status" aria-label="Состояние"><option value="">Все статусы</option></select></div>
    <div id="body"></div></section>
    <footer>Интервал 15 минут · IPv4 · TCP 443 с узла Home Assistant. Кнопка проверки не меняет маршруты. Автокоррекция перепроверяет адрес после двух плановых сбоев одного домена. Отключение приостанавливает и очистку ранее добавленных адресов.</footer></main>`;
    this.q=s=>this.shadowRoot.querySelector(s);
    this.tab='routes';
    for(const [v,t] of Object.entries(labels)) this.q('#status').add(new Option(t,v));
    for(const el of this.shadowRoot.querySelectorAll('input,select')) el.oninput=()=>this.table();
    for(const el of this.shadowRoot.querySelectorAll('nav button')) el.onclick=()=>{this.tab=el.dataset.tab;this.q('#status').value='';this.table()};
    this.q('#refresh').onclick=()=>this.request('refresh');
    this.q('#menu').onclick=()=>this.dispatchEvent(new CustomEvent('hass-toggle-menu',{bubbles:true,composed:true}));
  }
  set hass(hass){this._hass=hass;if(this.isConnected && !this.data && !this.busy)this.request('get')}
  connectedCallback(){
    if(this._hass)this.request('get');
    this.timer=setInterval(()=>{if(!document.hidden)this.request('get')},30000);
  }
  disconnectedCallback(){clearInterval(this.timer)}
  async request(action,params={}){
    if(this.busy || !this._hass)return;
    this.busy=true;
    const refresh=this.q('#refresh');
    refresh.disabled=true;
    if(action!=='get')refresh.textContent=action==='priority'?'Сохраняю…':'Проверяю…';
    try{
      const next=await this._hass.callWS({type:'route_watch/control',action,...params});
      if(action==='get' && this.data && JSON.stringify(next)===JSON.stringify(this.data) && !this.q('#notice').textContent)return;
      this.data=next;
      this.q('#notice').textContent='';
      this.render();
    }catch(err){this.q('#notice').textContent=err.message || 'Нет связи с монитором'}
    finally{this.busy=false;refresh.disabled=false;refresh.textContent='↻  Проверить сейчас'}
  }
  render(){
    const d=this.data, cards=this.q('#cards'),list=this.q('#list'),old=list.value;
    this.q('#when').textContent=localTime(d.at)+' · '+quantity(d.rows.length,'домен','домена','доменов')+' · '+Object.values(d.counts||{}).reduce((a,b)=>a+b,0)+' IP';
    cards.replaceChildren();list.replaceChildren(new Option('Все списки',''));
    for(const [key,name] of Object.entries(d.groups)){
      list.add(new Option(name,key));
      const rows=d.rows.filter(r=>r.group===key), n=rows.length||1;
      const count=s=>rows.filter(r=>r.status===s).length;
      const bad=count('error')+count('conflict');
      const card=add(cards,'article',''), top=add(card,'div','','row');
      add(top,'h2',name);
      const active=d.enabled.includes(key);
      const toggle=add(top,'button','Авто','toggle');
      toggle.setAttribute('role','switch');
      toggle.setAttribute('aria-label','Автокоррекция · '+name);
      toggle.setAttribute('aria-checked',String(active && !d.blocked));
      toggle.disabled=!active && (d.blocked || !d.at || !d.via?.[key]);
      toggle.onclick=()=>{
        if(active || confirm('Включить автоматическое изменение списка «'+name+'» после двух сбоев? Ручные сети и общие IP останутся без изменений.'))
          this.request('set',{group:key,enabled:!active});
      };
      add(card,'div',title(d.via?.[key]),'route');
      const line=add(card,'div','','line');
      add(line,'i','').style.width=(100*count('ok')/n)+'%';
      add(line,'b','').style.width=(100*bad/n)+'%';
      add(card,'span',count('ok')+' в норме · '+quantity(bad,'отклонение','отклонения','отклонений')+' · '+count('empty')+' без IPv4','muted');
    }
    list.value=Object.hasOwn(d.groups,old)?old:'';
    const bad=d.rows.filter(r=>['error','conflict'].includes(r.status)).length;
    this.q('[data-tab=issues]').textContent='Отклонения · '+bad;
    this.q('#hint').textContent=d.blocked?'Запись заблокирована. Отключите прежний пакет мониторинга.':
      (d.warnings||[]).find(w=>!w.startsWith('route/')) || (d.rows.some(r=>r.status==='conflict')?'Выберите приоритет для пересечения. Без вашего решения общие IP и ручные сети защищены.':'');
    const voice=this.q('#voice');
    voice.replaceChildren();
    if(d.voice?.length){
      const el=add(voice,'article','');
      el.style.marginBottom='14px';
      add(el,'h2','Возможные голосовые соединения Discord');
      for(const [ip,via,reply] of d.voice)add(el,'code',ip+' · '+title(via)+' · '+(reply?'есть ответ':'нет ответа'));
      add(el,'small','UDP-порт не подтверждает приложение. Автокоррекция к этим наблюдениям не применяется.');
    }
    this.table();
  }
  choice(parent,key,full){
    const d=this.data, c=d.cases?.[key], selected=d.priorities?.[key];
    const box=add(parent,'div','','choice');
    if(full)add(box,'p',c?[...c.hosts,c.network].filter(Boolean).join('  /  '):'Сейчас не пересекаются · '+key.split('|').slice(2).filter((_,i)=>i%2===0).join('  /  '));
    add(box,'strong',c?'Приоритет'+(!full?' · '+(c.network||c.hosts.join(' / ')):''):'Сохранено · '+d.groups[selected]);
    for(const g of c?.groups||[]){
      const label=d.groups[g]+' · '+title(d.via[g]);
      const b=add(box,'button',label);
      b.setAttribute('aria-pressed',String(g===selected));
      b.onclick=()=>{
        if(this.busy||selected===g)return;
        if(confirm('Сохранить приоритет «'+label+'» для этого пересечения? Все подключения к общему IP получат один выход. При включённом «Авто» после двух плановых сбоев возможна точечная правка роутера.'))
          this.request('priority',{case:key,group:g});
      };
    }
    if(selected){
      const reset=add(box,'button','Сбросить');
      reset.onclick=()=>{if(!this.busy&&confirm('Забыть решение? Автоматическая запись будет снята при следующей плановой проверке с включённым «Авто».'))this.request('priority',{case:key,group:''})};
      if(c&&!d.enabled.includes(selected))add(box,'p','Авто выключено. Решение используется только при проверке.');
    }
  }
  table(){
    if(!this.data)return;
    const d=this.data,body=this.q('#body');
    body.replaceChildren();
    for(const el of this.shadowRoot.querySelectorAll('nav button'))el.classList.toggle('active',el.dataset.tab===this.tab);
    this.q('.bar').hidden=['history','priorities'].includes(this.tab);
    if(this.tab==='priorities'){
      const keys=new Set([...Object.keys(d.cases||{}),...Object.keys(d.priorities||{})]);
      add(body,'p',keys.size?'Решение действует только при совпадении указанных доменов или подсети. При нескольких пересечениях требуется согласованный выбор. Ручные правила и порядок списков сохраняются.':'Пересечений и сохранённых решений нет.','event muted');
      for(const key of keys)this.choice(add(body,'div','','event'),key,true);
      return;
    }
    if(this.tab==='history'){
      for(const e of d.history||[]){
        const row=add(body,'div','','event');add(row,'strong',localTime(e.at));
        add(row,'p',Object.entries(e.counts).map(([k,v])=>title(k)+' · '+v).join('   /   '),'muted');
        for(const msg of [...(e.actions||[]),...(e.warnings||[])])add(row,'p',msg);
      }
      if(!body.childElementCount)add(body,'p','Плановых проверок пока нет','event');
      return;
    }
    const q=this.q('#search').value.toLowerCase().trim(), key=this.q('#list').value,status=this.q('#status').value;
    const rows=d.rows.filter(r=>(this.tab==='routes'||['error','conflict'].includes(r.status))&&
      (!key||r.group===key)&&(!status||r.status===status)&&(r.host.includes(q)||r.hits.some(i=>i.ip.includes(q))));
    if(!rows.length){add(body,'p','Нет доменов по этим условиям','event');return}
    const heading=add(body,'div','','item heading');
    for(const t of ['Домен','Список','Ожидание → выход','Состояние'])add(heading,'span',t);
    for(const r of rows){
      const row=add(body,'div','','item'),dom=add(row,'div','');
      add(dom,'strong',r.host);
      if(r.hits.length){
        const info=add(dom,'details','');add(info,'summary',r.hits.length+' IP');
        for(const hit of r.hits)add(info,'code',hit.ip+' · '+(hit.want||r.want)+' → '+title(hit.via)+(hit.auto?' · авто':''));
      }
      add(row,'span',d.groups[r.group],'muted');
      add(row,'span',([...new Set(r.hits.map(i=>i.want||r.want))].join(', ')||r.want)+' → '+([...new Set(r.hits.map(i=>i.via==='LV'||i.via==='SG'?i.via:title(i.via)))].join(', ')||'—'));
      const dnsMissing=r.status==='error'&&!r.hits.length;
      add(row,'span',dnsMissing?'Нет ответа DNS':labels[r.status],'badge '+r.status);
      if(dnsMissing)add(row,'p','После повтора нет IPv4. Проверить маршрут не удалось.','reason');
      if(r.reasons.length){
        const text=add(row,'div',r.reasons.join(' · '),'reason');
        const help=add(text,'details','');
        add(help,'summary','Как исправить');
        if(r.reasons.some(s=>s.startsWith('Общий IP')))
          add(help,'p','Один IP в одной политике получает один выход. Сохраните приоритет важного сервиса. Для разделения приложений используйте отдельный прокси или правило на устройстве.');
        if(r.reasons.some(s=>s.startsWith('Сеть ')))
          add(help,'p','Приоритет действует в пределах указанной сети. Если роутер не применит точечную правку, она будет снята.');
        if(r.reasons.some(s=>s.startsWith('Ожидается')))
          add(help,'p','Проверьте «Авто» для выбранного списка и результат следующей плановой проверки.');
      }
      if(r.status==='conflict')for(const id of r.cases||[])this.choice(row,id,false);
    }
  }
}
if(!customElements.get('ha-route-watch'))customElements.define('ha-route-watch', RouteWatch);
