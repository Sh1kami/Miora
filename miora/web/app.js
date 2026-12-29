"use strict";
const $=s=>document.querySelector(s), el=(tag,txt,cls)=>{let n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n};
let token=location.hash.slice(1)||sessionStorage.getItem("miora-session")||"";if(token){sessionStorage.setItem("miora-session",token);history.replaceState(null,"",location.pathname)}
let state=null,page="connections",edit=null,selection=null,filter="all",store="steam",steamPreview=null,manifestSource="steam",backupPreview=null;
async function api(path,payload){let opts={headers:{"X-Miora-Session":token}};if(payload!==undefined){opts.method="POST";opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(payload)}let r=await fetch(path,opts);let v=await r.json();if(!r.ok)throw Error(v.error||"Ошибка");return v}
function note(s){$("#notice").textContent=s}
const btn=(text,action,cls)=>{let b=el("button",text,cls);b.type="button";b.addEventListener("click",()=>Promise.resolve(action()).catch(e=>note(e.message)));return b};
function actions(...items){let d=el("div",undefined,"actions");d.append(...items);return d}
function go(p){page=p;render();if(p!=="connections"&&!state.started)api("/api/setting",{key:"started",value:"yes"}).then(()=>state.started=true).catch(e=>note(e.message))}
async function reload(){state=await api("/api/state");document.body.dataset.motion=state.motion;render()}
function openEditor(game=null){edit=game;selection=null;$("#dialogTitle").textContent=game?"Редактировать игру":"Добавить игру";$("#title").value=game?.title||"";$("#favorite").checked=game?.favorite||false;$("#favoriteLabel").hidden=!game;$("#picker").hidden=!!game;$("#choose").disabled=!state.nativePicker;$("#selected").textContent=state.nativePicker?"Выберите EXE или сохраните запись без файла.":"В этом окружении выбор EXE недоступен. Можно сохранить запись.";$("#editor").showModal();$("#title").focus()}
function card(g){
 let source=g.source==="steam"?"Steam":g.source==="epic"?"Epic Games":"Локально";
 let c=el("article",undefined,"card game-card"),cover=el("div",undefined,"cover"),body=el("div",undefined,"game-body");
 cover.dataset.source=g.source==="steam"?"steam":g.source==="epic"?"epic":"local";
 cover.append(el("span",source,"cover-label"),el("span",g.source==="local"?"Локальная запись":"Метаданные","cover-type"));
 let status=el("span",g.available?"Локальный EXE найден":g.source==="steam"?"Метаданные Steam · запуск не подтверждён":g.source==="epic"?"Метаданные Epic · запуск не подтверждён":"Требования не подтверждены","status");
 if(g.available)status.classList.add("status-available");
 body.append(el("h2",g.title),status,el("p",(g.source==="steam"?"Steam AppID "+g.external_id+" · ":g.source==="epic"?"Epic AppName "+g.external_id+" · ":"Локальная запись · ")+"лицензия и требования клиента не подтверждены"));
 let play=btn("Играть",async()=>{if(!confirm("Открыть выбранный локальный EXE?"))return;await api("/api/launch",{id:g.id});await reload();note("Запуск передан системе.")},"primary");play.disabled=!g.launchable;
 let steamGame=g.source==="steam"&&state.steamHandoffEnabled&&state.steamHandoffPlatform;
 let steamPlay=btn("Передать Steam",async()=>{if(!confirm("Передать AppID официальному Steam? Клиент проверит лицензию и может показать окно входа или установки."))return;await api("/api/steam/client",{action:"run",id:g.id});note("Запрос передан Steam; фактический запуск не подтверждён.")});steamPlay.hidden=!steamGame;
 let favorite=btn(g.favorite?"★":"☆",async()=>{await api("/api/edit",{id:g.id,title:g.title,favorite:!g.favorite});await reload()},"favorite-button");
 favorite.setAttribute("aria-label",g.favorite?"Убрать из избранного":"Добавить в избранное");favorite.setAttribute("aria-pressed",String(g.favorite));
 let mainActions=actions(play,favorite);mainActions.classList.add("game-main-actions");
 let secondary=actions(btn("Изменить",()=>openEditor(g)),btn("Убрать",async()=>{if(confirm("Убрать запись? Файлы игры останутся на диске.")){await api("/api/remove",{id:g.id});await reload()}}));secondary.classList.add("game-secondary-actions");
 c.append(cover,body,mainActions,steamPlay,secondary);return c
}
function cards(rows){let d=el("div",undefined,"grid game-grid");if(!rows.length)return el("div","Игры пока не добавлены.","empty");rows.forEach(g=>d.append(card(g)));return d}
function projectLink(label,url){let a=el("a",label+" →","store-link");a.href=url;a.target="_blank";a.rel="noopener noreferrer";return a}
function starReminder(){
 let box=el("section",undefined,"support-note"),copy=el("div");copy.append(el("strong","Нравится Miora?"),el("p","Если хотите, поддержите проект звездой на GitHub. Это необязательно."));
 let close=btn("Больше не показывать",async()=>{await api("/api/setting",{key:"starReminderDismissed",value:"yes"});await reload()});box.append(copy,actions(projectLink("Открыть GitHub",state.project.repository),close));return box
}
function about(){
 const p=state.project,u=p.update;let main=el("div",undefined,"panel about-panel");
 main.append(el("span","ЛОКАЛЬНЫЙ ПРОТОТИП","eyebrow"),el("h2","Miora · "+state.runtime.version),el("p","Личная библиотека игр и локальный импорт метаданных. Нет обязательной регистрации, телеметрии или объединённой кассы."),actions(projectLink("Официальный сайт",p.site),projectLink("Репозиторий",p.repository)),el("p","Официальный сайт и исходники доступны публично. Готового Windows-инсталлятора пока нет."));
 let updates=el("div",undefined,"panel about-panel");
 updates.append(el("h2","Обновления"),el("p","Последняя подтверждённая запись о релизе: "+p.known_release_tag+" (исходный прототип, не Windows-инсталлятор)."),actions(projectLink("Проверить релизы на GitHub",p.releases),projectLink("Скачать исходники релиза",p.known_release)),el("p","Проверка новых версий выполняется в вашем браузере на GitHub; для просмотра открытых релизов вход не требуется. Miora не запрашивает токен и не считает этот переход проверкой обновления."),el("p","Автоустановка отключена: нет подписанного нативного пакета и настроенного доверенного проверяющего компонента. Ничего не скачивается и не запускается автоматически.","update-status"));
 let install=btn("Установить обновление",()=>{});install.disabled=!u.recorded_release.canInstall;updates.append(install);
 let feedback=el("div",undefined,"panel about-panel");
 feedback.append(el("h2","Обратная связь"),el("p","Выберите тип сообщения. Откроется официальная форма GitHub с нужным заголовком. Войдите в свой GitHub, заполните описание и сами нажмите Submit new issue; Miora не отправляет сообщения автоматически. Не публикуйте токены, пути и личные данные. Для создания Issue нужна ваша учётная запись GitHub."),actions(projectLink("Сообщить о баге",p.feedback.bug),projectLink("Предложить идею",p.feedback.idea)));
 let support=el("div",undefined,"panel about-panel");
 support.append(el("h2","Поддержать проект"),el("p","Звезда на GitHub — добровольная поддержка. Доступ к функциям от неё не зависит."),projectLink("Поставить звезду на GitHub",p.repository));
 return [main,updates,feedback,support]
}
function storeLink(v){let a=el("a","Открыть официальный магазин →","store-link");a.href=v.store;a.target="_blank";a.rel="noopener noreferrer";return a}
async function chooseManifest(source){
 let x=await api("/api/"+source+"/choose",{});
 if(!x.preview)return;
 steamPreview=x.preview;manifestSource=source;$("#manifestTitle").textContent=(source==="steam"?"Steam":"Epic Games")+" — предпросмотр импорта";let rows=$("#steamRows");rows.replaceChildren();
 $("#steamSkipped").textContent="Найдено метаданных: "+x.games.length+"; пропущено недопустимых файлов: "+x.skipped;
 for(let g of x.games){let label=el("label"),box=el("input");box.type="checkbox";box.value=g.appid;box.addEventListener("change",()=>{$("#steamConfirm").disabled=!rows.querySelector("input:checked")});label.append(box,el("span",g.title+" · "+(source==="steam"?"AppID ":"AppName ")+g.appid));rows.append(label)}
 $("#steamConfirm").disabled=true;$("#steamPreview").showModal()
}
$("#steamCancel").onclick=()=>{$("#steamPreview").close();steamPreview=null};
$("#steamConfirm").onclick=async()=>{try{
 let ids=[...$("#steamRows").querySelectorAll('input:checked')].map(n=>n.value);
 if(!ids.length){$("#steamSkipped").textContent="Выберите хотя бы одну запись.";return}
 let x=await api("/api/"+manifestSource+"/confirm",{preview:steamPreview,appids:ids});
 $("#steamPreview").close();steamPreview=null;await reload();go("library");note("Добавлено: "+x.added+"; уже есть: "+x.duplicates+".")
}catch(e){$("#steamSkipped").textContent=e.message}};
async function exportBackup(){
 if(!confirm("Сохранить переносимую копию названий игр и избранного без путей EXE и аккаунтов?"))return;
 const data=await api("/api/backup/export"),blob=new Blob([JSON.stringify(data)],{type:"application/json"});
 const url=URL.createObjectURL(blob),a=el("a");a.href=url;a.download="Miora-library.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 note("Копия подготовлена для сохранения.")
}
async function previewBackup(file){
 if(!file)return;
 if(file.size>1048576)throw Error("Максимальный размер копии — 1 МиБ.");
 let x=await api("/api/backup/preview",{text:await file.text()});
 backupPreview=x.preview;$("#backupSummary").textContent="Всего: "+x.total+" · к добавлению: "+x.new+" · уже есть: "+x.existing+". Показаны первые 20 записей.";
 let list=$("#backupRows");list.replaceChildren();for(let row of x.sample)list.append(el("li",row.title+" · "+row.source));
 $("#backupConfirm").disabled=!x.new;$("#backupPreview").showModal()
}
$("#backupCancel").onclick=()=>{$("#backupPreview").close();backupPreview=null};
$("#backupConfirm").onclick=async()=>{try{
 let x=await api("/api/backup/confirm",{preview:backupPreview});$("#backupPreview").close();backupPreview=null;await reload();go("library");note("Добавлено: "+x.added+"; уже есть: "+x.duplicates+".")
}catch(e){$("#backupSummary").textContent=e.message}};
function render(){if(!state)return;let v=$("#view");v.replaceChildren();document.querySelectorAll("[data-page]").forEach(b=>b.setAttribute("aria-current",b.dataset.page===page?"page":"false"));let gameRows=state.games.filter(g=>g.title.toLocaleLowerCase("ru").includes($("#search").value.toLocaleLowerCase("ru")));
if(page==="home"){let hero=el("div",undefined,"hero"),recent=state.games.filter(g=>g.last_launch).sort((a,b)=>b.last_launch.localeCompare(a.last_launch))[0],copy=el("div",undefined,"hero-copy");copy.append(el("span","ВАШЕ ИГРОВОЕ ПРОСТРАНСТВО","eyebrow"),el("h1",recent?recent.title:"Игры рядом"),el("p",recent?"Последний реальный запуск.":"Подключайте источники по мере поддержки или добавьте локальную игру. Никакой регистрации."),actions(btn("Добавить игру",()=>openEditor(),"primary"),btn("Источники",()=>go("connections"))));hero.append(copy);
if(state.artwork){hero.classList.add("hero-with-art");let figure=el("figure",undefined,"hero-figure"),img=el("img");img.src="/hero-art.webp";img.alt="";img.width=900;img.height=900;img.decoding="async";figure.append(img,el("figcaption","Концепт-арт Miora · не скриншот игры"));hero.append(figure)}
v.append(hero,el("h2","Ваша библиотека"),cards(gameRows));if(state.started&&state.games.length&&!state.starReminderDismissed)v.append(starReminder());}
else if(page==="library"){v.append(el("h1","Библиотека"));let t=el("div",undefined,"toolbar");t.append(btn("Добавить игру",()=>openEditor(),"primary"));for(let [id,label] of [["all","Все"],["favorite","Избранное"],["available","Локальный EXE"],["steam","Steam"],["epic","Epic Games"]]){let b=btn(label,()=>{filter=id;render()},"filter-button");b.setAttribute("aria-pressed",String(filter===id));t.append(b)}v.append(t,cards(gameRows.filter(g=>filter==="all"||filter==="favorite"&&g.favorite||filter==="available"&&g.available||filter==="steam"&&g.source==="steam"||filter==="epic"&&g.source==="epic")))}
else if(page==="connections"){v.append(el("h1","Подключения"),el("p","Аккаунт Miora не требуется. На этом этапе доступна локальная библиотека; магазин не считается подключённым после открытия сайта."));if(!state.started)v.append(actions(btn("Продолжить без подключения",()=>go("home"),"primary"),btn("Добавить локальную игру",()=>openEditor())));let grid=el("div",undefined,"grid providers");state.providers.forEach(p=>{let c=el("article",undefined,"card provider-card");c.dataset.provider=p.id;let heading=el("div",undefined,"provider-heading");heading.append(el("div",p.name,"provider-mark"),el("span","Аккаунт не подключён","provider-state"));c.append(heading,el("p",p.note),storeLink(p),el("p",p.clientPolicy));if(p.clientDocs){let a=el("a","Документация клиента →","store-link");a.href=p.clientDocs;a.target="_blank";a.rel="noopener noreferrer";c.append(a)}
if(p.id==="steam"){let enabled=state.steamHandoffEnabled;c.append(el("p",enabled?"Передача Steam разрешена · клиент не подтверждён до запроса":"Передача Steam отключена"));let toggle=btn(enabled?"Отключить передачу":"Разрешить передачу Steam",async()=>{if(!enabled&&!confirm("Разрешить только ручные команды официальному Steam? Miora не перехватывает вход и не скрывает окна. Проверка Windows ещё не завершена."))return;await api("/api/setting",{key:"steamHandoff",value:enabled?"no":"yes"});await reload()});toggle.disabled=!state.steamHandoffPlatform&&!enabled;c.append(toggle);
for(let [op,title] of [["open","Открыть Steam"],["tray","Открыть Steam в трее"]]){let b=btn(title,async()=>{if(!confirm("Открыть официальный клиент? Могут появиться обычные окна входа и обновлений."))return;await api("/api/steam/client",{action:op});note("Запрос передан Steam. Состояние клиента не подтверждено.")});b.disabled=!enabled||!state.steamHandoffPlatform;c.append(b)}}if(p.id==="steam"||p.id==="epic"){let b=btn("Читать локальные манифесты",()=>chooseManifest(p.id));b.disabled=!state.nativePicker;c.append(b)}grid.append(c)});v.append(grid)}
else if(page==="stores"){v.append(el("h1","Магазины"));let t=el("div",undefined,"toolbar");state.providers.forEach(p=>t.append(btn(p.name,()=>{store=p.id;render()},store===p.id?"primary":undefined)));let p=state.providers.find(p=>p.id===store),c=el("div",undefined,"hero");c.append(el("span","ОФИЦИАЛЬНЫЙ ПРОДАВЕЦ","eyebrow"),el("h1",p.name),el("p","Цены и лицензии не подтверждены. Просмотр, выбор и покупка остаются на официальном сайте."),storeLink(p));v.append(t,c)}
else if(page==="downloads"){v.append(el("h1","Загрузки"),el("div","Нет загрузок. Прямой установщик провайдера ещё не подтверждён. Miora не показывает фиктивный прогресс.","empty"))}
else if(page==="about"){v.append(el("h1","О программе"),...about())}
else if(page==="settings"){v.append(el("h1","Настройки"));let c=el("div",undefined,"panel"),s=el("select");for(let [id,label] of [["off","Выкл"],["soft","Мягкие"],["jelly","Желейные"]]){let o=el("option",label);o.value=id;s.append(o)}s.value=state.motion;s.setAttribute("aria-label","Анимации");s.addEventListener("change",async()=>{try{await api("/api/setting",{key:"motion",value:s.value});await reload()}catch(e){note(e.message)}});c.append(el("h2","Анимации"),s,el("p","Данные хранятся локально. Телеметрии нет."));v.append(c);
 let art=el("div",undefined,"panel"),artLabel=el("label",undefined,"artwork-setting"),toggle=el("input");toggle.type="checkbox";toggle.checked=state.artwork;
 toggle.addEventListener("change",async()=>{try{await api("/api/setting",{key:"artwork",value:toggle.checked?"yes":"no"});await reload()}catch(e){toggle.checked=state.artwork;note(e.message)}});
 artLabel.append(toggle,el("span","Показывать концепт-арт на главной"));art.append(el("h2","Оформление"),artLabel,el("p","Локальная иллюстрация без сетевых загрузок и анимации. Отключение не влияет на библиотеку."));v.append(art);

 let backup=el("div",undefined,"panel"),input=el("input");input.type="file";input.accept=".json,application/json";input.setAttribute("aria-label","Выберите переносимую копию Miora");
 input.addEventListener("change",()=>{previewBackup(input.files[0]).catch(e=>note(e.message));input.value=""});
 backup.append(el("h2","Переносимая копия библиотеки"),el("p","Локальные записи и избранное без путей к EXE, аккаунтов и истории запуска."),actions(btn("Сохранить копию",exportBackup,"primary"),input));v.append(backup);
 let status=el("div",undefined,"panel");status.append(el("h2","Состояние"),el("p","Версия "+state.runtime.version+" · Локальная SQLite · Записей: "+state.runtime.records),el("p","Подключённых аккаунтов: "+state.runtime.connectedAccounts+" · Сетевые провайдеры выключены · Windows-проверка не завершена."));v.append(status)}}
document.querySelectorAll("[data-page]").forEach(b=>b.onclick=()=>go(b.dataset.page));$("#search").oninput=()=>{if(page!=="library"&&page!=="home")go("library");else render()};$("#cancel").onclick=()=>$("#editor").close();$("#choose").onclick=async()=>{try{let x=await api("/api/choose",{});selection=x.selection;$("#selected").textContent=x.filename||"Файл не выбран."}catch(e){note(e.message)}};$("#form").onsubmit=async e=>{e.preventDefault();try{if(edit)await api("/api/edit",{id:edit.id,title:$("#title").value,favorite:$("#favorite").checked});else await api("/api/add",{title:$("#title").value,selection});$("#editor").close();await reload();go("library");note("Сохранено локально.")}catch(e){note(e.message)}};
api("/api/state").then(s=>{state=s;page=s.started?"home":"connections";document.body.dataset.motion=s.motion;render()}).catch(e=>note("Откройте Miora через локальный запуск. "+e.message));
