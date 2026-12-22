#pragma once
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <openssl/evp.h>
struct Box { float x1,y1,x2,y2; };
inline bool map_box(Box in, int width, int height, Box& out) {
 if(width<=0||height<=0||!std::isfinite(in.x1)||!std::isfinite(in.y1)||!std::isfinite(in.x2)||!std::isfinite(in.y2)||in.x2<=in.x1||in.y2<=in.y1)return false;
 float scale=std::min(640.0f/width,640.0f/height);int nw=std::nearbyint(width*scale),nh=std::nearbyint(height*scale),left=(640-nw)/2,top=(640-nh)/2;
 out={std::clamp((in.x1-left)/scale,0.0f,(float)width),std::clamp((in.y1-top)/scale,0.0f,(float)height),std::clamp((in.x2-left)/scale,0.0f,(float)width),std::clamp((in.y2-top)/scale,0.0f,(float)height)};
 return out.x2>out.x1&&out.y2>out.y1;
}
inline bool model_matches(const std::string& path,const std::string& expected) {
 std::ifstream f(path,std::ios::binary);if(!f)return false;EVP_MD_CTX* c=EVP_MD_CTX_new();if(!c)return false;bool ok=EVP_DigestInit_ex(c,EVP_sha256(),nullptr)==1;char buf[65536];while(ok&&f.read(buf,sizeof(buf)))ok=EVP_DigestUpdate(c,buf,f.gcount())==1;if(ok&&f.gcount())ok=EVP_DigestUpdate(c,buf,f.gcount())==1;if(f.bad())ok=false;unsigned char digest[EVP_MAX_MD_SIZE];unsigned int n=0;if(ok)ok=EVP_DigestFinal_ex(c,digest,&n)==1;EVP_MD_CTX_free(c);std::ostringstream hex;for(unsigned i=0;i<n;i++)hex<<std::hex<<std::setw(2)<<std::setfill('0')<<(int)digest[i];return ok&&hex.str()==expected;
}
constexpr const char* ONE2ONE_SHA256="3ab74db3c910e7d8662bee949e5a34f495527569a960489f126e383827333e77";
constexpr const char* ONE2MANY_SHA256="cc373deb8c1e374376fbd841d93983670c8623a6ac4e9b2fc493f5e12fb7cfde";
