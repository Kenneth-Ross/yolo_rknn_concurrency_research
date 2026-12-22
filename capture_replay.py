#!/usr/bin/env python3
"""Capture raw live samples or replay exactly those frames with Zenoh sequence attachments."""
import argparse, mmap, os, time
import zenoh
SIZE=640*640*3
p=argparse.ArgumentParser();p.add_argument('mode',choices=['capture','replay']);p.add_argument('path');p.add_argument('--frames',type=int,default=300);p.add_argument('--seconds',type=float,default=30);p.add_argument('--fps',type=float,default=60);p.add_argument('--endpoint',default=os.getenv('ZENOH_ENDPOINT','tcp/127.0.0.1:7447'));p.add_argument('--key',default='car/camera/front/rgb');a=p.parse_args()
config=zenoh.Config.from_json5('{mode:"peer",connect:{endpoints:["'+a.endpoint+'"]},scouting:{multicast:{enabled:false}}}')
with zenoh.open(config) as s:
 if a.mode=='capture':
  with open(a.path,'wb') as f:
   state={'count':0,'bad':0};start=time.monotonic()
   def cb(sample):
    if state['count']>=a.frames:return
    b=sample.payload.to_bytes()
    if len(b)!=SIZE:state['bad']+=1;return
    f.write(b);state['count']+=1
   sub=s.declare_subscriber(a.key,cb)
   while state['count']<a.frames and time.monotonic()-start<30:time.sleep(.05)
   sub.undeclare();f.flush()
   print('captured',state['count'],'invalid',state['bad'],'seconds',round(time.monotonic()-start,2),flush=True)
   if state['count']!=a.frames:raise SystemExit('capture incomplete')
 else:
  with open(a.path,'rb') as f:
   m=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ);count=len(m)//SIZE
   if not count or len(m)%SIZE:raise SystemExit('invalid raw capture')
   pub=s.declare_publisher(a.key);time.sleep(1);start=time.monotonic_ns();total=round(a.seconds*a.fps);late=0
   for seq in range(total):
    target=start+round(seq*1e9/a.fps);wait=(target-time.monotonic_ns())/1e9
    if wait>0:time.sleep(wait)
    late+=(time.monotonic_ns()-target)>1e9/a.fps
    idx=seq%count;pub.put(m[idx*SIZE:(idx+1)*SIZE],attachment=str(seq).encode())
   print('published',total,'late_over_period',late,'elapsed',round((time.monotonic_ns()-start)/1e9,2),flush=True)
   pub.undeclare();m.close()
