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
#analytics{padding:16px 20px}#journal-filters,.stats,.pager,.frequent{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
#analytics input{flex:1;min-width:130px}#analytics select{min-width:0}#journal-show{background:#096c60;color:white}
.stats{margin:16px 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr))}
.stats div{border:1px solid var(--line);border-radius:10px;padding:10px 14px}.stats strong{display:block;font-size:21px}
.pager{padding:14px 20px;justify-content:space-between}.frequent button{padding:5px 9px;font-size:12px;overflow-wrap:anywhere}
.event .badge{margin-top:4px}.event code{font-size:12px}.event details{color:inherit}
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
    <div class="muted" id="fast"></div><div id="cards"></div><div id="notice" role="alert"></div><div id="hint" aria-live="polite"></div><div id="voice"></div>
    <section><nav><button data-tab="routes">Домены</button><button data-tab="issues">Отклонения</button><button data-tab="priorities">Приоритеты</button><button data-tab="history">Журнал</button></nav>
    <div class="bar"><input id="search" type="search" placeholder="Найти домен или IP" aria-label="Домен или IP">
    <select id="list" aria-label="Список"></select><select id="status" aria-label="Состояние"><option value="">Все статусы</option></select></div>
    <div id="analytics" hidden>
    <div id="journal-filters" role="search"><input id="journal-term" type="search" maxlength="253" placeholder="Домен или IP" aria-label="Поиск в журнале">
    <select id="journal-days" aria-label="Период"><option value="1">За сутки</option><option value="7">За неделю</option><option value="30">За 30 дней</option></select>
    <select id="journal-type" aria-label="Тип события"><option value="all">Все проверки</option><option value="issues">Отклонения</option><option value="changes">Изменения DNS</option><option value="actions">Действия</option></select>
    <button type="button" id="journal-show">Показать</button><button type="button" id="csv" disabled>Скачать CSV</button></div>
    <div id="stats" aria-live="polite"></div></div>
    <div id="body"></div></section>
    <footer>С «Авто» проверяем активные подключения TCP/UDP 443 каждые 10 с. Полный опрос каждые 15 минут. При отклонении сразу перепроверяем IPv4 через TCP 443 с Home Assistant. Кнопка «Проверить сейчас» не меняет маршруты.</footer></main>`;
    this.q=s=>this.shadowRoot.querySelector(s);
    this.tab='routes';
    for(const [v,t] of Object.entries(labels)) this.q('#status').add(new Option(t,v));
    for(const el of this.shadowRoot.querySelectorAll('.bar input,.bar select')) el.oninput=()=>this.table();
    for(const el of this.shadowRoot.querySelectorAll('nav button')) el.onclick=()=>{
      this.tab=el.dataset.tab;this.q('#status').value='';this.table();
      if(this.tab==='history')this.journal();
    };
    this.q('#journal-show').onclick=()=>this.journal();
    this.q('#journal-term').onkeydown=e=>{
      if(e.key==='Enter'&&!e.isComposing){e.preventDefault();this.journal()}
    };
    for(const el of this.shadowRoot.querySelectorAll('#analytics select'))el.onchange=()=>this.journal();
    this.q('#refresh').onclick=()=>this.request('refresh');
    this.q('#menu').onclick=()=>this.dispatchEvent(new CustomEvent('hass-toggle-menu',{bubbles:true,composed:true}));
  }
  set hass(hass){this._hass=hass;if(this.isConnected && !this.data && !this.busy)this.request('get')}
  connectedCallback(){
    if(this._hass)this.request('get');
    this.timer=setInterval(()=>{if(!document.hidden)this.request('get')},10000);
  }
  disconnectedCallback(){clearInterval(this.timer)}
  async request(action,params={}){
    if(this.busy || !this._hass)return;
    this.busy=true;
    const refresh=this.q('#refresh');
    refresh.disabled=true;
    if(action!=='get')refresh.textContent=action==='priority'&&!params.apply_split?'Сохраняю…':'Проверяю…';
    try{
      const next=await this._hass.callWS({type:'route_watch/control',action,...params});
      const watch=next.watch;
      this.q('#fast').textContent=!next.enabled.length?'Автокоррекция выключена':watch?.error?'Быстрая проверка недоступна · повтор через минуту':
        (next.blocked||next.ready===false)?'Быстрая проверка приостановлена':watch?.at?'Активные подключения · '+new Date(watch.at*1000).toLocaleTimeString()+' · сканирований '+watch.scans+' · точечных проверок '+watch.checks:'';
      const content=state=>JSON.stringify({...state,watch:undefined});
      if(action==='get' && this.data && content(next)===content(this.data) && !this.q('#notice').textContent)return;
      this.data=next;
      this.q('#notice').textContent='';
      this.render();
      if(action!=='get' && this.tab==='history')this.journal();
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
        if(active || confirm('Включить автоматическое изменение списка «'+name+'» при первом подтверждённом отклонении? Ручные сети и общие IP останутся без изменений.'))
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
      (d.warnings||[]).find(w=>!w.startsWith('route/')) || (d.actions||[]).join(' · ') || (d.rows.some(r=>r.status==='conflict')?'Выберите приоритет для пересечения. Без вашего решения общие IP и ручные сети защищены.':'');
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
    const split=selected==='__separate__', fields=key.split('|');
    const pair=fields[0]==='dns' && fields.length===5;
    const members=c?.groups || (pair?[fields[1],fields[3]]:[]);
    const box=add(parent,'div','','choice');
    if(full)add(box,'p',c?[...c.hosts,c.network].filter(Boolean).join('  /  '):'Сейчас не пересекаются · '+key.split('|').slice(2).filter((_,i)=>i%2===0).join('  /  '));
    add(box,'strong',c?'Приоритет'+(!full?' · '+(c.network||c.hosts.join(' / ')):''):'Сохранено · '+(split?'Разделять':d.groups[selected]));
    if(pair){
      const control=add(box,'button','Разделять');
      control.setAttribute('aria-pressed',String(split));
      control.onclick=()=>{
        if(this.busy)return;
        if(confirm('Проверить отдельные выходы для '+fields[2]+' и '+fields[4]+' сейчас? При включённом «Авто» в обоих списках устаревшая запись может быть удалена и сразу возвращена. При общем IP роутер останется без изменений.'))
          this.request('priority',{case:key,group:'__separate__',apply_split:true});
      };
    }
    for(const g of c?.groups||[]){
      const label=d.groups[g]+' · '+title(d.via[g]);
      const b=add(box,'button',label);
      b.setAttribute('aria-pressed',String(g===selected));
      b.onclick=()=>{
        if(this.busy||selected===g)return;
        if(confirm('Сохранить приоритет «'+label+'» для этого пересечения? Все подключения к общему IP получат один выход. При включённом «Авто» после перепроверки возможна точечная правка роутера.'))
          this.request('priority',{case:key,group:g});
      };
    }
    if(selected){
      const reset=add(box,'button','Сбросить');
      reset.onclick=()=>{if(!this.busy&&confirm('Забыть решение? Автоматическая запись будет снята при следующей плановой проверке с включённым «Авто».'))this.request('priority',{case:key,group:''})};
      if(split){
        for(const [index,host] of [fields[2],fields[4]].entries()){
          const row=d.rows.find(r=>r.host===host);
          const exits=[...new Set(row?.hits.map(i=>title(i.via))||[])];
          add(box,'p',host+' · ожидается '+title(d.via?.[members[index]])+' · фактически '+(exits.join(', ')||'нет данных'));
        }
        const hits=fields.filter((_,i)=>i===2||i===4).map(h=>d.rows.find(r=>r.host===h)?.hits||[]);
        if(hits[0].some(a=>hits[1].some(b=>a.ip===b.ip)))
          add(box,'p','Общий IP в текущем DNS. В AdGuard Home сравните ответы разных DNS-серверов для этой пары. Если адреса различаются, задайте сервер для конкретного домена и повторите проверку.');
        else if(c)add(box,'p','Для группы доменов выберите «Разделять» у каждой пересекающейся пары. Автокоррекция проверит все выходы после обновления просроченной записи.');
      }
      if(split?members.some(g=>!d.enabled.includes(g)):c&&!d.enabled.includes(selected))add(box,'p','Авто выключено. Решение используется только при проверке.');
    }
  }
  async journal(page=0){
    const stats=this.q('#stats'), body=this.q('#body');
    const ticket=this.journalTicket=Symbol();
    const csv=this.q('#csv'),show=this.q('#journal-show');
    csv.disabled=true;
    show.textContent='Загрузка…';
    stats.textContent='Загружаю журнал…';
    body.replaceChildren();
    try{
      const field=this.q('#journal-term'),filter=this.q('#journal-type');
      const search=field.value.trim().toLowerCase(),days=Number(this.q('#journal-days').value);
      const data=await this._hass.callWS({type:'route_watch/control',action:'analytics',
        days,category:filter.value,search,page});
      if(this.tab!=='history'||this.journalTicket!==ticket)return;
      stats.replaceChildren();
      const services=Object.entries(data.services||{});
      csv.disabled=!services.length;
      csv.onclick=()=>{
        const lines=['domain,checks_with_issues,dns_changes,verified_after_action,observed_failure_seconds'];
        for(const [host,s] of services){
          if(/^[a-z0-9][a-z0-9.-]*$/i.test(host))lines.push([host,s.issues,s.changes,s.fixed,s.seconds].join(','));
        }
        const link=document.createElement('a');
        link.href=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/csv;charset=utf-8'}));
        link.download='route-watch-'+days+'d.csv';link.click();
        setTimeout(()=>URL.revokeObjectURL(link.href),5000);
      };
      const summary=add(stats,'div','','stats');
      for(const [label,value] of [['Проверок',data.total],['С отклонениями',data.issues],
          ['Со сменой IP',data.changes],['С действиями',data.actions]]){
        const cell=add(summary,'div','');add(cell,'small',label);add(cell,'strong',value);
      }
      if(data.top.length){
        const top=add(stats,'div','','frequent');add(top,'small','Частые отклонения');
        for(const [host,n] of data.top){
          const b=add(top,'button',host+' · '+n);
          b.onclick=()=>{field.value=host;filter.value='issues';this.journal()};
        }
      }
      if(services.length){
        const detail=add(stats,'details','');add(detail,'summary','Статистика по доменам · '+services.length);
        add(detail,'p','Время сбоя учитывает только интервалы между двумя замерами с отклонением с разницей до 20 минут. Для архива время и исправления могут быть неполными.','muted');
        for(const [h,s] of services.sort((a,b)=>b[1].issues-a[1].issues)){
          add(detail,'code',h+' · отклонений '+s.issues+' · смен IP '+s.changes+' · восстановлений после действий '+s.fixed+' · сбой '+s.seconds+' с');
        }
      }
      add(stats,'small','До 30 дней или 8 192 проверок. Фильтры выбирают целые проверки. Архив содержит только ранее сохранённые данные.');
      if(!data.events.length)add(body,'p','Нет записей за выбранный период','event');
      for(const e of data.events){
        const row=add(body,'div','','event'),header=add(row,'div','','row');
        const kind={fast:'Точечная',manual:'Ручная',full:'Плановая',archive:'Архив'}[e.kind];
        add(header,'strong',localTime(e.at)+' · '+kind);
        const n=Object.keys(e.problems).length, warning=e.warnings.length;
        add(header,'span',n?'Отклонения · '+n:warning?'Предупреждение':e.actions.length?'Выполнено':'Без отклонений',
          'badge'+(n||warning?' conflict':''));
        add(row,'p',Object.entries(e.counts).map(([k,v])=>title(k)+' · '+v).join('   /   '),'muted');
        for(const [key,v] of Object.entries(e.before))add(row,'p','До перепроверки · '+key+' · '+v.join(', '));
        for(const msg of e.actions)add(row,'p',msg);
        for(const [key,v] of Object.entries(e.problems))add(row,'p',key+' · '+v.join(', '));
        for(const msg of e.warnings)if(!Object.hasOwn(e.problems,msg.split(' · ')[0]))add(row,'p',msg);
        const changed=Object.entries(e.changes);
        if(changed.length){
          const details=add(row,'details','');details.open=filter.value==='changes';
          add(details,'summary','Изменения DNS · '+changed.length);
          for(const [host,change] of changed)add(details,'code',host+'  '+[
            ...change.added.map(ip=>'+ '+ip),...change.removed.map(ip=>'− '+ip)].join('  '));
        }
        const routes=Object.entries(e.routes).filter(([host,hits])=>!search||host.includes(search)||hits.some(h=>h[0].includes(search)));
        if(routes.length){
          const details=add(row,'details','');details.open=!!search&&routes.length<=3;
          add(details,'summary','Доменов с IPv4 · '+routes.length+' · ожидание → выход');
          for(const [host,hits] of routes)add(details,'code',host+'  '+hits.map(([ip,to,via])=>ip+' ('+to+' → '+via+')').join(', '));
        }
      }
      if(page||data.total>data.size){
        const nav=add(body,'div','','pager');
        const prev=add(nav,'button','← Назад');prev.disabled=!page;prev.onclick=()=>this.journal(page-1);
        add(nav,'span',(page+1)+' / '+Math.ceil(data.total/data.size));
        const next=add(nav,'button','Далее →');next.disabled=(page+1)*data.size>=data.total;next.onclick=()=>this.journal(page+1);
      }
    }catch(err){
      if(this.journalTicket===ticket){
        csv.disabled=true;
        body.replaceChildren();
        stats.textContent='Не удалось открыть журнал. '+(err?.message||'Нажмите «Показать», чтобы повторить.');
      }
    }finally{
      if(this.journalTicket===ticket)show.textContent='Показать';
    }
  }
  table(){
    if(!this.data)return;
    const d=this.data,body=this.q('#body');
    for(const el of this.shadowRoot.querySelectorAll('nav button'))el.classList.toggle('active',el.dataset.tab===this.tab);
    this.q('.bar').hidden=['history','priorities'].includes(this.tab);
    this.q('#analytics').hidden=this.tab!=='history';
    if(this.tab==='history')return;
    body.replaceChildren();
    if(this.tab==='priorities'){
      const keys=new Set([...Object.keys(d.cases||{}),...Object.keys(d.priorities||{})]);
      add(body,'p',keys.size?'Решение действует только при совпадении указанных доменов или подсети. При нескольких пересечениях требуется согласованный выбор. Ручные правила и порядок списков сохраняются.':'Пересечений и сохранённых решений нет.','event muted');
      for(const key of keys)this.choice(add(body,'div','','event'),key,true);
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
        for(const [ip,bindings] of Object.entries(r.cache||{})){
          for(const [host,b] of Object.entries(bindings)){
            if(Number.isInteger(b.ttl)&&Number.isInteger(b.age))
              add(help,'code',ip+' · '+host+' · возраст '+b.age+' с · TTL '+b.ttl+' с');
          }
        }
        if(r.reasons.some(s=>s.includes('кэше роутера')||s.includes('текущем DNS')))
          add(help,'p','Проверьте «Авто» у обоих списков. Если обе службы получают один IP, для их разделения потребуется отдельный прокси или разные DNS-ответы.');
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
