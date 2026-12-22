#!/usr/bin/env python3
"""Compare two timed trials on matched Zenoh replay sample identifiers."""
import argparse,csv,json,statistics
from pathlib import Path
from collections import Counter
p=argparse.ArgumentParser();p.add_argument('directory',type=Path);p.add_argument('--start-id',type=int,default=300);p.add_argument('--end-id',type=int,default=1500);p.add_argument('--unique-frames',type=int,default=300);a=p.parse_args()
def load(name):
 with (a.directory/(name+'.csv')).open(newline='') as f:
  rows=list(csv.DictReader(f))
 for r in rows:
  for k in ('seq','worker','received_ns','admitted_ns','started_ns','finished_ns','ordered_ns','published_ns','copy_ns','run_ns','post_ns','accepted','dropped','invalid','outstanding'):r[k]=int(r[k])
  r['source_seq']=int(r['source_seq']) if r['source_seq'] else None
  r['boxes']=[tuple(map(float,x.split(':'))) for x in r['detections'].split('|') if x]
 return [r for r in rows if r['source_seq'] is not None and a.start_id<=r['source_seq']<a.end_id]
def stats(v):
 v=sorted(x/1e6 for x in v)
 return {'mean_ms':statistics.mean(v),'p50_ms':v[round(.5*(len(v)-1))],'p95_ms':v[round(.95*(len(v)-1))],'p99_ms':v[round(.99*(len(v)-1))]}
def metrics(rows):
 assert len(rows)>10
 for x,y in zip(rows,rows[1:]):assert x['seq']+1==y['seq'] and x['source_seq']<y['source_seq'], 'missing trace rows or reordered source frames'
 f,l=rows[0],rows[-1];dt=(l['ordered_ns']-f['ordered_ns'])/1e9
 return {'published_results':len(rows),'source_id_start':f['source_seq'],'source_id_end':l['source_seq'],'duration_s':dt,'output_fps':(len(rows)-1)/dt,'admitted_delta':l['accepted']-f['accepted'],'drop_delta':l['dropped']-f['dropped'],'invalid_delta':l['invalid']-f['invalid'],'source_id_span':l['source_seq']-f['source_seq'],'latency':stats([r['published_ns']-r['received_ns'] for r in rows]),'queue_wait':stats([r['started_ns']-r['admitted_ns'] for r in rows]),'rknn_run':stats([r['run_ns'] for r in rows]),'postprocess':stats([r['post_ns'] for r in rows]),'reorder_wait':stats([r['ordered_ns']-r['finished_ns'] for r in rows]),'workers_busy_fraction':{str(w):sum(max(0,min(r['finished_ns'],l['ordered_ns'])-max(r['started_ns'],f['ordered_ns'])) for r in rows if r['worker']==w)/(dt*1e9) for w in range(3)}}
def small(b):return (b[4]-b[2])*(b[5]-b[3])<32*32
def iou(a,b):
 inter=max(0,min(a[4],b[4])-max(a[2],b[2]))*max(0,min(a[5],b[5])-max(a[3],b[3])); aa=(a[4]-a[2])*(a[5]-a[3]);ab=(b[4]-b[2])*(b[5]-b[3]);return inter/(aa+ab-inter) if aa+ab>inter else 0
stock,p2=load('stock'),load('p2');smap={r['source_seq']:r for r in stock};pmap={r['source_seq']:r for r in p2};common=sorted(set(smap)&set(pmap));unique={}
for seq in common:unique.setdefault(seq%a.unique_frames,seq)
counts=Counter(); classes={'0':'blue','1':'large_orange','2':'orange','3':'yellow'}; perclass={v:Counter() for v in classes.values()}
for seq in unique.values():
 sb=[x for x in smap[seq]['boxes'] if small(x)];pb=[x for x in pmap[seq]['boxes'] if small(x)]
 used=set()
 for b in sb:counts['stock_small']+=1;perclass[classes[str(int(b[0]))]]['stock']+=1
 for b in pb:
  counts['p2_small']+=1;perclass[classes[str(int(b[0]))]]['p2']+=1
  matches=[(iou(b,x),i) for i,x in enumerate(sb) if int(x[0])==int(b[0]) and i not in used]
  match=max(matches,default=(0,None))
  if match[0]>=.5:used.add(match[1]);counts['matched']+=1;perclass[classes[str(int(b[0]))]]['matched']+=1
 counts['stock_only']+=len(sb)-len(used);counts['p2_only']+=len(pb)-len(used)
result={'stock':metrics(stock),'p2':metrics(p2),'comparison':{'source_ids_in_both':len(common),'unique_captured_frames_in_both':len(unique),'small_box_area_px2':'<1024 using each prediction box','confidence_threshold':.25,'matching':'greedy class-aware IoU >=0.5, both predicted boxes small','counts':dict(counts),'by_class':{k:dict(v) for k,v in perclass.items()},'caveat':'Predictions are not ground truth. Repeated replay frames are deduplicated by capture index; unmatched predictions are not necessarily errors or real cones.'}}
(a.directory/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
