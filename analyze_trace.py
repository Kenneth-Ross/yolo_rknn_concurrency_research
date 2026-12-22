#!/usr/bin/env python3
"""Summarize an instrumented live run and draw an aggregate latency flame graph and worker timeline."""
import argparse
import csv
import json
import statistics
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

p=argparse.ArgumentParser()
p.add_argument('trace', type=Path)
p.add_argument('--start',type=float,default=5.0,help='seconds after process start')
p.add_argument('--end',type=float,default=40.0)
p.add_argument('--output',type=Path,default=Path('perf'))
a=p.parse_args(); a.output.mkdir(parents=True,exist_ok=True)
with a.trace.open(newline='') as f:
    rows=[{k:(int(v) if k not in ('source_seq','detections') else v) for k,v in r.items()} for r in csv.DictReader(f)]
rows=[r for r in rows if a.start*1e9<=r['ordered_ns']<a.end*1e9]
if len(rows)<10: raise SystemExit('not enough trace samples in window')
for r in rows:
    if not r['received_ns']<=r['admitted_ns']<=r['started_ns']<=r['finished_ns']<=r['ordered_ns']<=r['published_ns']:
        raise SystemExit('invalid stage timestamp order')
    if r['copy_ns']+r['run_ns']+r['post_ns']>r['finished_ns']-r['started_ns']:
        raise SystemExit('native timings exceed worker interval')
if any(y['seq']!=x['seq']+1 for x,y in zip(rows,rows[1:])):
    raise SystemExit('nonconsecutive published sequence: trace rows missing or output out of order')
stages={
    'Receive / admission':lambda r:r['admitted_ns']-r['received_ns'],
    'Input queue':lambda r:r['started_ns']-r['admitted_ns'],
    'NPU input copy':lambda r:r['copy_ns'],
    'RKNN run':lambda r:r['run_ns'],
    'CPU postprocess':lambda r:r['post_ns'],
    'Worker overhead':lambda r:r['finished_ns']-r['started_ns']-r['copy_ns']-r['run_ns']-r['post_ns'],
    'Result / ordered wait':lambda r:r['ordered_ns']-r['finished_ns'],
    'Annotation + log calls':lambda r:r['published_ns']-r['ordered_ns'],
}
colors=['#9c9cb9','#8b97a2','#f5b45d','#ed6a5a','#b477bd','#d6d6b4','#5e9fbe','#70ad82']
def stats(vals):
    v=sorted(x/1e6 for x in vals)
    def q(p):return v[min(len(v)-1,round((len(v)-1)*p))]
    return {'mean_ms':statistics.mean(v),'p50_ms':q(.50),'p95_ms':q(.95),'p99_ms':q(.99),'max_ms':v[-1]}
stage_stats={name:stats([fn(r) for r in rows]) for name,fn in stages.items()}
first,last=rows[0],rows[-1]
span=(last['ordered_ns']-first['ordered_ns'])/1e9
workers={}
for i in sorted(set(r['worker'] for r in rows)):
    wr=[r for r in rows if r['worker']==i]
    # Conservative observed busy fraction: clip all fully observed jobs to the sample span.
    busy=sum(max(0,min(r['finished_ns'],last['ordered_ns'])-max(r['started_ns'],first['ordered_ns'])) for r in wr)
    workers[str(i)]={'frames':len(wr),'busy_fraction_observed':busy/(span*1e9), 'worker_ms':stats([r['finished_ns']-r['started_ns'] for r in wr])}
summary={'frames':len(rows),'first_ordered_s':first['ordered_ns']/1e9,'last_ordered_s':last['ordered_ns']/1e9,'window_span_s':span,'output_fps':(len(rows)-1)/span,'accepted_delta':last['accepted']-first['accepted'],'dropped_delta':last['dropped']-first['dropped'],'invalid_delta':last['invalid']-first['invalid'],'outstanding_mean':statistics.mean(r['outstanding'] for r in rows),'outstanding_max':max(r['outstanding'] for r in rows),'total':stats([r['published_ns']-r['received_ns'] for r in rows]),'stages':stage_stats,'workers':workers,'caveat':'Worker busy fractions count start-to-end detector work for jobs emitted within the selected window, clipped to its boundaries. They exclude send blocking and are not hardware NPU utilization. Counters are asynchronous snapshots. Publication time includes calls to SDK, not subscriber delivery.'}
(a.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
# An aggregated latency flame graph, not a sampled CPU stack profile.
fig,ax=plt.subplots(figsize=(15,3.5)); means=[stage_stats[k]['mean_ms'] for k in stages]; total=sum(means)
ax.barh(0,total,height=.5,color='#25455e');ax.text(total/2,0,f'Mean receipt → SDK log return: {total:.1f} ms',ha='center',va='center',color='white',fontsize=12)
left=0
for (name,_),val,col in zip(stages.items(),means,colors):
    ax.barh(1,val,left=left,height=.5,color=col,edgecolor='white',linewidth=1)
    if val/total>.065:ax.text(left+val/2,1,f'{val:.1f} ms',ha='center',va='center',fontsize=10)
    left+=val
ax.set_yticks([0,1],['Total','Stages']);ax.invert_yaxis();ax.set_xlabel('Mean elapsed time per frame (ms)');ax.set_title('Live P2 latency flame graph · measured wall-clock stages')
ax.legend(handles=[Patch(color=c,label=f'{k}: {v:.2f} ms') for k,v,c in zip(stages,means,colors)],ncol=4,loc='upper center',bbox_to_anchor=(.5,-.22),frameon=False,fontsize=9)
fig.tight_layout();fig.savefig(a.output/'latency-flamegraph.svg',bbox_inches='tight');fig.savefig(a.output/'latency-flamegraph.png',dpi=160,bbox_inches='tight');plt.close(fig)
# True concurrent worker intervals, cropped to an illustrative middle 400 ms.
center=(first['ordered_ns']+last['ordered_ns'])//2
start=center-200_000_000;end=center+200_000_000
sample=[r for r in rows if r['started_ns']<end and r['finished_ns']>start]
fig,ax=plt.subplots(figsize=(16,4.0))
for r in sample:
    # Native durations are measured; their positions are reconstructed backwards from FFI return.
    finish=r['finished_ns']; post_start=finish-r['post_ns']; run_start=post_start-r['run_ns']; copy_start=run_start-r['copy_ns']
    for x0,x1,color in [(r['started_ns'],copy_start,colors[5]),(copy_start,run_start,colors[2]),(run_start,post_start,colors[3]),(post_start,finish,colors[4])]:
        lo=max(start,x0);hi=min(end,x1)
        if hi>lo:ax.barh(r['worker'],(hi-lo)/1e6,left=(lo-start)/1e6,height=.65,color=color,edgecolor='none')
ax.set_yticks(sorted(int(k) for k in workers),[f'Worker {k}' for k in sorted(int(k) for k in workers)]);ax.invert_yaxis();ax.set_xlim(0,400);ax.set_xlabel('Time within selected 400 ms window (ms)');ax.set_title('Concurrent NPU worker timeline · stage positions reconstructed from measured durations')
ax.legend(handles=[Patch(color=colors[i],label=list(stages)[i]) for i in (2,3,4,5)],ncol=4,loc='upper center',bbox_to_anchor=(.5,-.2),frameon=False)
fig.tight_layout();fig.savefig(a.output/'worker-timeline.svg',bbox_inches='tight');fig.savefig(a.output/'worker-timeline.png',dpi=160,bbox_inches='tight');plt.close(fig)
