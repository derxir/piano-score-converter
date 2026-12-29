"""Compare every exported attack pitch with the engine's MIDI, excluding tie stops."""
import sys
from collections import Counter
from xml.etree import ElementTree as ET
import pretty_midi as pm


def audit(base):
    midi = pm.PrettyMIDI(base+".mid")
    raw = Counter(n.pitch for i in midi.instruments for n in i.notes)
    xml = ET.parse(base+".musicxml")
    exported = Counter()
    for n in xml.findall(".//note"):
        p = n.find('pitch')
        if p is None or n.find("tie[@type='stop']") is not None:
            continue
        pitch = (1+int(p.findtext('octave')))*12 + 'C D EF G A B'.index(p.findtext('step'))
        exported[pitch+int(float(p.findtext('alter','0')))] += 1
    print(base,len(xml.findall('./part')), 'parts',len(xml.findall('./part[1]/measure')),
          'bars',sum(raw.values()),'MIDI attacks',sum(exported.values()),'XML attacks',
          'missing',sum((raw-exported).values()),'extra',sum((exported-raw).values()))
    if raw != exported:
        raise ValueError("Pitch counts differ")


if __name__ == '__main__':
    audit(sys.argv[1])
