/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
*/
'use strict';

window.createCollectionPanel = function({state, $, number, routeLink, routeName, action, metric, nativePassed, openJob, routeDuration, escapeHtml, title}) {
  const batchSelection = new Set();
  function renderCollections() {
    const storage = state.storage;
    if (!storage) return;
    $('disk').innerHTML = '<strong>' + number(storage.free/2**30,0) + ' GiB free</strong><progress max="' + storage.total + '" value="' + (storage.total-storage.free) + '"></progress><span>' + escapeHtml(storage.path) + '</span>';
    const jobs=state.jobs.filter(j=>j.kind==='collect');
    const ready=state.routes.filter(r=>r.state==='approved' && nativePassed(r) && !openJob('validate',r.id) &&
      !jobs.some(j=>j.arguments.route_id===r.id && j.status!=='cancelled')).sort((a,b)=>a.approval.approved_utc.localeCompare(b.approval.approved_utc));
    for (const id of batchSelection) if (!ready.some(r=>r.id===id)) batchSelection.delete(id);
    const choices=ready.map(r=>'<div><input type="checkbox" data-batch="'+escapeHtml(r.id)+'" aria-label="Select '+escapeHtml(routeName(r))+'" '+(batchSelection.has(r.id)?'checked':'')+'>'+routeLink(r)+'<span>'+escapeHtml(title(r.environment))+' · '+number(routeDuration(r),0)+' s · '+number(metric(r,'distance_m'),1)+' m</span><code>'+escapeHtml(r.id)+'</code></div>').join('');
    $('batch-routes').innerHTML=choices || '<p>No approved routes waiting. Use Review to approve a validated route.</p>';
    const selected=ready.filter(r=>batchSelection.has(r.id));
    const poses=selected.reduce((n,r)=>n+(r.metrics.sample_count || Math.round(r.config.duration_seconds*r.config.fps)),0);
    const estimate=poses*73/600;
    $('batch-estimate').textContent=selected.length+' of '+ready.length+' selected · '+poses.toLocaleString()+' poses · ~'+number(estimate,1)+' GiB estimated from Sewer';
    const reserve=state.reserve || 0;
    $('batch-estimate').textContent+=' · '+reserve+' GiB reserve';
    $('batch-start').disabled=!state.workerOnline || estimate+reserve>storage.free/2**30 || !selected.length || state.pendingRequests.has('/api/batches');
    $('batch-all').disabled=!ready.length;
    $('batch-all').checked=selected.length>0 && selected.length===ready.length;
    $('batch-all').indeterminate=selected.length>0 && selected.length<ready.length;
    $('batch-all').onchange=()=>{batchSelection.clear();if($('batch-all').checked) ready.forEach(r=>batchSelection.add(r.id));renderCollections();};
    $('batch-start').onclick=async ()=>{
      if (!selected.length || state.pendingRequests.has('/api/batches')) return;
      $('batch-start').disabled=true;
      const started=await action('/api/batches',{route_ids:selected.map(r=>r.id)},'Collection batch started');
      if (started) batchSelection.clear();
      renderCollections();
    };
    const policy=state.ledger;
    $('batch-policy').textContent=policy ? 'Ledger '+policy.database+' · Settings '+policy.config+' · Repeated paths have at least '+number(policy.overlap_fraction*100,0)+'% mutual overlap within '+policy.distance_m+' m in 3D, including reverse travel.' : '';
    $('datasets').innerHTML=jobs.map(job=>{
      const route=state.routes.find(r=>r.id===job.arguments.route_id);
      const seq=(job.progress?.managed || job.result?.managed)?.sequences?.[0];
      const a=job.arguments;
      const progress=seq ? ' · '+(seq.committed_positions || 0)+' / '+seq.requested_positions+' positions' : '';
      const t=seq?.telemetry;
      const telemetry=t ? '<span>'+number(t.storage_bytes/2**30,2)+' GiB · '+number(t.recent_seconds_per_position,1)+' s/pose · checkpoint '+escapeHtml(t.updated_utc || 'pending')+'</span>' : '';
      const preview=job.status==='running' && seq?.committed_positions ? '<img width="240" alt="Latest left reference" src="/api/jobs/'+job.id+'/reference?n='+seq.committed_positions+'">' : '';
      const reorder=job.status==='queued' && !job.started_utc ? ['earlier','later','stop-remaining'].map(key=>'<button data-move="'+key+'" data-job="'+job.id+'">'+(key==='stop-remaining'?'Stop remaining batch':title(key))+'</button>').join('') : '';
      const link=job.status==='complete' && seq?.audit_passed ? '<a href="?view=sequences&sequence='+encodeURIComponent(job.id)+'">Explore sequence →</a>' : '';
      return '<div>'+(route?routeLink(route):escapeHtml(job.id))+'<span>'+escapeHtml(a.batch_id || '')+' · '+a.position+' / '+a.batch_size+' · '+title(job.status)+progress+'</span>'+link+reorder+telemetry+preview+'<code>'+escapeHtml(a.output)+'</code>'+(job.tmux_session?'<code>tmux · '+escapeHtml(job.tmux_session)+'</code>':'')+'</div>';
    }).join('') || '<p>No batches started. <a href="?view=sequences">Browse existing sequences →</a></p>';
  }


    $('datasets').onclick=e=>{
      const {job,move}=e.target.dataset;
      if (move) action('/api/jobs/'+job+'/'+move,{},move==='stop-remaining'?'Pending sequences cancelled':'Order updated');
    };
    $('batch-routes').onchange=event=>{
      const id=event.target.dataset.batch;
      if (id) { if (event.target.checked) batchSelection.add(id); else batchSelection.delete(id); renderCollections(); }
    };
  return renderCollections;
};
