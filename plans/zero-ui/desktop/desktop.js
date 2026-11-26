(function desktop() {
  'use strict';
  const paths = {
    'square-pen':'M14 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-9 M15 5l4 4 M10 14l-1 4 4-1 9-9-3-3z',
    calendar:'M4 7h16v13H4z M4 10h16 M8 3v5 M16 3v5', chat:'M4 4h16v12H9l-5 4z',
    settings:'M4 7h9m4 0h3M4 17h3m4 0h9 M17 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0 M11 17a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
    folder:'M3 6h6l2 2h10v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z',
    file:'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6m-6 4h5', sheet:'M4 4h16v16H4z M4 9h16 M9 9v11 M4 14h16',
    x:'m6 6 12 12M18 6 6 18',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l4 2',
    check:'m4 12 5 5L20 6', chevron:'m9 5 7 7-7 7', 'chevron-right':'m9 5 7 7-7 7', 'chevron-down':'m5 9 7 7 7-7',
    panel:'M3 5h18v14H3z M9 5v14', plus:'M12 5v14M5 12h14', arrow:'M4 12h16m-6-6 6 6-6 6',
    'arrow-up':'M12 20V4m-6 6 6-6 6 6', 'arrow-left':'M20 12H4m6-6-6 6 6 6', 'arrow-right':'M4 12h16m-6-6 6 6-6 6',
    shield:'M12 3 4 6v6c0 5 5 8 8 9 4-2 8-5 8-9V6z M8 12l3 3 5-6',
    paperclip:'m8 12 6-6a3 3 0 0 1 4 4l-8 8a5 5 0 0 1-7-7l8-8m2 7-6 6',
    history:'M3 10a9 9 0 1 1 1 7 M3 4v6h6 M12 7v5l4 2', play:'m7 4 13 8-13 8z',
    download:'M12 3v12m-5-5 5 5 5-5 M4 16v4h16v-4', refresh:'M20 10a8 8 0 0 0-14-5L3 8m0-5v5h5 M4 14a8 8 0 0 0 14 5l3-3m0 5v-5h-5',
    image:'M3 4h18v16H3z M4 17l6-6 4 4 3-3 4 4', lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3',
    activity:'M2 12h5l3-7 5 14 3-7h4', list:'M8 6h12M8 12h12M8 18h12M4 6h.1M4 12h.1M4 18h.1',
    globe:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M3 12h18 M12 3c5 5 5 13 0 18-5-5-5-13 0-18',
    more:'M4 12h.1M12 12h.1M20 12h.1', alert:'M12 3 2 20h20z M12 9v5 M12 17h.1',
    pause:'M8 4v16 M16 4v16', info:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 11v6 M12 7h.1',
    'external-link':'M13 4h7v7m0-7L10 14 M10 6H4v14h14v-6',
    search:'M15.5 15.5 21 21 M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0',
    sun:'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0',
    moon:'M20.8 15.3A9 9 0 0 1 8.7 3.2 9 9 0 1 0 20.8 15.3Z'
  };
  const aliases = {message:'chat','message-square':'chat','file-text':'file', 'file-spreadsheet':'sheet', 'calendar-clock':'calendar','rotate-ccw':'history','refresh-cw':'refresh', 'circle-alert':'alert', 'circle-check':'check', 'loader':'activity','sliders-horizontal':'settings','monitor':'panel','chevron-left':'arrow-left'};
  function icon(name,size=18) {
    return `<svg aria-hidden="true" width="${Number(size)||18}" height="${Number(size)||18}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths[aliases[name]] || paths.list}"/></svg>`;
  }
  function brand() {
    // App header mark (frontend/src/components/layout/header.tsx): 24px foreground tile, 6px radius, lucide Sparkles.
    return `<span class="brand-glyph" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/><path d="M20 3v4"/><path d="M22 5h-4"/><path d="M4 17v2"/><path d="M5 18H3"/></svg></span>`;
  }
  const $ = s=>document.querySelector(s);
  function escape(value) {
    return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
  const state = {rooms:[{id:'supply',name:'납품 일정 검토'},{id:'bid',name:'입찰 공고 확인'},{id:'weekly',name:'주간 업무 정리'}],
    preferred:'Claude Code',enabled:{'Claude Code':true,'Codex':true},approved:false,room:'supply',view:'chat'};
  const messages = new Map(), drafts = new Map(), chatScroll = new Map(), previousPrompt = new Map([['supply','납기 변경 공지를 확인하고 현황표에 반영할 내용을 알려줘.']]);
  const main = $('#main'), dialog = $('#dialog'), inspector = $('#inspector');
  const compactNav = window.matchMedia('(max-width: 840px)');
  const compactInspector = window.matchMedia('(max-width: 1070px)');
  let modalOpener, inspectorOpener, toastTimer;
  function modal(title,html,opener) {
    if(!dialog.open) modalOpener = opener || document.activeElement;
    $('#dialog-title').textContent=title;
    $('#dialog-body').innerHTML=html;
    if(!dialog.open) dialog.showModal();
    dialog.scrollTop=0;
  }
  function returnFocus(opener, fallback=main) {
    if (opener?.isConnected && opener.getClientRects().length && !opener.disabled && !opener.closest('[inert]')) opener.focus();
    else if (document.activeElement === document.body || !document.activeElement?.getClientRects().length) fallback.focus();
  }
  function syncInspector(){ main.inert = !inspector.hidden && compactInspector.matches; }
  function inspect(title,html,opener) {
    if(inspector.hidden) inspectorOpener=opener || document.activeElement;
    $('#inspector-title').textContent=title;
    $('#inspector-body').innerHTML=html;
    inspector.hidden=false;
    $('#work-area').classList.add('inspector-open');
    $('#room-files').setAttribute('aria-expanded','true');
    syncInspector();
    $('#inspector-body').scrollTop=0;
    inspector.querySelector('button').focus();
  }
  function closeInspector(restore=true) {
    if(inspector.hidden) return;
    inspector.hidden=true;
    $('#work-area').classList.remove('inspector-open');
    $('#room-files').setAttribute('aria-expanded','false');
    syncInspector();
    if(restore) returnFocus(inspectorOpener,$('#room-files').hidden?main:$('#room-files'));
  }
  function close() { if(dialog.open) dialog.close(); else closeInspector(); }
  dialog.addEventListener('close',()=>returnFocus(modalOpener, $('#prompt') || main));
  function toast(text) {
    $('#toast').textContent=text; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('#toast').textContent='',2800);
  }
  function roomName(id){return state.rooms.find(x=>x.id===id)?.name||'새 대화';}
  function historyFor(id){if(!messages.has(id)) messages.set(id,[]); return messages.get(id);}
  function renderRooms(){
    const schedule=state.view==='runs';
    const query=$('#room-search').hidden?'':$('#room-query').value.trim().toLocaleLowerCase();
    const items=schedule?[{id:'',name:'모든 방'},...state.rooms]:state.rooms.filter(room=>room.name.toLocaleLowerCase().includes(query));
    $('#rooms').innerHTML=items.map(({id,name})=>`<button class="room-link" data-action="${schedule?'run-room-scope':'room'}" data-id="${escape(id)}" ${(schedule?window.pookaRuns.scope():state.room)===id?'aria-current="page"':''}>${icon(id?'chat':'list',15)}<span>${escape(name)}</span></button>`).join('')||'<p class="room-empty" role="status">일치하는 대화가 없습니다.</p>';
  }
  function navigation(){
    const schedule=state.view==='runs';
    $('#room-caption').textContent=schedule?'예약 범위':'최근 대화';
    $('.new-room').hidden=schedule;
    $('#room-search-toggle').hidden=schedule;
    if(schedule){$('#room-search').hidden=true;$('#room-search-toggle').setAttribute('aria-expanded','false');}
    renderRooms();
    for(const [id,active] of [['nav-chat',!schedule],['nav-schedules',schedule]]){
      if(active) $(`#${id}`).setAttribute('aria-current','page');
      else $(`#${id}`).removeAttribute('aria-current');
    }
    $('#room-files').hidden=state.view!=='chat'||state.room!=='supply';
    $('#breadcrumb').textContent=schedule?'예약 작업':roomName(state.room);
    $('#breadcrumb').title=$('#breadcrumb').textContent;
    document.title=`${schedule?'예약 작업':roomName(state.room)} · pooka`;
  }
  function syncNav(){
    const shell=$('#shell');
    const drawer=compactNav.matches && shell.classList.contains('nav-open');
    const open=compactNav.matches?drawer:!shell.classList.contains('nav-collapsed');
    $('#backdrop').hidden=!drawer;
    $('#workspace').inert=drawer;
    $('#sidebar').inert=!open;
    $('.mobile-menu').setAttribute('aria-expanded',String(open));
    $('.mobile-menu').setAttribute('aria-label',open?'탐색 닫기':'탐색 열기');
  }
  function navClose(){ $('#shell').classList.remove('nav-open');syncNav(); }
  function rememberChat(){
    const area=$('.thread-scroll');
    if(area) chatScroll.set(state.room,area.scrollTop);
  }
  function showSchedules(restore=true) {
    navClose();closeInspector(false);rememberChat();state.view='runs';navigation();window.pookaRuns.render(restore);
  }
  function showRoom(id,result) {
    navClose();
    if(!state.rooms.some(room=>room.id===id)) return;
    closeInspector(false);
    if(state.view==='runs') window.pookaRuns.remember(); else rememberChat();
    state.view='chat';state.room=id;
    if(result && !historyFor(id).some(m=>m.resultId===result.id)) historyFor(id).push({type:'result',resultId:result.id,scheduleId:result.scheduleId,title:result.title,text:result.text});
    renderChat();
    if(result) requestAnimationFrame(()=> {
      const row=[...main.querySelectorAll('[data-result]')].find(el=>el.dataset.result===String(result.id));
      row?.scrollIntoView({block:'center'});row?.focus({preventScroll:true});
    });
  }
  function reply(content,time='오전 9:42',attrs='') {return `<article class="agent-reply" ${attrs}><div class="reply-head">${brand(true)}<b>pooka</b><time>${escape(time)}</time></div><div class="reply-body">${content}</div></article>`;}
  function reviewCard(){
    return `<div class="review-card"><div class="review-meta"><span class="sheet-icon">${icon('sheet',21)}</span><div><span class="review-label">납품현황.xlsx</span><span class="review-sub">납품 일정 · C12</span></div><span class="wait-state ${state.approved?'done':''}">${state.approved?'✓ 확정됨':'승인 대기'}</span></div>
      <div class="review-values"><div><span>기존 납품일</span><strong>11월 27일</strong></div>${icon('arrow',17)}<div><span>${state.approved?'확정 납품일':'변경 납품일'}</span><strong>12월 2일</strong></div></div>
      <div class="review-foot"><span class="source">${icon('paperclip',14)} 납기 변경 안내.hwpx</span><button class="primary" data-action="document">${state.approved?'확정본 보기':'변경안 검토'} ${icon('chevron',13)}</button></div></div>`;
  }
  function seedChat() {
    return `<div class="user-msg"><div class="attachments"><button class="attachment" data-action="source">${icon('file',13)} 납기 변경 안내.hwpx</button><button class="attachment" data-action="document">${icon('sheet',13)} 납품현황.xlsx</button></div>공지에서 바뀐 납품일을 찾아 현황표에 반영해 줘.</div>`+
      reply(`<p>납품일이 <strong>11월 27일에서 12월 2일</strong>로 변경됐어요.<br>공지와 현황표를 대조해 한 셀의 변경안을 준비했습니다.</p>${reviewCard()}<button class="sub-action" data-action="proposal">${icon('calendar',15)} 이 작업 예약</button>`);
  }
  function renderMessage(m) {
    if(m.type==='user') return `<div class="user-msg">${escape(m.text)}</div>`;
    if(m.type==='schedule') return reply(`<p><strong>${escape(m.title)}</strong> 예약을 등록했어요.</p><p>${escape(m.time)} · 이 방에 결과</p><button data-action="open-run" data-id="${escape(m.id)}" class="secondary result-link">${icon('calendar',15)} 예약 보기</button>`,'방금');
    if(m.type==='result') return reply(`<p><strong>${escape(m.title)}</strong></p><p>${escape(m.text)}</p>${m.scheduleId?`<button class="sub-action" data-action="open-run" data-id="${escape(m.scheduleId)}" data-record="${escape(m.resultId)}">${icon('arrow-left',15)} 회차로 돌아가기</button>`:''}`,'예약 결과',`tabindex="-1" data-result="${escape(m.resultId)}"`);
    return reply(`<p>${escape(m.text)}</p>`,'방금');
  }
  function renderChat(scroll=false) {
    navigation();const id=state.room;const log=historyFor(id);
    const seeded=id==='supply';const hasContent=seeded||log.length;
    main.innerHTML=`<section class="chat-layout"><div class="thread-scroll"><div class="thread">
      ${hasContent?`<header class="thread-head"><h1>${escape(roomName(id))}</h1><p class="thread-date">2026년 11월 25일 수요일</p></header>`:`<div class="empty-chat">${brand()}<h1 class="empty-title">${id.startsWith('new-')?'무엇을 도와드릴까요?':escape(roomName(id))}</h1></div>`}
      <div aria-label="채팅 내용" role="log">${seeded?seedChat():''}${log.map(renderMessage).join('')}</div></div></div>
      <div class="composer-wrap"><form class="composer" id="composer"><label class="sr" for="prompt">메시지</label><textarea id="prompt" rows="1" maxlength="3000" placeholder="메시지를 입력하세요">${escape(drafts.get(id)||'')}</textarea><div class="composer-actions"><button type="button" class="bare compact" data-action="attach" aria-label="예시 자료 보기" title="예시 자료 보기">${icon('paperclip',14)}</button><span class="compose-summary">${state.preferred?`내 컴퓨터의 ${escape(state.preferred)} · 이번 입력만 · ${icon('shield',14)} 기기에서 먼저 가림`:'실행기 미설정'}</span><button type="button" class="text-link" data-action="settings">변경</button><span class="composer-gap"></span><button type="button" class="secondary preview-send" data-action="preview-send" ${drafts.get(id)?.trim()?'':'disabled'}>보낼 내용 보기</button><button class="primary decision send" type="submit" ${drafts.get(id)?.trim()?'':'disabled'}>이번만 전송</button></div></form></div></section>`;
    $('.thread-scroll').scrollTop=chatScroll.get(id)||0;
    fitPrompt($('#prompt'));
    if(scroll) requestAnimationFrame(()=>{const area=$('.thread-scroll');if(area) area.scrollTop=area.scrollHeight;});
  }
  function refresh(){
    if(state.view!=='chat'){navigation();return;}
    const action=inspectorOpener?.dataset.action;
    const matching=()=>[...main.querySelectorAll('[data-action]')].filter(el=>el.dataset.action===action);
    const position=matching().indexOf(inspectorOpener);
    rememberChat();renderChat();
    if(position>=0) inspectorOpener=matching()[position];
  }
  function fitPrompt(prompt){
    prompt.style.height='';
    if(prompt.scrollHeight>prompt.clientHeight) prompt.style.height=`${prompt.scrollHeight}px`;
  }
  window.ui={main,icon,escape,modal,inspect,close,toast,state,refresh,showRoom,showSchedules};
  function scheduleForm(opener,intent={}) {
    const manual='repeat' in intent;
    const p=intent.prompt||previousPrompt.get(state.room)||'';
    const options=[['daily','매일'],...Array.from('일월화수목금토').map((d,i)=>[String(i),`매주 ${d}요일`])];
    const repeat=manual?intent.repeat:'1',time=manual?intent.time:'09:00';
    modal('이 작업 예약',`<form id="schedule-form"><div class="policy-summary">${escape(roomName(state.room))}에 결과를 남깁니다. 시간대는 서울입니다.</div>${intent.unsupported?`<p>${escape(intent.unsupported)}</p>`:''}<label class="form-field">작업 내용<textarea name="task" rows="2" maxlength="300" required>${escape(p)}</textarea></label><div class="form-row"><label class="form-field">반복<select name="repeat" required><option value="">주기 선택</option>${options.map(([key,label])=>`<option value="${key}" ${key===repeat?'selected':''}>${label}</option>`).join('')}</select></label><label class="form-field">시간<input type="time" name="time" value="${escape(time)}" required></label></div><p class="policy-summary"><output id="next-sample"></output>이 PC에서 pooka가 실행 중일 때 확인합니다.</p><div class="dialog-actions"><button type="button" class="secondary" data-action="dialog-close">취소</button><button type="submit" class="primary">예약 확정</button></div></form>`,opener);
    const form = $('#schedule-form');
    function updateNext() {
      const frequency = form.elements.repeat;
      const clock = form.elements.time.value;
      const next = frequency.value && clock ? window.pookaRuns.nextLabel(frequency.selectedOptions[0].textContent+' '+clock) : '';
      $('#next-sample').textContent = next ? '다음 실행 '+next+' · ' : '';
    }
    form.addEventListener('input',updateNext);
    updateNext();
  }
  function source(opener){inspect('납기 변경 안내.hwpx',`<p class="policy-summary">추출한 내용 · 본문 첫 문단 · 합성 문서</p><div class="privacy-sample">납품 일정 변경 안내<br><br>조립 부품의 납품일을 11월 27일에서 12월 2일로 변경합니다.</div>`,opener);}
  function files(opener){inspect('대화 자료',`<button class="file-entry" data-action="source">${icon('file')}<span>납기 변경 안내.hwpx<small>한글 공지 · 추출한 내용 보기</small></span></button><button class="file-entry" data-action="document">${icon('sheet')}<span>납품현황.xlsx<small>Excel 현황표 · ${state.approved?'v2 확정본':'변경안 검토'}</small></span></button>`,opener);}
  function sendPreview(opener,text) {
    if(!state.preferred){modal('사용 가능한 실행기가 없습니다',`<p>설정에서 사용할 CLI를 켜 주세요. 입력한 메시지는 이 방에 남습니다.</p><div class="dialog-actions"><button class="primary" data-action="settings">설정 열기</button></div>`,opener);return;}
    const masked=text.replace(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi,'[PII:EMAIL]').replace(/(?:01[016789]|02|0\d{2})[- ]?\d{3,4}[- ]?\d{4}/g,'[PII:TEL]');
    const highlighted=escape(masked).replace(/\[PII:(?:EMAIL|TEL)\]/g,t=>`<mark>${t}</mark>`);
    modal('보낼 내용 확인',`<p class="policy-summary">${escape(state.preferred)} · 이번 입력만</p><div class="privacy-sample">${highlighted}</div><p class="policy-summary">이 목업은 전화번호·이메일 가림을 예시로 보여줍니다. 실행은 기기 안에서 재현합니다.</p><div class="dialog-actions"><button class="secondary" data-action="dialog-close">취소</button><button class="primary" data-action="confirm-send">이번만 전송</button></div>`,opener);
  }
  function scheduleIntent(text) {
    const previous=previousPrompt.get(state.room)||'';
    const repeatLast=/^(이대로|그대로|이 작업을?|방금 한 일을?)\s*매(?:주|일)/.test(text);
    const shorthand=repeatLast && /(?:시(?:에|마다)?|\d:\d\d)\s*[.!]?$/u.test(text);
    const intent=window.PookaScheduleIntent.interpret(shorthand?text+' 예약해 줘':text,previous);
    if(intent.kind==='draft' && repeatLast) {
      const remaining=intent.prompt.replace(/\s+/g,' ').trim();
      if(/^(이대로|그대로|이 작업을?|방금 한 일을?)(?:\s*(?:알려|확인해|실행해|반복해)\s*(?:줘|주세요))?[.!]?$/.test(remaining)) intent.prompt=previous;
    }
    return intent;
  }
  function sendNow() {
    const text=(drafts.get(state.room)||'').trim();if(!text||!state.preferred) return;
    if(state.room.startsWith('new-')&&!historyFor(state.room).length) state.rooms.find(r=>r.id===state.room).name=text.slice(0,20);
    const log=historyFor(state.room);log.push({type:'user',text},{type:'reply',text:`${state.preferred}에 보낼 내용을 확인했습니다. 이 목업에서는 예시 응답을 표시합니다.`});
    previousPrompt.set(state.room,text);drafts.delete(state.room);close();renderChat(true);$('#prompt').focus();
  }
  function submitChat() {
    const text=($('#prompt')?.value||'').trim();if(!text) return;
    const intent=scheduleIntent(text);
    if(intent.kind==='draft') {scheduleForm($('.send'),intent);$('#schedule-form').dataset.fromComposer='true';return;}
    // The destination and scope are already on the composer's action line, so 이번만 전송 sends directly.
    if(!state.preferred){sendPreview($('.send'),text);return;}
    sendNow();
  }
  document.addEventListener('input',e=>{
    if(e.target.id==='prompt'){drafts.set(state.room,e.target.value);document.querySelectorAll('.send,.preview-send').forEach(b=>b.disabled=!e.target.value.trim());fitPrompt(e.target);}
    if(e.target.id==='room-query') renderRooms();
  });
  document.addEventListener('submit',e=>{
    if(e.target.id==='composer'){e.preventDefault();submitChat();}
    if(e.target.id==='schedule-form'){
      e.preventDefault();const data=new FormData(e.target);const task=String(data.get('task')).trim();
      if(!task){e.target.elements.task.focus();return;}
      const rep=e.target.elements.repeat.selectedOptions[0].textContent;
      const time=`${rep} ${data.get('time')}`;
      const id=window.pookaRuns.add({title:task,prompt:task,room:state.room,time});
      const text=drafts.get(state.room)?.trim();
      if(text && e.target.dataset.fromComposer==='true'){historyFor(state.room).push({type:'user',text});drafts.delete(state.room);}
      historyFor(state.room).push({type:'schedule',title:task,time,id});close();renderChat(true);toast('예약을 등록했습니다.');
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.target.id==='prompt' && e.key==='Enter' && !e.shiftKey && !e.isComposing && e.keyCode!==229){e.preventDefault();submitChat();}
    if(e.key==='Escape'&&!dialog.open){
      if($('#shell').classList.contains('nav-open')){navClose();$('.mobile-menu').focus();}
      else if(!inspector.hidden) closeInspector();
    }
    if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&!dialog.open&&state.view==='chat'){
      e.preventDefault();
      $('#shell').classList.remove('nav-collapsed');
      if(compactNav.matches) $('#shell').classList.add('nav-open');
      syncNav();
      $('#room-search').hidden=false;$('#room-search-toggle').setAttribute('aria-expanded','true');$('#room-query').focus();
    }
  });
  document.addEventListener('click',e=>{
    const el=e.target.closest('[data-action]');if(!el) return;const a=el.dataset.action;
    if(a.startsWith('run-')) {window.pookaRuns.click(a,el);return;}
    if(a.startsWith('ctl-')) {window.pookaControls.click(a,el);return;}
    switch(a){
      case 'nav-toggle':
        if(compactNav.matches){$('#shell').classList.add('nav-open');syncNav();$('.nav-close').focus();}
        else {$('#shell').classList.toggle('nav-collapsed');syncNav();}
        break;
      case 'nav-close':navClose();$('.mobile-menu').focus();break;
      case 'room-search':{
        const show=$('#room-search').hidden;
        $('#room-search').hidden=!show;el.setAttribute('aria-expanded',String(show));renderRooms();
        if(show) $('#room-query').focus();break;
      }
      case 'new-room':{const id=`new-${state.rooms.length}`;state.rooms.unshift({id,name:'새 대화'});showRoom(id);$('#prompt').focus();break;}
      case 'room':showRoom(el.dataset.id); $('#prompt').focus();break;
      case 'chat':if(state.view!=='chat'){showRoom(state.room);main.focus();}break;
      case 'schedules':if(state.view!=='runs'){showSchedules();main.focus();}break;
      case 'theme':{
        const dark=document.documentElement.dataset.theme!=='dark';
        document.documentElement.dataset.theme=dark?'dark':'light';
        const label=dark?'라이트 모드로 전환':'다크 모드로 전환';
        el.title=label;el.setAttribute('aria-label',label);el.innerHTML=icon(dark?'sun':'moon');break;
      }
      case 'dialog-close':close();break;
      case 'inspector-close':closeInspector();break;
      case 'settings':navClose();window.pookaControls.openSettings(compactNav.matches?$('.mobile-menu'):el);break;
      case 'document':window.pookaControls.openDocument(el);break;
      case 'source':source(el);break;
      case 'files':if(inspector.hidden) files(el);else closeInspector();break;
      case 'attach':if(state.room==='supply') files(el);else modal('예시 자료',`<p>합성 공지와 Excel 현황표가 있는 대화에서 검토할 수 있습니다.</p><div class="dialog-actions"><button class="primary" data-action="open-sample">납품 일정 검토 열기</button></div>`,el);break;
      case 'open-sample':close();showRoom('supply');break;
      case 'proposal':scheduleForm(el);break;
      case 'open-run':window.pookaRuns.open(el.dataset.id,el.dataset.record);break;
      case 'confirm-send':sendNow();break;
      case 'preview-send':{const text=(drafts.get(state.room)||'').trim();if(text) sendPreview(el,text);break;}
    }
  });
  compactNav.addEventListener('change',()=>{
    const focused=document.activeElement;
    const fromSidebar=$('#sidebar').contains(focused);
    navClose();if(fromSidebar&&($('#sidebar').inert||focused.matches('.nav-close'))) $('.mobile-menu').focus();
  });
  compactInspector.addEventListener('change',()=>{
    const fromMain=main.contains(document.activeElement);
    syncInspector();if(main.inert&&fromMain) inspector.querySelector('button').focus();
  });
  document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
  $('[data-brand]').innerHTML=brand();
  syncNav();
  showRoom('supply');
})();
