#!/usr/bin/env python3
import json,sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=Path(sys.argv[1]);s=json.loads((p/'summary.json').read_text());stock,p2=s['stock'],s['p2'];c=s['comparison']['counts']; frames=s['comparison']['unique_captured_frames_in_both']
fig,axs=plt.subplots(1,3,figsize=(14,4)); colors=['#3182a0','#e57750']; names=['Stock','P2']
for ax,vals,title,unit in [(axs[0],[stock['latency']['mean_ms'],p2['latency']['mean_ms']],'Mean result age','ms'),(axs[1],[stock['output_fps'],p2['output_fps']],'Output throughput','FPS'),(axs[2],[c['stock_small']/frames,c['p2_small']/frames],'Small predicted boxes','per captured frame')]:
 bars=ax.bar(names,vals,color=colors,width=.55);ax.set_title(title);ax.set_ylabel(unit);ax.bar_label(bars,labels=[f'{v:.1f}' for v in vals],padding=4);ax.set_ylim(0,max(vals)*1.25);ax.spines[['top','right']].set_visible(False)
fig.suptitle('Stock vs P2 · matched live-frame replay through the same pipeline',fontweight='bold');fig.text(.5,-.01,'Small boxes: predicted area <32² pixels; confidence ≥0.25. Predictions are not labeled ground truth.',ha='center',fontsize=9);fig.tight_layout();fig.savefig(p/'comparison.png',dpi=160,bbox_inches='tight');fig.savefig(p/'comparison.svg',bbox_inches='tight')
