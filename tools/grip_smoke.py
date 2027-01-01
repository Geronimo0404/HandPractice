"""Unseen mirrored grips on white, black and mixed keys, with sustained neighbours."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sections import compile_score, section

def score():
    def dyad(low, high, staff):
        out=''
        for i,key in enumerate([low,high]):
            step,alter=key[0],(key[1:-1]=='#')-(key[1:-1]=='b')
            f=([1,5] if staff==1 else [5,1])[i]
            out+=('<note>'+('<chord/>' if i else '')+
                  f'<pitch><step>{step}</step><alter>{alter}</alter><octave>{key[-1]}</octave></pitch>'
                  f'<duration>2</duration><voice>{staff}</voice><type>half</type><staff>{staff}</staff>'
                  f'<notations><technical><fingering>{f}</fingering></technical></notations></note>')
        return out
    pairs=[('Eb2','Bb2','F4','C5'),('F#2','C#3','B4','F#5'),
           ('Ab2','Eb3','Db5','Ab5'),('C3','G3','E5','B5'),
           ('Db3','A3','Bb4','F5'),('B2','F#3','G4','D5')]
    xml='<score-partwise version="4.0"><part-list><score-part id="P"><part-name>Piano</part-name></score-part></part-list><part id="P">'
    for i,(a,b,c,d) in enumerate(pairs,1):
        xml+=f'<measure number="{i}">'
        if i==1:xml+='<attributes><divisions>1</divisions><time><beats>2</beats><beat-type>4</beat-type></time><staves>2</staves></attributes><direction><sound tempo="108"/></direction>'
        xml+=dyad(c,d,1)+'<backup><duration>2</duration></backup>'+dyad(a,b,2)+'</measure>'
    return (xml+'</part></score-partwise>').encode()

if __name__=='__main__':
    plan=compile_score(section(score(),'all'),deferred=True)
    result=plan.render(0,len(plan.times)-1)
    assert len(plan.data['events'])==24
    assert all({e['f'] for e in plan.data['events'] if e['h']==h}=={1,5} for h in 'RL')
    print('24 attacks, failed',result['failed'],'additional warnings',len(result['warnings']))
    print(result['stats'])
    assert not result['failed'] and all(result['stats'][h][1]==0 for h in 'RL')
