(function(){
  "use strict";
  var state = {
    sessions: [], selectedId: null, session: null, chunks: [], jobs: [], artifacts: [],
    health: null, upload: null, fileAction: "create", playingChunkId: null,
    live: null, liveTarget: "create",
    tab: "scenes", queryResult: null, refreshing: false,
    workspaces: [], workspaceId: "default", initializedWorkspaces: new Set(),
    createdIds: new Set(), hiddenCompletedIds: new Set()
  };
  var $ = function(id){ return document.getElementById(id); };
  var esc = function(value){ return String(value == null ? "" : value).replace(/[&<>"']/g,function(char){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]; }); };
  var stamp = function(ms){
    var seconds = Math.max(0,Math.floor((Number(ms)||0)/1000));
    var h = Math.floor(seconds/3600), m = Math.floor(seconds%3600/60), s = seconds%60;
    return (h ? String(h).padStart(2,"0")+":" : "") + String(m).padStart(2,"0")+":"+String(s).padStart(2,"0");
  };
  var date = function(iso){
    if(!iso) return "";
    try { return new Intl.DateTimeFormat("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date(iso)); }
    catch(_) { return ""; }
  };
  var api = async function(path, options){
    var response = await fetch(path, options);
    var body = await response.json().catch(function(){return {};});
    if(!response.ok) throw new Error(body.detail || "请求失败（HTTP "+response.status+"）");
    return body;
  };
  var toastTimer;
  function toast(message, error){
    var node = $("toast");
    node.textContent = message; node.className = "toast show"+(error?" error":"");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function(){ node.className = "toast"; }, 4300);
  }
  function modelLabel(){
    return state.health && state.health.model_configured ? (state.health.display_model || "Kairos v2") : "模型未配置";
  }
  function sessionStatus(session){
    if(!session || !session.media_committed_until_ms) return {text:"待上传",kind:"working"};
    if(session.searchable_until_ms >= session.media_committed_until_ms) return {text:"可检索",kind:"ready"};
    if(state.health && !state.health.model_configured) return {text:"待配置",kind:"blocked"};
    return {text:"分析中",kind:"working"};
  }
  function isFullyAnalyzed(session){
    return session.media_committed_until_ms > 0 &&
      session.searchable_until_ms >= session.media_committed_until_ms;
  }
  async function loadHealth(){
    try{
      state.health = await api("/healthz");
      $("connectionDot").className = "status-dot connected";
      $("connectionLabel").textContent = "服务已连接";
      $("connectionDetail").textContent = modelLabel();
      $("modelSettingsButton").textContent = modelLabel()+" · 设置";
    }catch(error){
      $("connectionDot").className = "status-dot error";
      $("connectionLabel").textContent = "连接失败";
      $("connectionDetail").textContent = error.message;
    }
  }
  function currentWorkspace(){
    return state.workspaces.find(function(item){return item.id===state.workspaceId;});
  }
  async function loadWorkspaces(){
    var result = await api("/v1/workspaces");
    state.workspaces = result.workspaces || [];
    if(!currentWorkspace()) state.workspaceId = "default";
    var select = $("workspaceSelect");
    select.replaceChildren();
    state.workspaces.forEach(function(item){
      var option = document.createElement("option");
      option.value = item.id; option.textContent = item.name;
      select.appendChild(option);
    });
    select.value = state.workspaceId;
    $("workspaceName").textContent = currentWorkspace() ? currentWorkspace().name : "Workspace";
  }
  async function loadLibrary(){
    var wid = state.workspaceId;
    var result = await api("/v1/sessions?limit=100&workspace_id="+encodeURIComponent(wid));
    if(wid !== state.workspaceId) return;
    var allSessions = result.sessions || [];
    if(!state.initializedWorkspaces.has(wid)){
      allSessions.forEach(function(session){
        if(isFullyAnalyzed(session) && !state.createdIds.has(session.id)) state.hiddenCompletedIds.add(session.id);
      });
      state.initializedWorkspaces.add(wid);
    }
    allSessions.forEach(function(session){
      if(!isFullyAnalyzed(session)) state.hiddenCompletedIds.delete(session.id);
    });
    state.sessions = allSessions.filter(function(session){
      return state.createdIds.has(session.id) || !state.hiddenCompletedIds.has(session.id);
    });
    renderSidebar(); renderLibrary();
  }
  function renderSidebar(){
    var node = $("sidebarSessions");
    if(!state.sessions.length){ updateMarkup(node, '<div class="sidebar-empty">暂无 Session</div>'); return; }
    updateMarkup(node, state.sessions.map(function(session){
      var status = sessionStatus(session);
      return '<button class="sidebar-session'+(session.id===state.selectedId?' selected':'')+'" data-id="'+esc(session.id)+'" type="button"><span class="session-glyph">▣</span><span class="copy"><strong>'+esc(session.title)+'</strong><small>'+esc(status.text)+' · '+stamp(session.media_committed_until_ms)+'</small></span></button>';
    }).join(""));
  }
  function renderLibrary(){
    var filter = $("librarySearch").value.trim().toLowerCase();
    var sessions = state.sessions.filter(function(s){ return s.title.toLowerCase().includes(filter); });
    $("sessionCount").textContent = state.sessions.length;
    updateMarkup($("sessionGrid"), sessions.length ? sessions.map(function(session){
      var status = sessionStatus(session), thumb = session.cover_chunk_id ?
        '<img loading="lazy" alt="" src="/v1/chunks/'+encodeURIComponent(session.cover_chunk_id)+'/thumbnail?at_ms=0">' : '';
      return '<button type="button" class="session-card" data-id="'+esc(session.id)+'"><div class="card-visual'+(thumb?'':' no-image')+'">'+thumb+'<span class="card-badge '+status.kind+'">'+esc(status.text)+'</span></div><div class="card-content"><div class="card-title">'+esc(session.title)+'</div><div class="card-meta"><span>'+esc(date(session.created_at))+'</span><span>·</span><span>'+stamp(session.media_committed_until_ms)+'</span></div><div class="card-footer"><span>'+Number(session.chunk_count||0)+' 个媒体片段</span><strong>'+Math.round(session.media_committed_until_ms ? session.searchable_until_ms / session.media_committed_until_ms * 100 : 0)+'% 已索引</strong></div></div></button>';
    }).join("") : '<div class="empty-library"><strong>'+ (filter?'没有匹配的 Session':'当前视图暂无 Session') +'</strong>'+ (filter?'换一个标题试试。':'拖入一段视频，就会从这里开始。') +'</div>');
  }
  function setSidebar(open){
    $("librarySidebar").hidden = !open;
    document.querySelector(".app-shell").classList.toggle("sidebar-closed", !open);
    $("sidebarToggle").setAttribute("aria-expanded", String(open));
  }
  function setView(id){
    state.queryResult = null;
    $("queryInput").value = "";
    $("queryButton").disabled = false;
    $("queryButton").textContent = "↑";
    setSidebar(!id && !window.matchMedia("(max-width: 720px)").matches);
    state.selectedId = id;
    $("libraryView").hidden = !!id;
    $("detailView").hidden = !id;

    $("breadcrumbCurrent").textContent = id ? "" : "媒体资料库";
    renderSidebar();
    if(id) window.history.replaceState(null,"","#session="+encodeURIComponent(id));
    else window.history.replaceState(null,"",location.pathname);
  }
  async function openSession(id){
    state.playingChunkId = null;
    state.live = null;
    setView(id);
    await loadSession();
  }
  async function loadSession(){
    var id = state.selectedId;
    if(!id || state.refreshing === id) return;
    state.refreshing = id;
    try{
      var base = "/v1/sessions/"+encodeURIComponent(id);
      var items = await Promise.all([
        api(base), api(base+"/chunks"), api(base+"/jobs"),
        api(base+"/artifacts?limit=2000"), api(base+"/live")
      ]);
      if(id !== state.selectedId) return;
      state.session = items[0]; state.chunks = items[1].chunks||[];
      state.jobs = items[2].jobs||[]; state.artifacts = items[3].artifacts||[];
      state.live = items[4];
      renderDetail();
    }catch(error){ toast(error.message,true); }
    finally{ if(state.refreshing === id) state.refreshing = false; }
  }
  function renderDetail(){
    var session = state.session; if(!session) return;
    $("breadcrumbCurrent").textContent = session.title;
    $("detailShortId").textContent = session.id.slice(0,8).toUpperCase();
    $("detailTitle").textContent = session.title;
    var liveActive = state.live && ["starting","running","stopping"].includes(state.live.state);
    $("detailState").textContent = liveActive ? "采集中" : session.status === "open" ? "可追加" : "已封存";
    $("detailState").className = "state-pill"+(session.status==="sealed"?" sealed":"");
    $("detailCreated").textContent = date(session.created_at);
    $("detailDuration").textContent = stamp(session.media_committed_until_ms)+" 媒体时长";
    $("appendButton").disabled = session.status !== "open" || !!state.upload || liveActive;
    $("appendLiveButton").disabled = session.status !== "open" || !!state.upload || liveActive;
    $("detailDrop").hidden = session.status !== "open" || liveActive;
    $("artifactCount").textContent = state.artifacts.length;
    renderLive(); renderPlayer(); renderTimeline(); renderEvidence(); renderJobs(); renderInspector();
  }
  function renderLive(){
    var live=state.live, bar=$("liveSourceBar");
    bar.hidden=!live || live.state==="idle";
    if(bar.hidden)return;
    var names={starting:"正在连接直播源",running:"正在采集直播源",stopping:"正在停止采集",stopped:"采集已停止",failed:"直播源连接失败"};
    bar.classList.toggle("failed",live.state==="failed");
    $("liveSourceState").textContent=names[live.state]||"直播源";
    $("liveSourceDetail").textContent=(live.error || live.source_url || "")+" · 已写入 "+(live.chunks_committed||0)+" 个片段";
    $("stopLiveButton").hidden=!["starting","running","stopping"].includes(live.state);
    $("stopLiveButton").disabled=live.state==="stopping";
  }
  function renderPlayer(){
    var chunk = state.chunks.find(function(c){return c.id===state.playingChunkId;}) || state.chunks[0];
    if(!chunk){
      state.playingChunkId = null;
      $("playerStage").innerHTML = '<div class="player-empty"><span>▶</span><strong>等待视频内容</strong><small>上传后即可在这里预览原片</small></div>';
      $("playerTime").textContent = "00:00 / 00:00";
      $("playerChunk").textContent = "原始媒体";
      $("playerContext").textContent = "";
      return;
    }
    if(!$("sourceMedia") || $("sourceMedia").dataset.chunkId !== chunk.id){
      state.playingChunkId = chunk.id;
      var stage = $("playerStage");
      stage.replaceChildren();
      var media = document.createElement(chunk.media_type==="image"?"img":"video");
      media.id = "sourceMedia";
      media.dataset.chunkId = chunk.id;
      $("playerTime").textContent = stamp(chunk.start_ms)+" / "+stamp(state.session.media_committed_until_ms);
      media.src = chunk.media_url;
      if(chunk.media_type==="video"){
        media.controls = true; media.preload = "metadata";
        media.addEventListener("timeupdate",function(){
          $("playerTime").textContent = stamp(chunk.start_ms + media.currentTime*1000)+" / "+stamp(state.session.media_committed_until_ms);
          updatePlayhead(chunk.start_ms + media.currentTime*1000);
        });
        media.addEventListener("ended",function(){
          var index = state.chunks.findIndex(function(item){return item.id===chunk.id;});
          if(index>=0 && state.chunks[index+1]) jumpTo(state.chunks[index+1].start_ms, true);
        });
      } else media.alt = "视频帧 "+stamp(chunk.start_ms);
      stage.appendChild(media);
    }
    $("playerContext").textContent = "片段 "+(chunk.sequence+1)+" / "+state.chunks.length;
    $("playerChunk").textContent = chunk.original_name;
    if(chunk.media_type==="image") $("playerTime").textContent = stamp(chunk.start_ms)+" / "+stamp(state.session.media_committed_until_ms);
  }
  function jumpTo(ms, autoplay, chunkId){
    var chunk = state.chunks.find(function(item){
      return chunkId ? item.id === chunkId : item.start_ms <= ms && ms < item.end_ms;
    });
    if(!chunk) return;
    if(state.playingChunkId !== chunk.id) { state.playingChunkId = chunk.id; renderPlayer(); }
    var media = $("sourceMedia");
    if(media && chunk.media_type==="video"){
      var seek = Math.max(0,(ms-chunk.start_ms)/1000);
      var apply = function(){ media.currentTime = Math.min(seek,Math.max(0,(media.duration||seek)-0.08)); if(autoplay) media.play().catch(function(){}); };
      if(media.readyState >= 1) apply();
      else media.addEventListener("loadedmetadata",apply,{once:true});
    }
    $("playerTime").textContent = stamp(ms)+" / "+stamp(state.session.media_committed_until_ms);
    updatePlayhead(ms);
    $("playerStage").scrollIntoView({block:"nearest"});
  }
  function updatePlayhead(ms){
    var line = $("timelinePlayhead");
    if(line && state.session.media_committed_until_ms){
      line.style.left = Math.max(0,Math.min(100,ms/state.session.media_committed_until_ms*100))+"%";
    }
  }
  function renderTimeline(){
    var total = state.session.media_committed_until_ms;
    $("timelineEnd").textContent = stamp(total);
    var ruler = $("timelineRuler"); ruler.replaceChildren();
    if(total){
      var ticks = total < 120000 ? 4 : 5;
      for(var i=1;i<ticks;i++){
        var tick = document.createElement("span");
        tick.style.left = (i/ticks*100)+"%";
        tick.textContent = stamp(total*i/ticks);
        ruler.appendChild(tick);
      }
    }
    const segments = total ? state.jobs.map(job => {
      const label = stamp(job.start_ms) + "–" + stamp(job.end_ms) + " · " + job.state;
      return '<button type="button" class="timeline-segment '+esc(job.state)+'" data-ms="'+Number(job.start_ms)+
        '" title="'+esc(label)+'" aria-label="'+esc(label)+'" style="left:'+100*job.start_ms/total+
        '%;width:'+100*(job.end_ms-job.start_ms)/total+'%"></button>';
    }) : [];
    const edges = total ? state.chunks.slice(1).map(chunk =>
      '<span class="timeline-chunk" style="left:'+100*chunk.start_ms/total+'%"></span>') : [];
    updateMarkup($("timelineTrack"), total ? segments.join("") + edges.join("") +
      '<span id="timelinePlayhead" class="timeline-playhead"></span>' : "");
    var current=state.chunks.find(function(c){return c.id===state.playingChunkId;});
    var media=$("sourceMedia");
    updatePlayhead(current ? current.start_ms+(media&&media.tagName==="VIDEO"?media.currentTime*1000:0):0);
  }
  // Polling should not replace a focused card or reset the user's scroll position.
  const previousMarkup = new WeakMap();
  function updateMarkup(node, html){
    if(previousMarkup.get(node) === html) return;
    node.innerHTML = html;
    previousMarkup.set(node, html);
  }

  function evidenceRecords(){
    const records = state.artifacts.map(item => ({...item, cited: false}));
    const byId = new Map(records.map(record => [record.id, record]));
    const citations = (state.queryResult?.evidence || []).map(evidence => {
      const existing = byId.get(evidence.artifact_id);
      if(existing && existing.chunk_id === evidence.chunk_id &&
         existing.start_ms === evidence.start_ms && existing.end_ms === evidence.end_ms){
        existing.cited = true;
        return existing;
      }
      const record = {...evidence, kind: "reference", cited: true};
      records.push(record);
      return record;
    });
    records.sort((left, right) => left.start_ms - right.start_ms || left.end_ms - right.end_ms);
    return {records, citations};
  }

  function recordLabel(record){
    if(record.kind === "annotation") return "人工标注";
    return record.kind === "scene" ? "场景" : "参考片段";
  }
  function recordCard(record){
    const payload = record.payload || {};
    const tags = ["people", "objects", "actions", "on_screen_text"]
      .flatMap(key => Array.isArray(payload[key]) ? payload[key] : []).slice(0, 4);
    const title = payload.summary || record.text || '查看原片';
    const range = stamp(record.start_ms) + "–" + stamp(record.end_ms);
    const chunk = encodeURIComponent(record.chunk_id);
    return '<button type="button" class="scene-card'+(record.cited ? ' cited' : '')+
      '" data-ms="'+Number(record.start_ms)+'" data-chunk="'+esc(record.chunk_id)+'">'+
      '<img loading="lazy" alt="" src="/v1/chunks/'+chunk+'/thumbnail?at_ms='+Number(record.start_ms)+'">'+
      '<span class="scene-copy"><span class="scene-time">'+recordLabel(record)+(record.cited ? ' · 引用' : '')+' · '+range+'</span>'+
      '<span class="scene-summary">'+esc(title)+'</span>'+
      (tags.length ? '<span class="scene-tags">'+esc(tags.join(" · "))+'</span>' : '')+'</span></button>';
  }
  function renderEvidence(){
    const {records, citations} = evidenceRecords();
    const total = state.session?.media_committed_until_ms || 0;
    const ranges = total ? records.map(record => {
      const label = recordLabel(record) + " " + stamp(record.start_ms) + "–" + stamp(record.end_ms);
      return '<button type="button" class="evidence-range'+(record.cited ? ' cited' : '')+
        '" data-chunk="'+esc(record.chunk_id)+'" data-ms="'+Number(record.start_ms)+
        '" title="'+label+'" aria-label="'+label+'" style="left:'+100*record.start_ms/total+
        '%;width:'+100*(record.end_ms-record.start_ms)/total+'%"></button>';
    }) : [];
    updateMarkup($("evidenceTrack"), ranges.join(""));
    const blocked = state.jobs.some(job => job.state === "blocked");
    const processing = state.jobs.some(job => ["queued", "processing"].includes(job.state));
    const empty = blocked ? "分析等待模型配置，可先添加人工标注。" :
      processing ? "正在分析，完成的场景将在这里显示。" : total ? "暂无场景或标注。" : "上传后可在这里查看场景与标注。";
    updateMarkup($("sceneList"), records.length ? records.map(recordCard).join("") :
      '<div class="scene-empty">'+empty+'</div>');

    const result = state.queryResult;
    $("chatEmpty").hidden = !!result;
    const reply = result ? '<div class="query-question">'+esc(result.question)+'</div>'+
      '<div class="query-answer">'+esc(result.answer || result.error || "正在读取时间证据…")+'</div>'+
      '<div class="query-evidence">'+citations.map(recordCard).join("")+'</div>' : "";
    updateMarkup($("queryResult"), reply);
  }
  function renderJobs(){
    var names={queued:"排队中",processing:"分析中",done:"已完成",failed:"失败",blocked:"待配置"};
    $("jobList").innerHTML=state.jobs.length ? state.jobs.map(function(job){
      return '<div class="job-row"><time>'+stamp(job.start_ms)+'–'+stamp(job.end_ms)+'</time><span class="job-message">'+esc(job.error||("第 "+(job.attempts||0)+" 次运行"))+'</span><span class="job-state '+esc(job.state)+'">'+(names[job.state]||esc(job.state))+'</span></div>';
    }).join("") : '<div class="scene-empty">暂无处理任务</div>';
  }
  function renderInspector(){
    var session=state.session, total=session.media_committed_until_ms;
    var done=state.jobs.filter(function(j){return j.state==="done";}).length;
    var active=state.jobs.filter(function(j){return j.state==="queued"||j.state==="processing";}).length;
    var failed=state.jobs.filter(function(j){return j.state==="failed"||j.state==="blocked";}).length;
    var percent=total?Math.round(session.searchable_until_ms/total*100):0;
    $("inspectorState").textContent = active ? "分析中" : failed ? "待处理" : total ? "已完成" : "待上传";
    $("mediaWatermark").textContent=stamp(total);
    $("searchWatermark").textContent=stamp(session.searchable_until_ms);
    $("indexProgressFill").style.width=percent+"%";
    $("indexProgressText").textContent=total ? percent+"% 时间线可检索 · "+state.jobs.length+" 个分析窗口" : "尚未上传媒体";
    $("jobStats").innerHTML='<span><strong>'+done+'</strong>完成</span><span><strong>'+active+'</strong>进行中</span><span><strong>'+failed+'</strong>待处理</span>';
    $("retryButton").hidden=!failed || !state.health || !state.health.model_configured;
    $("sourceDetails").innerHTML='<div class="source-row"><span>分析模型</span><strong>'+esc(modelLabel())+'</strong></div><div class="source-row"><span>媒体片段</span><strong>'+state.chunks.length+'</strong></div><div class="source-row"><span>结构化记录</span><strong>'+state.artifacts.length+'</strong></div><div class="source-row"><span>Session ID</span><strong title="'+esc(session.id)+'">'+esc(session.id.slice(0,12))+'…</strong></div>';
  }
  function showUpload(progress,label){
    $("uploadProgress").hidden=false;
    $("uploadProgressLabel").textContent=label;
    $("uploadProgressPercent").textContent=progress+"%";
    $("uploadProgressFill").style.width=progress+"%";
  }
  function uploadRequest(url,file,expectedStart){
    return new Promise(function(resolve,reject){
      var xhr=new XMLHttpRequest();
      xhr.open("POST",url+(expectedStart == null ? "" : "?expected_start_ms="+expectedStart));
      xhr.responseType="json";
      xhr.setRequestHeader("Idempotency-Key",window.crypto && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()));
      xhr.upload.onprogress=function(event){
        if(event.lengthComputable) showUpload(Math.round(event.loaded/event.total*100),"上传原始媒体 · "+file.name);
      };
      xhr.onload=function(){
        var result=xhr.response;
        if(xhr.status>=200 && xhr.status<300) resolve(result);
        else reject(new Error(result && result.detail || "上传失败（HTTP "+xhr.status+"）"));
      };
      xhr.onerror=function(){reject(new Error("网络连接中断，上传失败"));};
      var data=new FormData(); data.append("file",file,file.name);
      xhr.send(data);
    });
  }
  async function uploadFile(file,action){
    if(!file || state.upload) return;
    if(action==="append" && state.live && ["starting","running","stopping"].includes(state.live.state)){
      toast("先停止直播采集，再手动追加文件",true);return;
    }
    var allowed=/\.(mp4|mov|mkv|webm|ts|m4v)$/i;
    if(!allowed.test(file.name)){toast("请选择 MP4、MOV、MKV、WebM、TS 或 M4V 视频",true);return;}
    state.upload={name:file.name};
    var sid, expected=0;
    try{
      if(action==="append" && state.session && state.session.status==="open"){
        sid=state.session.id; expected=null;
      }else{
        var title=file.name.replace(/\.[^.]+$/,"");
        var created=await api("/v1/sessions",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:title,workspace_id:state.workspaceId})});
        sid=created.id; state.createdIds.add(sid); state.session=created; state.chunks=[]; state.jobs=[]; state.artifacts=[]; state.live=null;
        await loadLibrary(); setView(sid); renderDetail();
      }
      showUpload(0,"准备上传 · "+file.name);
      await uploadRequest("/v1/sessions/"+encodeURIComponent(sid)+"/media",file,expected);
      showUpload(100,"上传完成，正在建立分析任务");
      await loadSession(); await loadLibrary();
      toast("视频已加入 Session，分析状态会持续更新");
      setTimeout(function(){$("uploadProgress").hidden=true;},1500);
    }catch(error){
      toast(error.message,true);
      $("uploadProgress").hidden=true;
      if(sid) {await loadSession(); await loadLibrary();}
    }finally{
      state.upload=null;
      $("fileInput").value="";
      if(state.session) renderDetail();
    }
  }
  function chooseFile(action){
    if(action==="append" && state.live && ["starting","running","stopping"].includes(state.live.state)){
      toast("先停止直播采集，再手动追加文件",true);return;
    }
    state.fileAction=action;
    $("fileInput").click();
  }
  function openLiveDialog(target){
    state.liveTarget=target;
    $("liveTitleField").hidden=target==="append";
    $("liveTitleInput").required=target==="create";
    $("liveDialogTitle").textContent=target==="append"?"接入到当前 Session":"创建直播 Session";
    $("liveDialog").showModal();
    (target==="append"?$("liveUrlInput"):$("liveTitleInput")).focus();
  }
  async function startLive(event){
    event.preventDefault();
    var url=$("liveUrlInput").value.trim(), parsed;
    try{parsed=new URL(url);}catch(_){toast("请输入有效的视频源地址",true);return;}
    if(!["rtsp:","rtmp:","http:","https:"].includes(parsed.protocol)){
      toast("仅支持 RTSP、RTMP、HTTP 或 HTTPS 地址",true);return;
    }
    var sid=state.liveTarget==="append"?state.selectedId:null;
    $("startLiveButton").disabled=true;
    try{
      if(!sid){
        var created=await api("/v1/sessions",{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify({title:$("liveTitleInput").value.trim(),workspace_id:state.workspaceId})});
        sid=created.id;state.createdIds.add(sid);
      }
      await api("/v1/sessions/"+encodeURIComponent(sid)+"/live",{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url:url})
      });
      $("liveDialog").close();$("liveUrlInput").value="";$("liveTitleInput").value="";
      await loadLibrary();
      if(state.selectedId!==sid)await openSession(sid);
      else await loadSession();
      toast("已开始采集，片段会持续进入 Session");
    }catch(error){toast(error.message,true);if(sid)await loadLibrary();}
    finally{$("startLiveButton").disabled=false;}
  }
  async function stopLive(){
    if(!state.selectedId)return;
    $("stopLiveButton").disabled=true;
    try{
      state.live=await api("/v1/sessions/"+encodeURIComponent(state.selectedId)+"/live/stop",{method:"POST"});
      renderDetail();
    }catch(error){toast(error.message,true);$("stopLiveButton").disabled=false;}
  }
  async function retry(){
    if(!state.selectedId)return;
    try{
      var result=await api("/v1/sessions/"+encodeURIComponent(state.selectedId)+"/index/retry",{method:"POST"});
      toast("已重新排队 "+result.queued+" 个任务");
      await loadSession();
    }catch(error){toast(error.message,true);}
  }
  function setTab(tab){
    state.tab=tab;
    $("sceneList").hidden=tab!=="scenes";$("jobList").hidden=tab!=="jobs";
    $("sceneTab").classList.toggle("selected",tab==="scenes");$("jobsTab").classList.toggle("selected",tab==="jobs");
    $("sceneTab").setAttribute("aria-pressed",tab==="scenes"?"true":"false");
    $("jobsTab").setAttribute("aria-pressed",tab==="jobs"?"true":"false");
  }
  async function runQuery(event){
    event.preventDefault();
    if(!state.selectedId || !state.chunks.length){toast("请先上传视频",true);return;}
    var question=$("queryInput").value.trim();if(!question)return;
    const sid = state.selectedId;
    const pending = {question};
    state.queryResult = pending;
    $("queryButton").disabled = true;
    $("queryButton").textContent = "…";
    renderEvidence();
    let result;
    try{
      result = await api("/v1/query", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({session_id:sid, question})});
    }catch(error){ result = {question, error:error.message}; }
    if(state.selectedId !== sid || state.queryResult !== pending) return;
    state.queryResult = result;
    $("queryButton").disabled = false;
    $("queryButton").textContent = "↑";
    renderEvidence();
  }
  async function switchWorkspace(id){
    if(!state.workspaces.some(function(item){return item.id===id;})) return;
    state.workspaceId=id;
    try{localStorage.setItem("clothoSDB.workspaceId",id);}catch(_){}
    $("workspaceSelect").value=id;
    $("workspaceName").textContent=currentWorkspace().name;
    state.sessions=[];state.session=null;state.chunks=[];state.jobs=[];state.artifacts=[];state.queryResult=null;state.live=null;
    setView(null);
    await loadLibrary();
  }
  async function createWorkspace(event){
    event.preventDefault();
    var name=$("workspaceInput").value.trim();
    if(!name) return;
    try{
      var item=await api("/v1/workspaces",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name:name})});
      await loadWorkspaces();
      await switchWorkspace(item.id);
      $("workspaceDialog").close();
      $("workspaceInput").value="";
      toast("已创建 Workspace："+item.name);
    }catch(error){toast(error.message,true);}
  }
  async function openModelSettings(){
    try{
      var settings=await api("/v1/model-settings");
      $("modelProvider").value=settings.provider;
      $("qwenModel").value=settings.qwen_model;
      $("qwenBaseUrl").value=settings.qwen_base_url;
      $("kairosUrl").value=settings.kairos_url;
      $("qwenApiKey").value="";$("kairosApiKey").value="";
      $("clearQwenKey").checked=false;$("clearKairosKey").checked=false;
      $("qwenKeyState").textContent=settings.qwen_key_configured?"密钥已保存 · 模型待验证":"未配置密钥";
      $("kairosKeyState").textContent=settings.kairos_key_configured?"密钥已配置":"未配置密钥";
      $("modelSettingsDialog").showModal();
    }catch(error){toast(error.message,true);}
  }
  async function saveModelSettings(event){
    event.preventDefault();
    var body={
      provider:$("modelProvider").value,
      qwen_model:$("qwenModel").value.trim(),
      qwen_base_url:$("qwenBaseUrl").value.trim(),
      kairos_url:$("kairosUrl").value.trim(),
      clear_qwen_key:$("clearQwenKey").checked,
      clear_kairos_key:$("clearKairosKey").checked
    };
    if($("qwenApiKey").value.trim()) body.qwen_api_key=$("qwenApiKey").value.trim();
    if($("kairosApiKey").value.trim()) body.kairos_api_key=$("kairosApiKey").value.trim();
    $("saveModelButton").disabled=true;
    try{
      await api("/v1/model-settings",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
      $("modelSettingsDialog").close();
      await loadHealth();
      if(state.selectedId) await loadSession();
      renderLibrary();
      toast("模型配置已保存；首次分析请求会检查模型是否支持图片。已有待配置任务可在 Session 中重试。");
    }catch(error){toast(error.message,true);}
    finally{$("saveModelButton").disabled=false;}
  }
  function bind(){
    $("workspaceSelect").addEventListener("change",function(){switchWorkspace(this.value).catch(function(error){toast(error.message,true);});});
    $("newWorkspaceButton").addEventListener("click",function(){$("workspaceDialog").showModal();$("workspaceInput").focus();});
    $("workspaceForm").addEventListener("submit",createWorkspace);
    $("modelSettingsButton").addEventListener("click",openModelSettings);
    $("mcpButton").addEventListener("click",function(){$("mcpDialog").showModal();});
    $("modelSettingsForm").addEventListener("submit",saveModelSettings);
    document.querySelectorAll("[data-close]").forEach(function(button){button.addEventListener("click",function(){$(this.dataset.close).close();});});
    $("brandHome").addEventListener("click",function(){setView(null);});
    $("brandHome").addEventListener("keydown",function(e){if(e.key==="Enter")setView(null);});
    $("libraryNav").addEventListener("click",function(){setView(null);});
    $("breadcrumbRoot").addEventListener("click",function(){setView(null);});
    $("sidebarNew").addEventListener("click",function(){chooseFile("create");});
    $("newSessionButton").addEventListener("click",function(){chooseFile("create");});
    $("newLiveButton").addEventListener("click",function(){openLiveDialog("create");});
    $("appendButton").addEventListener("click",function(){chooseFile("append");});
    $("appendLiveButton").addEventListener("click",function(){openLiveDialog("append");});
    $("liveForm").addEventListener("submit",startLive);
    $("stopLiveButton").addEventListener("click",stopLive);
    $("libraryDrop").addEventListener("click",function(){chooseFile("create");});
    $("libraryDrop").addEventListener("keydown",function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();chooseFile("create");}});
    $("fileInput").addEventListener("change",function(){uploadFile(this.files[0],state.fileAction);});
    $("sidebarSessions").addEventListener("click",function(e){var card=e.target.closest("[data-id]");if(card)openSession(card.dataset.id);});
    $("sessionGrid").addEventListener("click",function(e){var card=e.target.closest("[data-id]");if(card)openSession(card.dataset.id);});
    $("librarySearch").addEventListener("input",renderLibrary);
    for(const id of ["sceneList", "queryResult", "evidenceTrack", "timelineTrack"]){
      $(id).addEventListener("click", function(event){
        const button = event.target.closest("button[data-ms]");
        if(button) jumpTo(Number(button.dataset.ms), false, button.dataset.chunk);
      });
    }
    $("sidebarToggle").addEventListener("click", () => setSidebar($("librarySidebar").hidden));
    $("sceneTab").addEventListener("click",function(){setTab("scenes");});
    $("jobsTab").addEventListener("click",function(){setTab("jobs");});
    $("retryButton").addEventListener("click",retry);
    $("queryForm").addEventListener("submit",runQuery);
    document.addEventListener("dragover",function(e){
      if($("workspaceDialog").open || $("modelSettingsDialog").open || $("mcpDialog").open || $("liveDialog").open){e.preventDefault();return;}
      if(Array.from(e.dataTransfer.types||[]).includes("Files")){
        e.preventDefault();
        if(state.selectedId && state.session && state.session.status==="open" && !(state.live && ["starting","running","stopping"].includes(state.live.state))) $("detailDrop").classList.add("active");
        else $("libraryDrop").classList.add("dragover");
      }
    });
    document.addEventListener("dragleave",function(e){
      if(!e.relatedTarget){$("detailDrop").classList.remove("active");$("libraryDrop").classList.remove("dragover");}
    });
    document.addEventListener("drop",function(e){
      e.preventDefault();
      if($("workspaceDialog").open || $("modelSettingsDialog").open || $("mcpDialog").open || $("liveDialog").open) return;
      $("detailDrop").classList.remove("active");$("libraryDrop").classList.remove("dragover");
      var file=Array.from(e.dataTransfer.files||[]).find(function(item){return item.type.startsWith("video/")||/\.(mp4|mov|mkv|webm|ts|m4v)$/i.test(item.name);});
      if(file) uploadFile(file,state.selectedId && state.session && state.session.status==="open"?"append":"create");
    });
  }
  async function init(){
    bind();
    await loadHealth();
    try{
      try{state.workspaceId=localStorage.getItem("clothoSDB.workspaceId")||"default";}catch(_){}
      await loadWorkspaces();
      await loadLibrary();
      var id=new URLSearchParams(location.hash.slice(1)).get("session");
      if(id) await openSession(id);
      else setView(null);
    }catch(error){toast(error.message,true);}
    setInterval(async function(){
      if(state.upload) return;
      try{
        if(state.selectedId) await loadSession();
        await loadLibrary();
      }catch(_){}
    },2500);
  }
  init();
})();
