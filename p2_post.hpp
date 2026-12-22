#pragma once
#include <algorithm>
#include <cmath>
#include <limits>
#include <vector>
#include "detection_utils.hpp"
struct P2Candidate{float score;int anchor,cls;};
struct P2Detection{Box box;float score;int cls;};
inline std::vector<P2Detection> p2_decode(const std::vector<const float*>&out,int width,int height,float threshold,size_t&invalid){
 constexpr int sizes[]={160,80,40,20};constexpr int offsets[]={0,25600,32000,33600};constexpr int total=34000;
 std::vector<P2Candidate> anchors;anchors.reserve(total);
 for(int level=0;level<4;level++){int area=sizes[level]*sizes[level];const float* cls=out[level+4];for(int i=0;i<area;i++){float best=-std::numeric_limits<float>::infinity();for(int c=0;c<4;c++){float z=cls[c*area+i];if(std::isfinite(z))best=std::max(best,z);}float score=std::isfinite(best)?1.f/(1.f+std::exp(-best)):-1.f;anchors.push_back({score,offsets[level]+i,0});}}
 auto cmp=[](const P2Candidate&a,const P2Candidate&b){return a.score>b.score;};std::partial_sort(anchors.begin(),anchors.begin()+300,anchors.end(),cmp);
 auto locate=[&](int index,int&level,int&local){level=index>=33600?3:index>=32000?2:index>=25600?1:0;local=index-offsets[level];};
 std::vector<P2Candidate> candidates;candidates.reserve(1200);for(int n=0;n<300;n++){int level,i;locate(anchors[n].anchor,level,i);int area=sizes[level]*sizes[level];for(int c=0;c<4;c++){float z=out[level+4][c*area+i];if(std::isfinite(z))candidates.push_back({1.f/(1.f+std::exp(-z)),anchors[n].anchor,c});}}
 int count=std::min(300,(int)candidates.size());std::partial_sort(candidates.begin(),candidates.begin()+count,candidates.end(),cmp);std::vector<P2Detection> result;result.reserve(count);
 for(int n=0;n<count;n++){auto d=candidates[n];if(d.score<threshold)break;int level,i;locate(d.anchor,level,i);int side=sizes[level],area=side*side;float stride=640.f/side,x=i%side+.5f,y=i/side+.5f;const float*box=out[level];Box b;if(!map_box({(x-box[i])*stride,(y-box[area+i])*stride,(x+box[2*area+i])*stride,(y+box[3*area+i])*stride},width,height,b)){invalid++;continue;}result.push_back({b,d.score,d.cls});}return result;
}
