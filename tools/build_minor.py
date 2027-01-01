"""Generate the bundled exercise from a normal, fully fingered piano part."""
import sys, json
from pathlib import Path
from xml.etree import ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from score import compile_score

def node(el,tag,value=None,**attrs):
    part=ET.SubElement(el,tag,attrs)
    if value is not None:part.text=str(value)
    return part

def make():
    score=ET.Element('score-partwise',version='4.0')
    node(node(score,'work'),'work-title','A 小调练习')
    node(node(node(score,'part-list'),'score-part',id='P1'),'part-name','Piano')
    part=node(score,'part',id='P1')
    expected={1:[],2:[]}
    for kind,label in enumerate(['自然小调','和声小调','旋律小调','主三和弦琶音']):
        arp=kind==3
        steps=[0,2,4,7,9,11,14] if arp else list(range(15))
        run=steps+steps[-2::-1]
        fingers=['1231235','5421421'] if arp else ['123123412312345','543213214321321']
        for j in range(0,len(run),8):
            m=node(part,'measure',number=str(len(part)+1))
            if len(part)==1:
                a=node(m,'attributes');node(a,'divisions',2)
                k=node(a,'key');node(k,'fifths',0);node(k,'mode','minor')
                tm=node(a,'time');node(tm,'beats',4);node(tm,'beat-type',4)
                node(a,'staves',2)
                for i,(sign,line) in enumerate([('G',2),('F',4)],1):
                    c=node(a,'clef',number=str(i));node(c,'sign',sign);node(c,'line',line)
            if j==0:
                d=node(m,'direction',placement='above')
                node(node(d,'direction-type'),'words',label)
                node(d,'staff',1)
                if not kind:node(d,'sound',tempo='84')
            for staff,f in enumerate(fingers,1):
                if staff==2:node(node(m,'backup'),'duration',8)
                fingering=f+f[-2::-1]
                altered=set()
                for i in range(j,min(j+8,len(run))):
                    n=node(m,'note');p=node(n,'pitch')
                    deg=run[i];letter='ABCDEFG'[deg%7]
                    octave=4-staff+(deg+5)//7
                    sharp=(kind==1 and letter=='G') or (kind==2 and i<14 and letter in 'FG')
                    node(p,'step',letter)
                    if sharp:node(p,'alter',1)
                    node(p,'octave',octave)
                    last=i==len(run)-1
                    node(n,'duration',4 if last else 1);node(n,'voice',staff)
                    node(n,'type','half' if last else 'eighth')
                    if sharp:
                        node(n,'accidental','sharp');altered.add(deg)
                    elif deg in altered or (kind==2 and i in (15,16)):
                        node(n,'accidental','natural');altered.discard(deg)
                    node(n,'staff',staff)
                    if not last:node(n,'beam',['begin','continue','continue','end'][i%4],number='1')
                    node(node(node(n,'notations'),'technical'),'fingering',fingering[i])
                    expected[staff].append(((octave+1)*12+'C D EF G A B'.index(letter)+int(sharp),int(fingering[i])))
            if j+8>=len(run):node(node(m,'barline',location='right'),'bar-style','light-heavy' if arp else 'light-light')
    return ET.tostring(score,encoding='utf-8'),expected

if __name__=='__main__':
    raw,expected=make()
    (ROOT/'examples/AMinor.musicxml').write_bytes(raw)
    result=compile_score(raw)
    for k,h in enumerate('RL',1):
        seq=[(e['p'],e['f']) for e in result['events'] if e['h']==h]
        assert seq==expected[k],(seq[:20],expected[k][:20])
        assert len(seq)==100
    print(result['title'],len(result['events']),result['duration'],len(result['warnings']),result.get('failed'))
    assert set(result['paths'])==set('LR')
    (ROOT/'frontend/AMinor.json').write_text(json.dumps(result,separators=(',',':'),allow_nan=False,ensure_ascii=False),encoding='utf-8')
