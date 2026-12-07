"""Join real desktop presents to the exact accepted cache write carried by a live garment request."""
import argparse
import csv
import json
import re
from pathlib import Path


def trace(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        events = list(csv.DictReader(stream, delimiter='\t'))
    if not events:
        raise ValueError('Missing trace')
    states = {'dependency','issue','admitted','joined','declined','worker','commitEnter','commitReturn','commitFailed','Saved',
              'Cancelled','prunedCancelled','Unavailable','Busy','Locked','Retired','watermark'}
    for e in events:
        if e['state'] not in states:
            raise ValueError('Unrecognized write event or truncated trace')
        for k in ('pid','frequency','seq','qpc','thread','op','draft','epoch','format'):
            e[k] = int(e[k])
    if sorted(e['seq'] for e in events) != list(range(1,len(events)+1)):
        raise ValueError('Incomplete write witness')
    return events


def read_bound_writes(capture, spec, folder):
    with (folder/spec['witness']).open(encoding='utf-8-sig',newline='') as stream:
        runs={r.get('writeRun') for r in csv.DictReader(stream,delimiter='\t')}
    if len(runs)!=1 or not re.fullmatch('[0-9a-f]{32}',next(iter(runs)) or ''):
        raise ValueError('Need the write-enabled QA game witness')
    events=trace(folder/spec['writes'])
    if any(e['pid']!=capture.pid or e['frequency']!=capture.frequency or e['run'] not in runs for e in events):
        raise ValueError('Mixed process, run or clock')
    return events


def correlate(capture, spec, folder, pixel_report, bound_events=None):
    from first_pixel import identity, read_witness
    if pixel_report['passed'] is not True or not pixel_report['verifiedPublication']:
        raise ValueError('Actual desktop and matching host publication required')
    hosts=read_witness(folder,capture,spec)
    events=bound_events if bound_events is not None else read_bound_writes(capture,spec,folder)
    drafts={e['draft']:e for e in hosts if e['state']=='request'}
    if len(drafts)!=sum(e['state']=='request' for e in hosts):
        raise ValueError('Ambiguous draft')
    reports=[]
    observed_keys=set()
    observed_addresses=set()
    observed_ops=set()
    for phase, visual in zip(spec['phases'],pixel_report['phases'],strict=True):
        wanted=drafts[phase.get('targetRequest',phase['request'])]
        owner=identity(wanted)
        ready=[e for e in hosts if e['state']=='ready' and e['qpc']==visual['publicationQpc'] and identity(e)==owner]
        if len(ready)!=1:
            raise ValueError('Final displayed draft is ambiguous')
        first=capture.rows[visual['firstTargetPixelFrame']]['presentQpc']
        def dep(e): return e['address'],e['key'],e['format']
        final_deps={dep(e) for e in events if e['state']=='dependency' and e['draft']==ready[0]['draft']
                    and drafts[ready[0]['draft']]['qpc']<=e['qpc']<=ready[0]['qpc']}
        ops=[]
        for e in events:
            if e['state']!='issue' or dep(e) not in final_deps:continue
            origin=drafts.get(e['draft'])
            if origin and identity(origin)==owner and wanted['qpc']<=origin['qpc']<=ready[0]['qpc']:
                ops.append(e)
        if 'writeOperation' in phase:
            ops=[e for e in ops if e['op']==phase['writeOperation']]
        if len(ops)!=1:
            raise ValueError('Select one writeOperation belonging to the requested and displayed outfit')
        issue=ops[0];op=issue['op']
        if not any(e['state']=='dependency' and e['draft']==issue['draft'] and dep(e)==dep(issue)
                   and drafts[issue['draft']]['qpc']<=e['qpc']<=issue['qpc'] and e['thread']==issue['thread'] for e in events):
            raise ValueError('Missing owning foreground request')
        part=[e for e in events if e['op']==op]
        if any((dep(e),e['epoch'],e['draft'])!=(dep(issue),issue['epoch'],issue['draft']) for e in part):
            raise ValueError('Write identity changed')
        def one(state):
            matches=[e for e in part if e['state']==state]
            if len(matches)!=1:raise ValueError('Missing or ambiguous '+state)
            return matches[0]
        if any(e['state'] in {'Cancelled','prunedCancelled','Unavailable','Busy','Locked','Retired'} for e in part):
            raise ValueError('Write ended without a unique successful outcome')
        issue=one('issue');admit=one('admitted');done=one('commitReturn');saved=one('Saved')
        calls=sorted((e for e in part if e['state'] in ('commitEnter','commitFailed','commitReturn')),
                     key=lambda e:(e['qpc'],e['seq']))
        if len(calls)%2 or calls[-1]!=done:
            raise ValueError('Incomplete data transaction observation')
        for begin,end_call in zip(calls[::2],calls[1::2]):
            if (begin['state']!='commitEnter' or end_call['state'] not in ('commitFailed','commitReturn')
                or begin['thread']!=end_call['thread'] or begin['thread']==issue['thread']):
                raise ValueError('Invalid data transaction pair')
        enter=calls[-2]
        starts=[e for e in part if e['state']=='worker' and e['qpc']<=enter['qpc']]
        if not starts:raise ValueError('Missing background start')
        start=max(starts,key=lambda e:e['qpc'])
        if (not issue['qpc']<=start['qpc']<=enter['qpc']<=done['qpc']<=saved['qpc']
            or admit['qpc']<issue['qpc'] or admit['thread']!=issue['thread']
            or saved['thread']!=done['thread'] or done['thread']!=enter['thread'] or start['thread']!=enter['thread'] or issue['thread']==enter['thread']):
            raise ValueError('Invalid owner/worker chronology')
        end=max(capture.rows[phase['endFrame']]['presentQpc'],saved['qpc'],admit['qpc'])
        if not any(e['state']=='watermark' and e['qpc']>end for e in events):
            raise ValueError('Write witness has no coverage through completion')
        ms=lambda a,b:(b-a)*1000/capture.frequency
        observed_ops.add(op)
        observed_keys.add(issue['key'])
        observed_addresses.add(issue['address'])
        reports.append(dict(phase=phase['name'],issueDraft=issue['draft'],displayedDraft=ready[0]['draft'],operation=op,
            address=issue['address'],key=issue['key'],format=issue['format'],writeEpoch=issue['epoch'],
            qpcFrequency=capture.frequency,issueQpc=issue['qpc'],firstDesktopPixelQpc=first,commitReturnQpc=done['qpc'],
            issueToFirstTargetPixelMs=ms(issue['qpc'],first),issueToCommitReturnMs=ms(issue['qpc'],done['qpc']),
            issueToWriterAdmissionReturnMs=ms(issue['qpc'],admit['qpc']),successfulWorkerAttemptMs=ms(start['qpc'],done['qpc']),
            sqliteCommitMs=ms(enter['qpc'],done['qpc']),requestToFirstTargetPixelMs=visual['firstTargetPixelMs'],
            targetAlreadyVisibleAtIssue=first<issue['qpc']))
    from native_pilot import summarize
    if len(observed_ops)!=len(reports):
        raise ValueError('Duplicate accepted write across phases')
    times = {key:summarize([phase[key] for phase in reports])
             for key in ('issueToFirstTargetPixelMs','issueToCommitReturnMs','issueToWriterAdmissionReturnMs','sqliteCommitMs')}
    return dict(passed=True,observedMilliseconds=times,source='game-QPC-and-DXGI',phases=reports,
                distinctObservedWrites=len(observed_ops),distinctObservedFullKeys=len(observed_keys),
                distinctObservedAddresses=len(observed_addresses))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('capture','spec','output'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    from first_pixel import Capture,audit
    cap=Capture(a.capture);spec=json.loads(a.spec.read_text(encoding='utf-8-sig'))
    # Do not accept a pasted pixel timestamp from another observation.
    pixels=audit(cap,spec,a.spec.parent)
    result=correlate(cap,spec,a.spec.parent,pixels)
    a.output.write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':main()
