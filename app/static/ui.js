"use strict";
const main = document.querySelector("#main");
const dialog = document.querySelector("#dialog");
const content = document.querySelector("#dialog-content");
let data, filter = "all", query = "", completed = false, authNext = null, timer;
const esc = (x) => String(x).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const kind = i => i.kind === "film" ? "Фильм" : "Сериал";
function minutes(n) {
  if (n < 60) return n + " мин";
  return Math.floor(n/60) + " ч" + (n%60 ? " " + n%60 + " мин" : "");
}
const timing = i => i.kind === "film" ? minutes(i.minutes) : i.episodes + " сер. × " + i.minutes + " мин";
const itemById = id => data.catalog.find(i => i.id === id);
const page = () => ["plan","queue"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "catalog";
function toast(message) {
  const box = document.querySelector("#notice");
  clearTimeout(timer); box.textContent = message;
  timer = setTimeout(() => { box.textContent = ""; }, 5500);
}
async function api(path, body) {
  let response;
  try {
    response = await fetch("/api/" + path, body === undefined ? {} : {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
    });
  } catch {
    throw new Error("Нет связи с локальной программой. Проверьте флешку и окно запуска.");
  }
  let obj;
  try { obj = await response.json(); } catch { throw new Error("Сервис вернул неполный ответ. Обновите страницу."); }
  if (!response.ok) {
    const error = new Error(obj.error || "Не удалось выполнить запрос."); error.status = response.status; throw error;
  }
  return obj;
}
function noticeError(e) {
  const error = dialog.open && dialog.querySelector(".error");
  if (error) error.textContent = e.message; else toast(e.message);
}
async function change(action, payload) {
  try {
    data = await api(action, {...payload, revision:data.revision}); render();
  } catch (e) {
    if (e.status === 409 || e.status === 401) { data = await api("state"); render(); }
    throw e;
  }
}
function navigate(destination) {
  if (page() === destination) render(); else location.hash = destination;
}
function modal(title, body) {
  content.innerHTML = '<div class="dialog-head"><h2 id="dialog-title">'+esc(title)+'</h2><button class="x" type="button" data-action="close" aria-label="Закрыть">×</button></div>'+body;
  if (!dialog.open) dialog.showModal();
  const first = content.querySelector("input, select") || content.querySelector(".primary");
  if (first) first.focus();
}
function needUser(fn) {
  if (data.name) return fn();
  authNext = fn; auth(false);
}
function auth(reg) {
  const action = reg ? "register" : "login";
  modal(reg ? "Создать профиль" : "Вход в Кадротеку", '<form id="auth-form" data-mode="'+action+'"><p class="hint">Профиль и очередь хранятся в папке приложения.</p>'+
    '<label>Имя<input name="name" minlength="2" maxlength="32" required autocomplete="username"></label>'+
    '<label>Пароль<input name="password" type="password" minlength="8" maxlength="128" placeholder="От 8 символов" required autocomplete="'+(reg?"new-password":"current-password")+'"></label>'+
    '<p class="error" role="alert"></p><button class="primary">'+(reg?"Создать профиль":"Войти")+'</button></form>'+
    '<button class="auth-switch" data-action="'+(reg?"login":"register")+'">'+(reg?"Уже есть профиль? Войти":"Создать локальный профиль")+'</button>');
}
function custom() {
  modal("Добавить название", '<form id="create-form"><label>Название<input name="title" maxlength="120" required></label>'+
    '<div class="fieldrow"><label>Тип<select name="kind"><option value="film">Фильм</option><option value="series">Сериал</option></select></label>'+
    '<label>Год выпуска<input name="year" type="number" min="1888" max="2199" placeholder="Например, 2024" required></label></div>'+
    '<label data-episodes hidden>Количество серий<input name="episodes" type="number" min="1" max="10000" disabled></label>'+
    '<label><span id="time-label">Длительность фильма, мин</span><input name="minutes" type="number" min="1" max="1440" required></label>'+
    '<p class="hint">Название появится в вашем каталоге и очереди.</p><p class="error" role="alert"></p>'+
    '<button class="primary">Добавить в очередь</button></form>');
}
function budgetPanel(isPlan = false) {
  return '<section class="planner"><div><h2>'+(isPlan?"Свободное время":"План на вечер")+'</h2><p>'+
    (isPlan?"Фильмы и следующие серии подбираются по порядку вашей очереди.":"Подберите фильмы и серии из своей очереди под свободное время.")+
    '</p></div><form class="budget-form" id="budget-form"><label for="budget">Сколько времени есть?</label>'+
    '<div class="row"><div class="minute"><input id="budget" name="budget" type="number" min="1" max="1440" value="'+data.budget+'" required><span>мин</span></div>'+
    '<button class="light">'+(isPlan?"Пересчитать":"Подобрать")+'</button></div></form></section>';
}
function empty(title, detail, button, action) {
  return '<section class="empty"><h2>'+esc(title)+'</h2><p>'+esc(detail)+'</p>'+(button?'<button class="outline" data-action="'+action+'">'+esc(button)+'</button>':'')+'</section>';
}
function tab(label, action, value, active) {
  return '<button type="button" data-action="'+action+'" data-value="'+value+'" aria-pressed="'+active+'">'+label+'</button>';
}
function catalogGrid() {
  const wanted = query.trim().toLocaleLowerCase("ru");
  const items = data.catalog.filter(i => (filter === "all" || i.kind === filter) && i.title.toLocaleLowerCase("ru").includes(wanted));
  if (!items.length) return empty("Ничего не найдено","Попробуйте другое название или измените фильтр.","Сбросить поиск","reset");
  return '<div class="grid">'+items.map(i => {
    const entry = data.queue.find(e => e.id === i.id);
    return '<article class="card"><div class="card-head"><span class="kind">'+kind(i)+'</span><span>'+i.year+'</span></div>'+
      '<h3>'+esc(i.title)+'</h3><div class="card-foot"><span>'+timing(i)+'</span>'+
      (entry ? '<span class="inqueue">'+(entry.watched === i.episodes?"Просмотрено":"В очереди")+'</span>' :
        '<button class="add" data-action="add" data-id="'+i.id+'" aria-label="В очередь: '+esc(i.title)+'">+ В очередь</button>')+'</div></article>';
  }).join("")+'</div>';
}
function catalogPage() {
  return '<div class="heading"><h1>Каталог</h1><button class="outline" data-action="create">+ Добавить название</button></div>'+budgetPanel()+
    '<div class="toolbar"><div class="tabs" aria-label="Тип названия">'+tab("Все","filter","all",filter==="all")+tab("Фильмы","filter","film",filter==="film")+tab("Сериалы","filter","series",filter==="series")+
    '</div><input class="search" type="search" id="search" aria-label="Поиск по названию" placeholder="Поиск по названию" value="'+esc(query)+'"></div><div id="results">'+catalogGrid()+'</div>';
}
function tool(label,action,id,extra="",disabled=false) {
  return '<button class="small" data-action="'+action+'" data-id="'+id+'" '+extra+(disabled?" disabled":"")+'>'+label+'</button>';
}
function queuePage() {
  const heading = '<div class="heading"><h1>Моя очередь</h1><button class="outline" data-action="catalog">В каталог</button></div>';
  if (!data.name) return heading+empty("Ваша очередь просмотров","Войдите или создайте локальный профиль, чтобы сохранить фильмы и сериалы.","Войти","signin");
  const active = data.queue.filter(e => e.watched < itemById(e.id).episodes);
  const done = data.queue.filter(e => e.watched === itemById(e.id).episodes);
  const rows = completed ? done : active;
  const controls = '<div class="toolbar"><div class="tabs">'+tab("В очереди · "+active.length,"queue-tab","active",!completed)+tab("Просмотрено · "+done.length,"queue-tab","done",completed)+'</div></div>';
  if (!rows.length) return heading+controls+(completed?empty("Пока ничего не просмотрено","Здесь появятся фильмы и сериалы, которые вы отметите целиком.","",""):empty("Очередь пока пуста","Добавьте из каталога фильм или сериал, который собираетесь посмотреть.","Открыть каталог","catalog"));
  const total = active.reduce((s,e)=>s+(itemById(e.id).episodes-e.watched)*itemById(e.id).minutes,0);
  return heading+controls+(!completed ? '<p class="sub stack">Время на всю очередь — <strong>'+minutes(total)+'</strong></p>' : '')+
    '<div class="list">'+rows.map((e,idx)=>{
      const i = itemById(e.id), id = i.id;
      const status = i.kind === "series" ? ' · Просмотрено '+e.watched+' из '+i.episodes : '';
      return '<article class="listitem"><div><h3>'+esc(i.title)+'</h3><p>'+kind(i)+' · '+i.year+' · '+timing(i)+status+'</p></div><div class="queue-tools">'+
        (!completed?tool("Выше","up",id,"",idx===0)+tool("Ниже","down",id,"",idx===rows.length-1):"")+
        tool(i.kind==="series"?"Отметить серии":completed?"Вернуть в очередь":"Просмотрено","progress",id)+tool("Убрать","remove",id)+'</div></article>';
    }).join("")+'</div>';
}
function planPage() {
  const heading = '<div class="heading"><h1>План на вечер</h1></div>';
  if (!data.name) return heading+empty("План из вашей очереди","Войдите в профиль, чтобы подобрать просмотр по свободному времени.","Войти","signin");
  const p = data.plan;
  let body;
  if (!p.slots.length) {
    const durations = data.queue.filter(e=>e.watched<itemById(e.id).episodes).map(e=>itemById(e.id).minutes);
    body = durations.length ? empty("Пока ничего не помещается","Для самого короткого просмотра нужно "+minutes(durations.reduce((a,b)=>Math.min(a,b)))+". Увеличьте свободное время.","",""):
      empty("Добавьте названия в очередь","Для плана нужен хотя бы один непросмотренный фильм или серия.","Открыть каталог","catalog");
  } else {
    body = '<div class="list">'+p.slots.map(slot=>{
      const i = itemById(slot.id);
      const detail = i.kind==="film"?"Фильм целиком":slot.first===slot.last?"Серия "+slot.first:"Серии "+slot.first+"–"+slot.last;
      return '<article class="listitem"><div><h3>'+esc(i.title)+'</h3><p>'+detail+'</p></div><span class="slot-time">'+minutes(slot.minutes)+'</span></article>';
    }).join("")+'</div>';
  }
  return heading+budgetPanel(true)+'<dl class="summary"><div><dt>Свободное время</dt><dd>'+minutes(p.budget)+'</dd></div><div><dt>Займёт просмотр</dt><dd>'+minutes(p.used)+'</dd></div><div><dt>Останется</dt><dd>'+minutes(p.left)+'</dd></div></dl>'+body;
}
function render() {
  const section = page();
  main.innerHTML = section==="queue" ? queuePage() : section==="plan" ? planPage() : catalogPage();
  document.querySelectorAll("[data-nav]").forEach(a=>{
    if(a.dataset.nav===section) a.setAttribute("aria-current","page"); else a.removeAttribute("aria-current");
  });
  document.querySelector("#account").textContent = data.name || "Войти";
  document.title = main.querySelector("h1").textContent+" · Кадротека";
}
function progress(id) {
  const i = itemById(id), e = data.queue.find(row=>row.id===id);
  if (i.kind === "film") return change("progress",{id,watched:1-e.watched}).then(()=>toast(e.watched ? "Фильм возвращён в очередь." : "Фильм отмечен просмотренным."));
  modal("Отметить серии",'<form id="progress-form" data-id="'+id+'"><p>'+esc(i.title)+'</p><label>Сколько серий просмотрено всего?<input name="watched" type="number" min="0" max="'+i.episodes+'" value="'+e.watched+'" required></label><p class="hint">Всего серий — '+i.episodes+'.</p><p class="error" role="alert"></p><button class="primary">Сохранить прогресс</button></form>');
}
async function action(a,btn) {
  const id = btn.dataset.id;
  switch(a) {
    case "signin": authNext=null; auth(false); break;
    case "register": auth(true); break;
    case "login": auth(false); break;
    case "close": dialog.close(); break;
    case "catalog": navigate("catalog"); break;
    case "filter": filter=btn.dataset.value; render(); break;
    case "reset": query=""; filter="all"; render(); break;
    case "queue-tab": completed=btn.dataset.value==="done"; render(); break;
    case "create": return needUser(custom);
    case "add": return needUser(async()=>{ await change("add",{id}); toast("Добавлено в очередь."); });
    case "progress": return progress(id);
    case "up": case "down": return change("move",{id,step:a==="up"?-1:1});
    case "remove":
      modal("Убрать из очереди?",'<p>«'+esc(itemById(id).title)+'» останется в каталоге. Отметка о просмотре будет сброшена.</p><p class="error" role="alert"></p><div class="form-actions"><button class="outline" data-action="close">Отмена</button><button class="primary" data-action="confirm-remove" data-id="'+id+'">Убрать</button></div>'); break;
    case "confirm-remove": await change("remove",{id}); dialog.close(); toast("Убрано из очереди."); break;
    case "logout": await api("logout",{}); data=await api("state"); dialog.close(); query=""; filter="all"; completed=false; navigate("catalog"); break;
  }
}
document.addEventListener("click",async event=>{
  const btn=event.target.closest("button[data-action]");
  if (!btn || btn.disabled) return;
  btn.disabled=true;
  try { await action(btn.dataset.action,btn); } catch(e){ noticeError(e); } finally { btn.disabled=false; }
});
document.querySelector("#account").addEventListener("click",()=>{
  if (!data) return;
  if (data.name) modal("Локальный профиль",'<p>'+esc(data.name)+'</p><p class="hint">Ваша очередь сохранена в папке приложения.</p><p class="error" role="alert"></p><div class="form-actions"><button class="primary" data-action="logout">Выйти из профиля</button></div>');
  else { authNext=null; auth(false); }
});
document.addEventListener("input",e=>{
  if(e.target.id==="search"){query=e.target.value; document.querySelector("#results").innerHTML=catalogGrid();}
});
document.addEventListener("change",e=>{
  if(e.target.name==="kind"){
    const series=e.target.value==="series", field=content.querySelector("[data-episodes]");
    field.hidden=!series;field.firstElementChild.disabled=!series;field.firstElementChild.required=series;
    content.querySelector("#time-label").textContent=series?"Средняя длительность серии, мин":"Длительность фильма, мин";
  }
});
document.addEventListener("submit",async event=>{
  event.preventDefault();
  const form=event.target, btn=form.querySelector("button");
  if(btn.disabled) return;
  btn.disabled=true;
  const fields=Object.fromEntries(new FormData(form));
  try{
    if(form.id==="auth-form"){
      data=await api(form.dataset.mode,fields); dialog.close(); render();
      const fn=authNext; authNext=null; if(fn) await fn();
    } else if(form.id==="budget-form"){
      await needUser(async()=>{await change("plan",{budget:Number(fields.budget)});navigate("plan");});
    } else if(form.id==="create-form"){
      await change("create",{...fields,year:Number(fields.year),minutes:Number(fields.minutes),episodes:Number(fields.episodes||1)});
      dialog.close();completed=false;navigate("queue");toast("Название добавлено в вашу очередь.");
    } else if(form.id==="progress-form"){
      await change("progress",{id:form.dataset.id,watched:Number(fields.watched)});dialog.close();toast("Прогресс сохранён.");
    }
  } catch(e){noticeError(e);} finally{btn.disabled=false;}
});
window.addEventListener("hashchange",()=>{if(data){render();window.scrollTo(0,0);}});
api("state").then(s=>{data=s;render();}).catch(e=>{main.innerHTML='<h1>Не удалось открыть каталог</h1><p class="stack">'+esc(e.message)+'</p><a class="outline" href="/">Повторить</a>';});
