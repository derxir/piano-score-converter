import tempfile
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pretty_midi as pm
from notation import arrange
from audit import audit


def test_voices():
    with tempfile.TemporaryDirectory() as folder:
        base = str(Path(folder)/'fixture')
        midi = pm.PrettyMIDI()
        inst = pm.Instrument(0)
        midi.instruments.append(inst)
        for p,s,e in [(43,0,4),(72,0,1),(76,0,3.5),(74,1,2),(74,2,2.5),
                      (60,2.9,3.4),(64,2.9,3.4),(67,2.9,3.4)]:
            inst.notes.append(pm.Note(85,p,s,e))
        midi.write(base+'.mid')
        args = SimpleNamespace(bpm=60,ts='3/4',split=None,grid=.25,pickup=0,composer='')
        score,_ = arrange(base+'.mid',args)
        score.write('musicxml',base+'.musicxml')
        audit(base)
        xml = ET.parse(base+'.musicxml')
        assert xml.findtext('.//staves') == '2'
        assert xml.findtext('.//beats') == '3'
        assert xml.find('.//chord') is not None
        assert xml.find('.//tie') is not None
        assert len(set(n.text for n in xml.findall('.//note[staff="1"]/voice'))) >= 2


if __name__ == '__main__':
    test_voices()
