"""Audio transcription to a braced piano staff. Keep the performance MIDI intact."""
from collections import defaultdict
from statistics import mean
import numpy as np
import music21 as m
import pretty_midi


def pulse(notes, forced):
    """Track a pulse on a 100 Hz MIDI attack envelope, including weak beats."""
    import librosa
    from scipy.ndimage import gaussian_filter1d
    starts = np.array([n.start for n in notes])
    env = np.bincount(np.rint(starts*100).astype(int),
                      weights=[(1 + (n.pitch < 53))*n.velocity for n in notes])
    env = gaussian_filter1d(env.astype(float), 2)
    if forced:
        return forced, lambda x: (x-starts.min())*forced/60
    tempo, frames = librosa.beat.beat_track(onset_envelope=env, sr=100,
                                            hop_length=1, trim=False, tightness=90)
    if len(frames) < 3:
        raise ValueError("Insufficient pulse information. Specify --bpm.")
    times = frames / 100
    step = np.median(np.diff(times))
    times = np.r_[times[0]-step*10, times, times[-1]+step*100]
    beats = np.r_[-10, np.arange(len(frames)), len(frames)-1+100]
    def project(x):
        return np.interp(x, times, beats)
    if step < .39:
        beats = beats/2
        step *= 2
    first = round(project(starts.min())*4)/4
    print("Beat intervals (s), 10/50/90 percentiles", np.percentile(np.diff(times[1:-1]), [10,50,90]))
    return round(60/step), lambda x: max(0, project(x)-first)


def hands(groups, split):
    # Penalize wide stretches and leaps from recent hand positions.
    centers = [48, 72]
    last = [-10, -10]
    result = [[], []]
    for t, group in sorted(groups.items()):
        group.sort(key=lambda pair: pair[0].pitch)
        pitches = [n.pitch for n, end in group]
        def cost(i):
            total = 0
            for h, ps in enumerate((pitches[:i], pitches[i:])):
                if ps:
                    total += 4*max(0, ps[-1]-ps[0]-12)**2 + 50*max(0,len(ps)-5)
                    total += ((mean(ps)-[48,72][h])/7)**2
                    total += ((mean(ps)-centers[h])/6)**2 / (1+t-last[h])
                    total += 1
            return total
        cut = min(range(len(group)+1), key=cost) if split is None else sum(p<split for p in pitches)
        for h, chunk in enumerate((group[:cut], group[cut:])):
            if chunk:
                centers[h] = mean([n.pitch for n, end in chunk])
                last[h] = t
                result[h].extend((t, end, n) for n, end in chunk)
    return result


def lanes(events, grid):
    """Group equal spans, then interval-color overlapping chords."""
    spans = defaultdict(list)
    next_attack = {}
    attacks = sorted(set(t for t,_,_ in events))
    following = dict(zip(attacks, attacks[1:]))
    for start, end, n in reversed(events):
        # Absorb small release discrepancies and pedal tails near the next attack.
        nxt = following.get(start)
        if nxt and abs(end-nxt) <= grid:
            end = nxt
        stop = next_attack.get(n.pitch, end)
        if stop > start:
            end = min(stop, end)
        next_attack[n.pitch] = start
        stacks = spans[start, end]
        for stack in stacks:
            if n.pitch not in stack:
                stack.append(n.pitch)
                break
        else:
            stacks.append([n.pitch])
    tracks = []
    for (start,end), stacks in sorted(spans.items()):
        for ps in stacks:
            for track in tracks:
                if track[-1][1] <= start:
                    break
            else:
                track = []
                tracks.append(track)
            track.append((start,end,ps))
    return tracks


