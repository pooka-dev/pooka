(() => {
  'use strict';

  const roomNames = { supply: '납품 일정 검토', bid: '입찰 공고 확인', weekly: '주간 업무 정리' };
  const states = {
    done: ['완료', '완료'], unchanged: ['변경 없음', '완료'], auth: ['로그인 필요', '확인 필요'],
    failed: ['실패', '확인 필요'], active: ['진행 중', '진행 중'], waiting: ['첫 실행 전', '대기'],
    cancelled: ['취소됨', '대기']
  };
  const definitions = [
    ['delivery', '납품 공지 확인', 'supply', '매일 09:00', 'done', '09:01', '납품일이 11월 27일에서 12월 2일로 변경되었습니다.'],
    ['portal', '신규 입찰 공고 수집', 'bid', '평일 09:00', 'auth', '09:03', '거래처 포털의 로그인 세션이 만료되었습니다.'],
    ['quote', '견적 변경 확인', 'supply', '매일 15:00', 'failed', '어제 15:01', '페이지에서 등록한 견적 표를 찾을 수 없습니다.'],
    ['weekly-summary', '이번 주 공지 요약', 'weekly', '매주 수요일 09:30', 'active', '09:30', '기기에서 변경된 공지를 요약하고 있습니다.'],
    ['weekly-check', '마감 일정 비교', 'weekly', '평일 08:30', 'unchanged', '08:30', '이전 확인 이후 바뀐 일정이 없습니다.']
  ];
  const runTimes = { delivery: '내일 09:00', portal: '내일 09:00', quote: '오늘 15:00',
    'weekly-summary': '12월 2일 09:30', 'weekly-check': '내일 08:30' };
  const taskList = definitions.map(([id, title, room, time, status, at, summary]) => ({
    id, title, room, time, next: runTimes[id], enabled: true, localDiff: true,
    capture: id === 'delivery', prompt: title, history: [{
      id: id + '-1', status, at, summary, shot: id === 'delivery',
      usage: status === 'active' ? null : 'none'
    }]
  }));
  const timers = new Map();
  let filter = '전체';
  let roomScope = '';
  let listScroll = 0;
  let lastRow = '';
  let rememberedDetail;
  let newTaskNumber = 0;

  const app = () => window.ui;
  const escape = (value) => app().escape(String(value ?? ''));
  const latest = (task) => task.history[0];
  const find = (id) => taskList.find(task => task.id === id);
  const icon = (name, size = 16) => app().icon(name, size);
  function rooms() {
    return Object.fromEntries([
      ...Object.entries(roomNames),
      ...(app().state?.rooms || []).map(room => [room.id, room.name])
    ]);
  }
  const roomName = id => rooms()[id] || id;
  function control(action, label, extra = '', kind = '') {
    return `<button type="button" class="run-btn ${kind}" data-action="run-${action}" ${extra}>${label}</button>`;
  }
  function statusTag(status) {
    return `<span class="run-status run-status-${status}"><i aria-hidden="true"></i>${states[status][0]}</span>`;
  }
  function drawList(moveFocus = false) {
    const main = app().main;
    const filters = ['전체', '확인 필요', '진행 중', '완료'];
    const matches = (task, name) => name === '전체' || states[latest(task).status][1] === name;
    const scoped = taskList.filter(task => !roomScope || task.room === roomScope);
    const rank = task => ['auth','failed'].includes(latest(task).status) ? 0 : task.enabled && ['active','waiting'].includes(latest(task).status) ? 1 : 2;
    const filtered = scoped.filter(task => matches(task, filter)).sort((a,b)=>rank(a)-rank(b));
    main.innerHTML = `<section class="runs" data-run-list>
      <div class="run-heading"><div><span class="run-date">${escape(roomScope?roomName(roomScope):'모든 방')}</span><h1>예약 작업</h1></div>
        ${control('new', icon('plus') + '새 예약', '', 'run-primary')}</div>
      <div class="run-filters" aria-label="예약 상태 필터">${filters.map(name => `
        <button type="button" data-action="run-filter" data-value="${name}" aria-pressed="${name === filter}">${name}
        <span>${scoped.filter(task => matches(task, name)).length}</span></button>`).join('')}</div>
      <div class="run-table">
        <div class="run-table-head" aria-hidden="true"><span>작업 · 채팅방</span><span>최근 실행</span><span>다음 실행</span><span></span></div>
        ${filtered.map(task => {
          const run = latest(task);
          return `<button class="run-row" type="button" data-action="run-open" data-id="${escape(task.id)}">
            <span class="run-name"><strong>${escape(task.title)}</strong><small>${escape(roomName(task.room))}</small></span>
            <span class="run-row-state">${statusTag(run.status)}<small>${escape(run.at)}</small></span>
            <span class="run-next">${escape(task.enabled ? task.next : '일시정지')}</span>
            <span class="run-arrow" aria-hidden="true">›</span></button>`;
        }).join('') || '<p class="run-empty">이 상태에 해당하는 예약이 없습니다.</p>'}
      </div></section>`;
    main.scrollTop = listScroll;
    if (moveFocus) {
      const target = Array.from(main.querySelectorAll('[data-action="run-open"]')).find(row => row.dataset.id === lastRow);
      (target || main.querySelector('[aria-pressed="true"]'))?.focus({ preventScroll: true });
    }
    const seeded = find('weekly-summary');
    if (latest(seeded).status === 'active') scheduleFinish(seeded, 15000);
  }
  function render(restore = false) {
    if(restore && rememberedDetail){
      const {task,run,scroll,openSections}=rememberedDetail;
      drawDetail(task,run);
      app().main.scrollTop=scroll;
      for(const item of app().main.querySelectorAll('details')) item.open=openSections.includes(item.dataset.section);
      return;
    }
    drawList();
  }
  function remember() {
    const main=app().main;
    const detail=main.querySelector('[data-run-detail]');
    if(detail){
      const task=find(detail.dataset.runDetail);
      const run=task?.history.find(item=>item.id===detail.dataset.runRecord);
      rememberedDetail=run?{task,run,scroll:main.scrollTop,openSections:[...detail.querySelectorAll('details[open]')].map(item=>item.dataset.section)}:undefined;
    }else {rememberedDetail=undefined;listScroll=main.scrollTop;}
  }
  // All sample conversations and runs take place on Wednesday, November 25 at 09:42 in Seoul.
  function nextLabel(time) {
    const match = /^(매일|매주\s*([일월화수목금토])요일)\s+([01]?\d|2[0-3]):([0-5]\d)$/.exec(time);
    if (!match) return '예정 시각 확인 필요';
    const [, , weekday, hour, minute] = match;
    const gap = weekday ? ('일월화수목금토'.indexOf(weekday) - 3 + 7) % 7 : 0;
    const days = gap || (Number(hour) * 60 + Number(minute) <= 582 ? (weekday ? 7 : 1) : 0);
    const date = new Date(Date.UTC(2026, 10, 25 + days));
    return (date.getUTCMonth() + 1) + '월 ' + date.getUTCDate() + '일 ' + hour.padStart(2,'0') + ':' + minute;
  }
  function add({ title, prompt, room, time }) {
    const id = 'local-' + (++newTaskNumber);
    const roomId = room || 'supply';
    const name = String(title || prompt || '새 예약').trim();
    taskList.unshift({
      id, title: name, room: roomId, prompt: prompt || name, time: time || '매일 09:00',
      next: nextLabel(time || '매일 09:00'), enabled: true, localDiff: true, capture: false,
      history: [{ id: id + '-0', status: 'waiting', at: '—', summary: '첫 실행을 기다리고 있습니다.', usage: 'none' }]
    });
    filter = '전체';
    return id;
  }
  function open(id, recordId) {
    const task = find(id);
    if (!task) return;
    if (!app().main.querySelector('.runs')) app().showSchedules(false);
    if (app().main.querySelector('[data-run-list]')) listScroll = app().main.scrollTop;
    lastRow = id;
    drawDetail(task, task.history.find(record => record.id === recordId) || latest(task), true);
  }
  function snapshot() {
    return `<figure class="run-shot"><div class="run-shot-bar"><span aria-hidden="true">● ● ●</span> partners.example / 공지사항</div>
      <div class="run-shot-doc"><small>협력사 공지</small><strong>납품 일정 변경 안내</strong>
        <div><span>납품일</span>12월 2일</div><div><span>담당자</span><b class="run-redacted" aria-label="가린 이름"></b></div></div>
      <figcaption>공지 영역 · 개인정보 가림 · 예시 화면</figcaption></figure>`;
  }
  function steps(run) {
    if (run.status === 'waiting') return '<p>첫 실행이 시작되면 단계가 표시됩니다.</p>';
    const items = ['작업 시작'];
    if (run.status === 'auth') items.push('포털 접속', '사용자 로그인 대기');
    else if (run.status === 'failed') items.push('포털 접속', '견적 표 읽기 실패');
    else if (run.status === 'cancelled') items.push('사용자가 실행 취소');
    else if (run.status === 'active') items.push(run.stage || '자료 확인 중');
    else items.push('자료 읽기', run.status === 'unchanged' ? '변경 없음 확인' : '변경분 확인', '결과 저장');
    return '<ol class="run-steps">' + items.map(step => `<li>${escape(step)}</li>`).join('') + '</ol>' +
      (run.shot ? snapshot() : '<p class="run-note">이 회차에 보관한 화면이 없습니다.</p>');
  }
  function usage(run) {
    if (run.usage === 'none') return '모델 호출 0회';
    if (run.usage && typeof run.usage === 'object') {
      return `기기 모델 보고값 · 입력 ${run.usage.input}토큰 · 출력 ${run.usage.output}토큰`;
    }
    return run.status === 'active' ? '실행 중 · 완료 후 확인' : '사용량 미제공';
  }
  function drawDetail(task, run = latest(task), focus = false) {
    const main = app().main;
    const current = run === latest(task);
    const active = run.status === 'active';
    if (active) scheduleFinish(task, 15000);
    const ref = `data-id="${escape(task.id)}" data-run="${escape(run.id)}"`;
    const preserved = !focus ? Array.from(main.querySelectorAll('details[open]')).map(item => item.dataset.section) : [];
    const wasFocused = !focus && main.contains(document.activeElement) ? document.activeElement.dataset.action : '';
    const isOpen = (section) => preserved.includes(section) ? 'open' : '';
    let primary;
    if (!current) primary = '';
    else if (active) primary = control('stop', '이번 실행 취소', ref);
    else if (run.status === 'auth') primary = control('auth', '로그인 후 재개', ref, 'run-primary') + control('stop', '이번 실행 취소', ref);
    else if (run.status === 'failed') primary = control('retry', '다시 실행', ref, 'run-primary');
    else primary = control('now', '지금 실행', ref);
    const hasResult = ['done','unchanged'].includes(run.status);
    main.innerHTML = `<section class="runs run-detail" data-run-detail="${escape(task.id)}" data-run-record="${escape(run.id)}">
      <button class="run-back" type="button" data-action="run-back">← 예약 목록</button>
      <div class="run-heading"><div><span class="run-date">${escape(roomName(task.room))}</span>
        <h1 tabindex="-1">${escape(task.title)}</h1></div>${statusTag(run.status)}</div>
      <div class="run-summary"><div><span class="run-kicker">${current ? '최근 회차' : '이전 회차'}</span>
        <p role="status">${escape(run.stage || run.summary)}</p></div>
        <div class="run-actions">${hasResult ? control('chat','채팅에서 열기 ' + icon('arrow-right'),ref,'run-primary') : ''}${primary}</div></div>
      <dl class="run-meta"><div><dt>실행 시각</dt><dd>${escape(run.at)}</dd></div>
        <div><dt>다음 실행</dt><dd>${escape(task.enabled ? task.next : '일시정지')}</dd></div></dl>
      <details class="run-fold" data-section="steps" ${isOpen('steps')}><summary>실행 과정</summary>${steps(run)}</details>
      <details class="run-fold" data-section="usage" ${isOpen('usage')}><summary>토큰 사용량</summary><p>${escape(usage(run))}</p></details>
      <details class="run-fold" data-section="settings" ${isOpen('settings')}><summary>작업 설정</summary>
        <p>${escape(task.prompt)}</p><p>${escape(task.time)} · 서울</p><div class="run-actions">
        ${control('edit','주기·최적화 변경',ref)}${control('pause',task.enabled ? '예약 일시정지' : '예약 다시 켜기',ref)}</div></details>
      ${task.history.length > 1 ? `<details class="run-fold" data-section="history" ${isOpen('history')}><summary>회차 기록 (${task.history.length})</summary>
        ${task.history.map((item,i) => control('history', escape(item.at) + ' · ' + states[item.status][0] + (i ? '' : ' · 최근'),
          `data-id="${escape(task.id)}" data-run="${escape(item.id)}"`,'run-history')).join('')}</details>` : ''}
      </section>`;
    if (focus) { main.scrollTop = 0; main.querySelector('h1')?.focus({ preventScroll: true }); }
    else if (wasFocused) main.querySelector(`[data-action="${wasFocused}"]`)?.focus({ preventScroll: true });
  }
  function refresh(task, record) {
    const main = app().main;
    const detail = main.querySelector('[data-run-detail]');
    if (detail?.dataset.runDetail === task.id && detail.dataset.runRecord === record.id) drawDetail(task, record);
    else if (main.querySelector('[data-run-list]')) {
      const activeFilter = main.contains(document.activeElement) ? document.activeElement.dataset.value : '';
      const activeRow = main.contains(document.activeElement) ? document.activeElement.dataset.id : '';
      listScroll = main.scrollTop;
      drawList();
      Array.from(main.querySelectorAll('button')).find(el => activeFilter ? el.dataset.value === activeFilter : activeRow && el.dataset.id === activeRow)?.focus({ preventScroll: true });
    }
  }
  function clearTimers(task) {
    (timers.get(task.id) || []).forEach(clearTimeout);
    timers.delete(task.id);
  }
  function scheduleFinish(task, delay) {
    if (timers.has(task.id)) return;
    const run = latest(task);
    const stage = setTimeout(() => {
      if (run.status !== 'active') return;
      run.stage = '확인한 결과를 정리하고 있습니다.';
      refresh(task, run);
    }, delay / 2);
    const finish = setTimeout(() => {
      clearTimers(task);
      if (run.status !== 'active') return;
      delete run.stage;
      run.status = task.localDiff && task.id !== 'weekly-summary' ? 'unchanged' : 'done';
      run.summary = run.status === 'unchanged' ? '확인을 마쳤습니다. 새로 바뀐 내용이 없습니다.' : '공지 요약을 마쳤습니다.';
      run.shot = task.capture && task.id === 'delivery';
      run.usage = run.status === 'unchanged' ? 'none' : (task.id === 'weekly-summary' ? {input: 312, output: 68} : null);
      refresh(task, run);
    }, delay);
    timers.set(task.id, [stage, finish]);
  }
  function start(task, resume = false) {
    if (latest(task).status === 'active') return;
    const run = resume ? latest(task) : {id: task.id + '-' + (task.history.length + 1), at: '방금'};
    if (!resume) task.history.unshift(run);
    Object.assign(run, {status:'active', summary:'등록한 자료를 확인하고 있습니다.', usage:null, shot:false});
    scheduleFinish(task, 4200);
    drawDetail(task);
  }
  function stop(task) {
    clearTimers(task);
    const run = latest(task);
    delete run.stage;
    Object.assign(run, {status:'cancelled', summary:'사용자가 이번 실행을 취소했습니다.', usage:null});
    drawDetail(task);
  }
  function formCreate(el) {
    const defaultRoom=roomScope||app().state.room;
    app().modal('새 예약', `<form class="run-form" data-run-form="create">
      <label>예약시간<input name="time" required value="매일 09:00" maxlength="60"></label>
      <label>프롬프트<textarea name="prompt" rows="3" required maxlength="300" placeholder="어떤 일을 반복할까요?"></textarea></label>
      <label>결과를 받을 방<select name="room">${Object.entries(rooms()).map(([id,name])=>`<option value="${escape(id)}" ${id===defaultRoom?'selected':''}>${escape(name)}</option>`).join('')}</select></label>
      <div class="run-form-footer"><button type="submit" class="run-btn run-primary">예약 확정</button></div></form>`, el);
    document.querySelector('[data-run-form="create"]').addEventListener('submit', event => {
      event.preventDefault();
      const fields = event.currentTarget.elements;
      if (!fields.prompt.value.trim() || !fields.time.value.trim()) return;
      const id = add({prompt:fields.prompt.value.trim(), room:fields.room.value, time:fields.time.value.trim()});
      if(roomScope && roomScope!==fields.room.value){roomScope=fields.room.value;app().refresh();}
      app().close();
      open(id);
    });
  }
  function formEdit(task, el) {
    app().modal('주기·최적화 변경', `<form class="run-form" data-run-form="edit">
      <label>예약시간<input name="time" value="${escape(task.time)}" required maxlength="60"></label>
      <label class="run-check"><input type="checkbox" name="diff" ${task.localDiff ? 'checked' : ''}>변경된 자료만 처리</label>
      <label class="run-check"><input type="checkbox" name="capture" ${task.capture ? 'checked' : ''}>가림 처리된 행동 화면 보관</label>
      <p class="run-note">다음 회차부터 적용합니다. 로그인 화면은 보관하지 않습니다.</p>
      <div class="run-form-footer"><button type="submit" class="run-btn run-primary">저장</button></div></form>`, el);
    document.querySelector('[data-run-form="edit"]').addEventListener('submit', event => {
      event.preventDefault();
      const fields = event.currentTarget.elements;
      if (!fields.time.value.trim()) return;
      if (task.time !== fields.time.value.trim()) task.next = nextLabel(fields.time.value.trim());
      task.time = fields.time.value.trim();
      task.localDiff = fields.diff.checked;
      task.capture = fields.capture.checked;
      app().close(); drawDetail(task);
      app().toast('다음 회차에 적용합니다.');
    });
  }
  function click(action, el) {
    const task = find(el.dataset.id);
    switch (action) {
      case 'run-room-scope':
        roomScope=el.dataset.id;filter='전체';listScroll=0;rememberedDetail=undefined;
        app().showSchedules(false);app().main.focus(); break;
      case 'run-filter':
        filter = el.dataset.value; listScroll = 0; render();
        app().main.querySelector('[aria-pressed="true"]').focus({preventScroll:true}); break;
      case 'run-open': open(task.id); break;
      case 'run-back': drawList(true); break;
      case 'run-new': formCreate(el); break;
      case 'run-now': case 'run-retry': if (task) start(task); break;
      case 'run-stop': if (task) stop(task); break;
      case 'run-edit': formEdit(task, el); break;
      case 'run-history': drawDetail(task, task.history.find(item => item.id === el.dataset.run), true); break;
      case 'run-chat': {
        const record = task.history.find(item => item.id === el.dataset.run);
        app().showRoom(task.room, {id:record.id, scheduleId:task.id, title:task.title, text:record.summary});
        break;
      }
      case 'run-auth':
        app().modal('포털 로그인', `<div class="run-form"><p>ego-lite에서 로그인을 마치면 같은 회차를 이어갑니다. 목업에서는 아래 버튼으로 완료 상태를 재현합니다.</p><div class="run-form-footer">${control('resume','로그인 완료 · 재개',`data-id="${task.id}" data-run="${escape(el.dataset.run)}"`,'run-primary')}</div></div>`, el); break;
      case 'run-resume':
        if (latest(task).status === 'auth' && latest(task).id === el.dataset.run) { app().close(); start(task, true); }
        break;
      case 'run-pause':
        if (task.enabled && ['active', 'auth'].includes(latest(task).status)) {
          app().modal('진행 중인 예약 일시정지', `<div class="run-form"><p>이번 실행을 취소하고 다음 예약을 멈춥니다.</p>${control('pause-confirm','이번 실행 취소 및 일시정지',`data-id="${task.id}"`,'run-primary')}</div>`, el);
        } else { task.enabled = !task.enabled; drawDetail(task); }
        break;
      case 'run-pause-confirm': app().close(); task.enabled = false; stop(task); break;
    }
  }
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || document.querySelector('.nav-open, dialog[open], [aria-modal="true"]:not([hidden])')) return;
    if (app()?.main.querySelector('[data-run-detail]')) { event.preventDefault(); drawList(true); }
  });
  window.pookaRuns = { render, remember, open, add, click, nextLabel, scope:()=>roomScope };
})();
