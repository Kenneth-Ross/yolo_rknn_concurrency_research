use foxglove::{LazyChannel, WebSocketServer};
use foxglove::messages::{RawImage, ImageAnnotations, PointsAnnotation, TextAnnotation, Point2, Color, Timestamp, points_annotation};
use std::{collections::{BTreeMap,VecDeque}, ffi::{c_void,c_char,CString}, fs::File, io::{BufWriter, Write}, sync::{Arc,Mutex,mpsc,atomic::{AtomicUsize,Ordering}}, time::{Duration,Instant,SystemTime,UNIX_EPOCH}};

const SIZE: usize = 640*640*3;
static CAMERA: LazyChannel<RawImage> = LazyChannel::new("/p2/image");
static ANNOTATIONS: LazyChannel<ImageAnnotations> = LazyChannel::new("/p2/annotations");
#[repr(C)] #[derive(Clone, Copy, Default)]
struct StageTimes { copy_ns:u64, run_ns:u64, post_ns:u64 }
#[repr(C)] #[derive(Clone, Copy, Default)]
struct Detection { x1:f32,y1:f32,x2:f32,y2:f32,score:f32,cls:i32 }
unsafe extern "C" { fn detector_create(path:*const c_char,core:i32)->*mut c_void; fn detector_run(d:*mut c_void,rgb:*const u8,out:*mut Detection,cap:i32,times:*mut StageTimes)->i32; fn detector_destroy(d:*mut c_void); }
struct Frame { seq:u64, pixels:Vec<u8>, timestamp:Timestamp, received:Instant, admitted:Instant, source_seq:Option<u64> }
struct ResultFrame { frame:Frame, detections:Vec<Detection>, worker:usize, started:Instant, finished:Instant, stages:StageTimes }
struct TraceRow { seq:u64, worker:usize, received:Instant, admitted:Instant, started:Instant, finished:Instant, ordered:Instant, published:Instant, stages:StageTimes, accepted:usize, dropped:usize, invalid:usize, outstanding:usize, source_seq:Option<u64>, detections:String }
fn color(cls:i32) -> Color {
 match cls {0=>Color{r:0.0,g:0.5,b:1.0,a:1.0},1|2=>Color{r:1.0,g:0.4,b:0.0,a:1.0},_=>Color{r:1.0,g:0.85,b:0.0,a:1.0}}
}
fn text(position:Point2, value:String, color:Color, size:f64) -> TextAnnotation {
 TextAnnotation {timestamp:None,position:Some(position),text:value,font_size:size,text_color:Some(color),background_color:Some(Color{r:0.0,g:0.0,b:0.0,a:0.75}),metadata:vec![]}
}
fn annotations(detections: &[Detection], timestamp:Timestamp, fps:Option<f64>, delay_ms:f64) -> ImageAnnotations {
 let mut result=ImageAnnotations{timestamp:Some(timestamp),circles:vec![],points:vec![],texts:vec![],metadata:vec![]};
 for d in detections {
  let c=color(d.cls); let (x1,y1,x2,y2)=(d.x1 as f64,d.y1 as f64,d.x2 as f64,d.y2 as f64);
  result.points.push(PointsAnnotation{timestamp:None,r#type:points_annotation::Type::LineLoop as i32,points:vec![Point2{x:x1,y:y1},Point2{x:x2,y:y1},Point2{x:x2,y:y2},Point2{x:x1,y:y2}],outline_color:Some(c),outline_colors:vec![],fill_color:None,thickness:2.0,metadata:vec![]});
  let name=match d.cls {0=>"b",1=>"ol",2=>"os",_=>"y"};
  result.texts.push(text(Point2{x:x1,y:y1.max(16.0)},format!("{} {:.2}",name,d.score),c,14.0));
 }
 let fps_text=fps.map_or_else(||format!("Output FPS: --  Delay (5-frame mean): {:.1} ms",delay_ms),|v|format!("Output FPS: {:.1}  Delay (5-frame mean): {:.1} ms",v,delay_ms));
 result.texts.push(text(Point2{x:8.0,y:24.0},fps_text,Color{r:1.0,g:1.0,b:1.0,a:1.0},20.0));
 result
}
#[tokio::main]
async fn main() -> Result<(),Box<dyn std::error::Error + Send + Sync>> {
 let model=std::env::var("P2_MODEL").unwrap_or_else(|_| "models/p2-hybrid.rknn".into());
 let key=std::env::var("ZENOH_KEY").unwrap_or_else(|_| "car/camera/front/rgb".into());
 let endpoint=std::env::var("ZENOH_ENDPOINT").unwrap_or_else(|_| "tcp/127.0.0.1:7447".into());
 let bind=std::env::var("FOXGLOVE_BIND_ADDR").unwrap_or_else(|_| "127.0.0.1".into());
 let workers:usize=std::env::var("P2_WORKERS").unwrap_or_else(|_| "3".into()).parse()?;
 if !(1..=3).contains(&workers) {return Err("P2_WORKERS must be 1..3".into());}
 let model=CString::new(model)?;
 // Construct all contexts before starting the subscriber, so initialization failure is fatal.
 let mut contexts=Vec::new();
 for i in 0..workers {let p=unsafe{detector_create(model.as_ptr(),i as i32)};if p.is_null(){for p in contexts {unsafe{detector_destroy(p)}} return Err(format!("failed to initialize RKNN core {i}").into());}contexts.push(p);}
 let server=WebSocketServer::new().bind(&bind,8765).message_backlog_size(4).start().await?;
 let config=zenoh::Config::from_json5(&format!("{{mode:'peer',connect:{{endpoints:[{}]}},scouting:{{multicast:{{enabled:false}}}}}}",serde_json_string(&endpoint)))?;
 let session=zenoh::open(config).await?;
 let origin=Instant::now();
 let trace_tx=if let Ok(path)=std::env::var("P2_TRACE_PATH") {
  let seconds:u64=std::env::var("P2_TRACE_SECONDS").unwrap_or_else(|_|"30".into()).parse()?;
  if seconds==0 {return Err("P2_TRACE_SECONDS must be positive".into());}
  let file=File::create(path)?;
  let (tx,rx)=mpsc::sync_channel::<TraceRow>(4096);
  std::thread::spawn(move || {
   let mut f=BufWriter::new(file);
   let _=writeln!(f,"seq,worker,received_ns,admitted_ns,started_ns,finished_ns,ordered_ns,published_ns,copy_ns,run_ns,post_ns,accepted,dropped,invalid,outstanding,source_seq,detections");
   let ns=|t:Instant|t.duration_since(origin).as_nanos();
   let deadline=origin+Duration::from_secs(seconds);
   while Instant::now()<deadline {
    match rx.recv_timeout(Duration::from_millis(100)) {
     Ok(r)=>{if writeln!(f,"{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}",r.seq,r.worker,ns(r.received),ns(r.admitted),ns(r.started),ns(r.finished),ns(r.ordered),ns(r.published),r.stages.copy_ns,r.stages.run_ns,r.stages.post_ns,r.accepted,r.dropped,r.invalid,r.outstanding,r.source_seq.map_or_else(String::new,|v|v.to_string()),r.detections).is_err(){eprintln!("trace write failed");break;}},
     Err(mpsc::RecvTimeoutError::Timeout)=>{},Err(mpsc::RecvTimeoutError::Disconnected)=>break,
    }
   }
   if let Err(e)=f.flush(){eprintln!("trace flush failed: {e}");} else {eprintln!("trace capture finished");}
  }); Some(tx)
 } else {None};
 let accepted=Arc::new(AtomicUsize::new(0));
 let dropped=Arc::new(AtomicUsize::new(0));
 let invalid=Arc::new(AtomicUsize::new(0));
 let trace_accepted=accepted.clone(); let trace_dropped=dropped.clone(); let trace_invalid=invalid.clone();
 let outstanding=Arc::new(AtomicUsize::new(0));
 let finished=outstanding.clone();
 let (input_tx,input_rx)=mpsc::sync_channel::<Frame>(3);
 let input_rx=Arc::new(Mutex::new(input_rx));
 let (output_tx,output_rx)=mpsc::sync_channel::<ResultFrame>(workers+3);
 for (worker,ptr) in contexts.into_iter().enumerate() {let ptr=ptr as usize;let rx=input_rx.clone();let tx=output_tx.clone();std::thread::spawn(move || {let d=ptr as *mut c_void; loop {let frame=match rx.lock().unwrap().recv(){Ok(v)=>v,Err(_)=>break};let started=Instant::now();let mut det=vec![Detection::default();300];let mut stages=StageTimes::default();let n=unsafe{detector_run(d,frame.pixels.as_ptr(),det.as_mut_ptr(),300,&mut stages)};let finished=Instant::now();if n<0 {eprintln!("RKNN inference failed; stopping");std::process::exit(1);}det.truncate(n as usize);if tx.send(ResultFrame{frame,detections:det,worker,started,finished,stages}).is_err(){break;}}unsafe{detector_destroy(d)}});}
 drop(output_tx);
 std::thread::spawn(move || {
  let mut expected=0; let mut pending=BTreeMap::new();
  let mut rate_start=Instant::now(); let mut rate_count=0_u64; let mut fps=None;
  let mut delays=VecDeque::with_capacity(5); let mut delay_sum=0.0;
  while let Ok(r)=output_rx.recv(){
   pending.insert(r.frame.seq,r);
   while let Some(r)=pending.remove(&expected){
    let ordered=Instant::now();
    rate_count+=1; let elapsed=rate_start.elapsed();
    if elapsed>=Duration::from_secs(1) {let rate=rate_count as f64/elapsed.as_secs_f64();fps=Some(rate);eprintln!("output_fps={rate:.1}");rate_count=0;rate_start=Instant::now();}
    let delay_ms=r.frame.received.elapsed().as_secs_f64()*1000.0;
    delays.push_back(delay_ms); delay_sum+=delay_ms;
    if delays.len()>5 {delay_sum-=delays.pop_front().unwrap();}
    let annotations=annotations(&r.detections,r.frame.timestamp,fps,delay_sum/delays.len() as f64);
    CAMERA.log(&RawImage {timestamp:Some(r.frame.timestamp),frame_id:"front_cam".into(),width:640,height:640,encoding:"rgb8".into(),step:1920,data:r.frame.pixels.into()});
    ANNOTATIONS.log(&annotations);
    if let Some(tx)=&trace_tx { let row=TraceRow{seq:r.frame.seq,worker:r.worker,received:r.frame.received,admitted:r.frame.admitted,started:r.started,finished:r.finished,ordered,published:Instant::now(),stages:r.stages,accepted:trace_accepted.load(Ordering::Relaxed),dropped:trace_dropped.load(Ordering::Relaxed),invalid:trace_invalid.load(Ordering::Relaxed),outstanding:finished.load(Ordering::Relaxed),source_seq:r.frame.source_seq,detections:r.detections.iter().map(|d|format!("{}:{:.6}:{:.4}:{:.4}:{:.4}:{:.4}",d.cls,d.score,d.x1,d.y1,d.x2,d.y2)).collect::<Vec<_>>().join("|")}; if let Err(mpsc::TrySendError::Full(_))=tx.try_send(row){eprintln!("trace buffer full; row lost");} }
    expected+=1;finished.fetch_sub(1,Ordering::Release);
   }
  }
 });
 let state=Mutex::new((0_u64,0_u64,Instant::now()));
 let subscriber=session.declare_subscriber(&key).callback(move |sample| {let received=Instant::now();let source_seq=sample.attachment().and_then(|a|std::str::from_utf8(a.to_bytes().as_ref()).ok().and_then(|s|s.parse::<u64>().ok()));let bytes=sample.payload().to_bytes();let mut s=state.lock().unwrap();if bytes.len()!=SIZE {invalid.fetch_add(1,Ordering::Relaxed);s.1+=1;if s.2.elapsed()>=Duration::from_secs(5){eprintln!("invalid/dropped {} frames; expected {} raw RGB bytes, got {}",s.1,SIZE,bytes.len());s.2=Instant::now();}return;}if outstanding.load(Ordering::Acquire)>=workers+3 {dropped.fetch_add(1,Ordering::Relaxed);s.1+=1;return;}outstanding.fetch_add(1,Ordering::AcqRel);let now=SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default();let timestamp=Timestamp::new(now.as_secs() as u32,now.subsec_nanos());let pixels=bytes.into_owned();let frame=Frame{seq:s.0,pixels,timestamp,received,admitted:Instant::now(),source_seq};match input_tx.try_send(frame){Ok(())=>{s.0+=1;accepted.fetch_add(1,Ordering::Relaxed);},Err(_)=>{outstanding.fetch_sub(1,Ordering::Release);dropped.fetch_add(1,Ordering::Relaxed);s.1+=1;}};if s.2.elapsed()>=Duration::from_secs(5){eprintln!("accepted {} frames, invalid/dropped {}",s.0,s.1);s.2=Instant::now();}}).await?;
 eprintln!("Zenoh {endpoint} key {key}; Foxglove ws://{bind}:8765; {workers} NPU workers");tokio::signal::ctrl_c().await?;drop((subscriber,session,server));Ok(())
}
fn serde_json_string(s:&str)->String {format!("\"{}\"",s.replace('\\',"\\\\").replace('"',"\\\""))}
