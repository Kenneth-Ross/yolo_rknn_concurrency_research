#include "p2_post.hpp"
#include <rknn_api.h>
#include <cstring>
#include <memory>
#include <vector>
#include <algorithm>
#include <cstdio>
#include <chrono>

struct Detector {
 rknn_context ctx=0; bool stock=false; rknn_tensor_attr input_attr{}, output_attr[8]{};
 rknn_tensor_mem* input=nullptr; rknn_tensor_mem* output[8]{};
 ~Detector(){ if(ctx){if(input)rknn_destroy_mem(ctx,input);for(auto* p:output)if(p)rknn_destroy_mem(ctx,p);rknn_destroy(ctx);} }
};
extern "C" {
struct Detection { float x1,y1,x2,y2,score; int cls; };
struct StageTimes { uint64_t copy_ns, run_ns, post_ns; };
void* detector_create(const char* model, int core) {
 if(core<0||core>2) return nullptr;
 bool stock=model_matches(model,ONE2ONE_SHA256);
 bool p2=model_matches(model,"c92fa254bd10f4643f6a1adc579055a922ae10798dd80fb102295985686005fe");
 if(!stock&&!p2) { std::fprintf(stderr,"model checksum mismatch\n");return nullptr; }
 auto d=std::make_unique<Detector>(); d->stock=stock;
 if(rknn_init(&d->ctx,(void*)model,0,0,nullptr)<0 || rknn_set_core_mask(d->ctx,(rknn_core_mask)(1<<core))<0 || rknn_query(d->ctx,RKNN_QUERY_INPUT_ATTR,&d->input_attr,sizeof(d->input_attr))<0) return nullptr;
 d->input_attr.type=RKNN_TENSOR_UINT8; d->input_attr.fmt=RKNN_TENSOR_NHWC; d->input_attr.pass_through=0;
 unsigned stride=d->input_attr.w_stride?d->input_attr.w_stride:640;
 d->input=rknn_create_mem(d->ctx,std::max(d->input_attr.size_with_stride,stride*640*3));
 if(!d->input||rknn_set_io_mem(d->ctx,d->input,&d->input_attr)<0)return nullptr;
 int sizes[]={160,80,40,20};
 for(int i=0;i<(stock?1:8);i++) { auto &a=d->output_attr[i]; a.index=i;
  if(rknn_query(d->ctx,RKNN_QUERY_OUTPUT_ATTR,&a,sizeof(a))<0)return nullptr;
  std::string name=(i<4?"box":"cls")+std::to_string(i%4);
  if(stock) {if(a.n_dims!=3||a.dims[1]!=8||a.dims[2]!=8400)return nullptr;}
  else if(a.name!=name||a.n_dims!=4||a.dims[1]!=4||a.dims[2]!=(unsigned)sizes[i%4]||a.dims[3]!=(unsigned)sizes[i%4]||a.fmt!=RKNN_TENSOR_NCHW)return nullptr;
  a.type=RKNN_TENSOR_FLOAT32; d->output[i]=rknn_create_mem(d->ctx,std::max(a.n_elems*4,a.size_with_stride));
  if(!d->output[i]||rknn_set_io_mem(d->ctx,d->output[i],&a)<0)return nullptr;
 }
 return d.release();
}
int detector_run(void* handle,const unsigned char* rgb,Detection* out,int capacity,StageTimes* times) {
 using Clock=std::chrono::steady_clock; auto start=Clock::now();
 auto& d=*static_cast<Detector*>(handle); unsigned stride=d.input_attr.w_stride?d.input_attr.w_stride:640;
 for(int y=0;y<640;y++)std::memcpy((char*)d.input->virt_addr+y*stride*3,rgb+y*640*3,640*3);
 auto copied=Clock::now();
 if(rknn_run(d.ctx,nullptr)<0)return -1;
 auto ran=Clock::now();
 int n=0;
 if(d.stock) {
  constexpr int anchors_count=8400; const float*p=(const float*)d.output[0]->virt_addr;
  struct Candidate {float score;int anchor,cls;};
  std::vector<Candidate> anchors;anchors.reserve(anchors_count);
  for(int i=0;i<anchors_count;i++){float best=-1;for(int c=0;c<4;c++){float score=p[(4+c)*anchors_count+i];if(std::isfinite(score))best=std::max(best,score);}anchors.push_back({best,i,0});}
  auto cmp=[](const Candidate&a,const Candidate&b){return a.score>b.score;};
  std::partial_sort(anchors.begin(),anchors.begin()+300,anchors.end(),cmp);
  std::vector<Candidate> candidates;candidates.reserve(1200);
  for(int k=0;k<300;k++)for(int c=0;c<4;c++){int i=anchors[k].anchor;float score=p[(4+c)*anchors_count+i];if(std::isfinite(score))candidates.push_back({score,i,c});}
  int count=std::min(300,(int)candidates.size());std::partial_sort(candidates.begin(),candidates.begin()+count,candidates.end(),cmp);
  for(int i=0;i<count&&n<capacity;i++){auto x=candidates[i];if(x.score<.25f)break;Box b;if(!map_box({p[x.anchor],p[anchors_count+x.anchor],p[2*anchors_count+x.anchor],p[3*anchors_count+x.anchor]},640,640,b))continue;out[n++]={b.x1,b.y1,b.x2,b.y2,x.score,x.cls};}
 } else {
  std::vector<const float*> ptrs; for(auto* p:d.output)ptrs.push_back((float*)p->virt_addr);
  size_t invalid=0; auto detections=p2_decode(ptrs,640,640,.25f,invalid); n=std::min((int)detections.size(),capacity);
  for(int i=0;i<n;i++){auto& x=detections[i];out[i]={x.box.x1,x.box.y1,x.box.x2,x.box.y2,x.score,x.cls};}
 }
 auto finished=Clock::now();
 times->copy_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(copied-start).count();
 times->run_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(ran-copied).count();
 times->post_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(finished-ran).count();
 return n;
}
void detector_destroy(void* handle){delete static_cast<Detector*>(handle);}
}
