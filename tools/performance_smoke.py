"""Synthetic regression scores only. Event references from MuseScore 4.7.6 MIDI export, 480 PPQ."""
from collections import Counter
from pathlib import Path
import sys, json
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'backend'))
from sections import section, compile_score
fixtures = root/'tools/fixtures'

def audio():
    for name, rows in json.loads((fixtures/'musescore-notes.json').read_text()).items():
        plan=compile_score(section((fixtures/name).read_bytes(),'all'),deferred=True).data
        def tick(t):
            q,a,unit=max(x for x in plan['tempo'] if x[1]<=t+1e-7)
            return q+round((t-a)/unit)
        played=Counter((tick(e['a']),e['p'],tick(e.get('artEnd',e['b'])),e['v']) for e in plan['events'])
        ref=Counter(map(tuple,rows))
        assert not ref-played,(name,ref-played)
        assert sum((played-ref).values())==(4 if name=='art.mscz' else 0)
        print(name,len(rows),'matched. Additional explicit grace notes:',sum((played-ref).values()))

def reattacks():
    # Octaves with the inner note added and removed. No fingering hints.
    keys=['C','D','E','F','G','A','B']
    notes=[]
    for i in (0,1,3,4):
        bar=[]
        for offsets in ((0,4,7),(0,7),(0,2,7),(0,7)):
            for j,k in enumerate(offsets):
                pitch=keys[(i+k)%7]
                octv=4+(i+k)//7
                chord='<chord/>' if j else ''
                bar.append(f'<note>{chord}<pitch><step>{pitch}</step><octave>{octv}</octave></pitch>'
                           '<duration>480</duration><voice>1</voice><staff>1</staff></note>')
        notes.append('<measure number="%d">'%(len(notes)+1)+('' if notes else
          '<attributes><divisions>480</divisions><time><beats>4</beats><beat-type>4</beat-type></time>'
          '<staves>2</staves></attributes><direction><sound tempo="120"/></direction>')+''.join(bar)+'</measure>')
    xml=('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name>'
         '</score-part></part-list><part id="P1">'+''.join(notes)+'</part></score-partwise>')
    plan=compile_score(section(xml.encode(),'all'),deferred=True)
    data=plan.render(0,len(plan.times)-1)
    assert len(plan.data['events'])==40 and not data['failed'],data['failed']
    print('40 contacts checked, auxiliary warnings:',len(data['warnings']))

if __name__=='__main__':
    audio()
    reattacks()