def staff(events, right, grid, ts, bars, key):
    part = m.stream.PartStaff()
    part.partName = 'Piano'
    length = m.meter.TimeSignature(ts).barDuration.quarterLength
    tracks = lanes(events, grid)
    for b in range(bars):
        measure = m.stream.Measure(number=b+1)
        if not b:
            measure.insert(0, m.clef.TrebleClef() if right else m.clef.BassClef())
            measure.insert(0, m.meter.TimeSignature(ts))
            measure.insert(0, m.key.KeySignature(key))
        lo, hi = length*b, length*(b+1)
        for i, track in enumerate(tracks):
            inside = [(s,e,p) for s,e,p in track if s < hi and e > lo]
            if not inside:
                continue
            v = m.stream.Voice(id=i+1)
            for start,end,ps in inside:
                el = m.note.Note(ps[0]) if len(ps)==1 else m.chord.Chord(sorted(ps))
                for p in el.pitches:
                    if p.accidental and p.accidental.alter*key < 0:
                        p.getEnharmonic(inPlace=True)
                el.quarterLength = min(hi,end)-max(lo,start)
                if start < lo or end > hi:
                    el.tie = m.tie.Tie('continue' if start < lo and end > hi else
                                       'stop' if start < lo else 'start')
                v.insert(max(0,start-lo), el)
            v.makeRests(inPlace=True, fillGaps=True, timeRangeFromBarDuration=False,
                        refStreamOrTimeRange=[0,length], hideRests=i>0)
            measure.insert(0,v)
        if not measure.voices:
            measure.append(m.note.Rest(quarterLength=length, fullMeasure=True))
        part.append(measure)
    return part


def arrange(path, args):
    notes = sorted((n for inst in pretty_midi.PrettyMIDI(path).instruments for n in inst.notes),
                   key=lambda n:n.start)
    if not notes:
        raise ValueError("No piano notes detected")
    print("Detected",len(notes),"notes",flush=True)
    bpm, beat = pulse(notes,args.bpm)
    raw = np.array([beat(n.start) for n in notes])
    grid = args.grid or (.5 if np.mean(abs(raw*2-np.round(raw*2))>.32)<.08 else .25)
    if grid not in (.125,.25,.5,1):
        raise ValueError("Use --grid 0.125, 0.25, 0.5 or 1")
    groups = defaultdict(list)
    analysis = m.stream.Stream()
    for n,x in zip(notes,raw):
        t = round(x/grid)*grid + args.pickup
        end = max(t+grid, round(beat(n.end)/grid)*grid+args.pickup)
        groups[t].append((n,end))
        analysis.insert(t,m.note.Note(n.pitch,quarterLength=end-t))
    k = analysis.analyze('key')
    key = k.sharps if k.correlationCoefficient >= .65 else 0
    accents = np.bincount(np.rint(raw).astype(int),weights=[
        n.velocity*(1+(n.pitch<53)) for n in notes])
    def strength(period):
        a = accents[:len(accents)//period*period].reshape(-1,period)
        return np.mean(a[:,0])/max(1,np.mean(a)) if len(a)>=8 else 0
    triple, quad = strength(3), strength(4)
    ts = args.ts or ('3/4' if triple>max(1.3,quad*1.2) else '4/4')
    print(f"{bpm} BPM, grid {grid}, {k} r={k.correlationCoefficient:.3f}, signature {key}, "
          f"meter {ts} (3/4 {triple:.2f}, 4/4 {quad:.2f})")
    bars = int(np.ceil(analysis.highestTime/m.meter.TimeSignature(ts).barDuration.quarterLength))
    left,right = hands(groups,args.split)
    print("RH/LH",len(right),len(left),"bars",bars)
    score = m.stream.Score()
    score.metadata = m.metadata.Metadata()
    if args.composer:
        score.metadata.composer = args.composer
    parts = [staff(ev,h,grid,ts,bars,key) for ev,h in [(right,True),(left,False)]]
    parts[0].measure(1).insert(0,m.tempo.MetronomeMark(number=bpm))
    for p in parts:
        score.insert(0,p)
    score.insert(0,m.layout.StaffGroup(parts, name='Piano',symbol='brace',barTogether=True))
    return score,bpm
