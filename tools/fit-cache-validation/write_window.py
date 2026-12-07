"""Count every origin-tagged write issued between the first and last captured present."""
from collections import Counter, defaultdict
import argparse
import json
import math


ADMISSION = {'admitted', 'joined', 'declined'}
TERMINAL = {'Saved', 'Cancelled', 'prunedCancelled', 'Unavailable', 'Busy', 'Locked', 'Retired'}
COMMIT = {'commitEnter', 'commitReturn', 'commitFailed'}
OP_STATES = {'issue', 'worker'} | ADMISSION | TERMINAL | COMMIT
IDENTITY = ('run', 'pid', 'frequency', 'draft', 'address', 'key', 'epoch', 'format')
METRICS = ('issueToAdmissionReturnMs', 'issueToFirstWorkerMs', 'issueToTerminalMs',
           'issueToCommitReturnMs', 'successfulAttemptToCommitReturnMs', 'sqliteCommitMs')


def _quantiles(values, issued):
    values = sorted(values)
    result = {'n': len(values), 'allIssued': issued}
    for name, fraction in [('p50', .50), ('p95', .95), ('p99', .99), ('max', 1)]:
        result[name] = values[math.ceil(fraction * len(values)) - 1] if values else None
    return result


def _operation(issue, marks, hz):
    op = issue['op']

    def require(condition, message):
        if not condition:
            raise ValueError(f'Write op {op}: {message}')

    require(all(all(e[k] == issue[k] for k in IDENTITY) for e in marks), 'identity changed')
    require(all(e['qpc'] >= issue['qpc'] and e['thread'] > 0 for e in marks), 'invalid clock or thread')
    require(sum(e['state'] == 'issue' for e in marks) == 1, 'missing or duplicate issue')
    admissions = [e for e in marks if e['state'] in ADMISSION]
    require(len(admissions) == 1, 'missing or ambiguous admission')
    admission = admissions[0]
    require(admission['thread'] == issue['thread'], 'admission on another thread')
    row = dict(op=op, draft=issue['draft'], fullKey=issue['key'], address=issue['address'],
               epoch=issue['epoch'], format=issue['format'], ownerThread=issue['thread'],
               issueQpc=issue['qpc'], admission=admission['state'], admissionQpc=admission['qpc'],
               workerAttempts=0, terminal=None, terminalQpc=None, commitReturnQpc=None)
    times = row['milliseconds'] = {}

    def interval(name, start, end):
        require(start['qpc'] <= end['qpc'], 'reversed ' + name)
        times[name] = (end['qpc'] - start['qpc']) * 1000 / hz

    interval('issueToAdmissionReturnMs', issue, admission)
    if admission['state'] != 'admitted':
        require(len(marks) == 2, 'joined or declined attempt owns backend marks')
        row['outcome'] = admission['state']
        return row

    workers = sorted((e for e in marks if e['state'] == 'worker'), key=lambda e: (e['qpc'], e['seq']))
    row['workerAttempts'] = len(workers)
    require(all(e['thread'] != issue['thread'] for e in workers), 'worker ran on owner thread')
    if workers:
        interval('issueToFirstWorkerMs', issue, workers[0])
    ends = [e for e in marks if e['state'] in TERMINAL]
    require(len(ends) <= 1, 'duplicate terminal')
    end = ends[0] if ends else None
    if end:
        row.update(terminal=end['state'], terminalQpc=end['qpc'])
        interval('issueToTerminalMs', issue, end)
        if workers:
            require(workers[-1]['qpc'] <= end['qpc'], 'worker after terminal')
        if end['state'] == 'prunedCancelled':
            require(not workers, 'pruned executing job')
        if end['state'] == 'Saved':
            require(workers and end['thread'] == workers[-1]['thread'], 'unpaired Saved / worker thread')
    worker = enter = done = None
    attempts = row['commitAttempts'] = []
    for e in sorted((m for m in marks if m['state'] in COMMIT | {'worker'}), key=lambda m: (m['qpc'], m['seq'])):
        state = e['state']
        if state == 'worker':
            require(enter is None and done is None, 'new attempt before COMMIT settled or after success')
            worker = e
        elif state == 'commitEnter':
            require(worker is not None and enter is None and done is None, 'missing worker or overlapping COMMIT')
            require(worker['thread'] == e['thread'], 'unpaired COMMIT / worker thread')
            enter = e
        else:
            require(enter is not None and e['thread'] == enter['thread'], 'unpaired COMMIT end / thread')
            attempts.append(dict(state=state, thread=e['thread'], enterQpc=enter['qpc'], endQpc=e['qpc'],
                                 milliseconds=(e['qpc'] - enter['qpc']) * 1000 / hz))
            if state == 'commitReturn':
                done = e
                row.update(commitEnterQpc=enter['qpc'], commitReturnQpc=done['qpc'], commitThread=done['thread'])
                interval('sqliteCommitMs', enter, done)
                interval('issueToCommitReturnMs', issue, done)
                interval('successfulAttemptToCommitReturnMs', worker, done)
            worker = enter = None
    require(enter is None, 'unpaired COMMIT enter')
    if end and attempts:
        require(attempts[-1]['endQpc'] <= end['qpc'], 'COMMIT after terminal')
    if done and end:
        require(end['state'] == 'Saved', 'COMMIT and terminal disagree')

    if not end:
        row['outcome'] = 'unclosed'
    elif done:
        row['outcome'] = 'savedWithObservedCommit'
    elif end['state'] in {'Cancelled', 'prunedCancelled'}:
        row['outcome'] = 'cancelled'
    else:
        row['outcome'] = 'noObservedDataCommit'
    return row


def summarize_window(events, first_present_qpc, last_present_qpc, frequency):
    """Issue cohort uses the inclusive present window. Follow up through the last write watermark."""
    if not 0 < first_present_qpc <= last_present_qpc or frequency <= 0:
        raise ValueError('Invalid capture interval')
    events = list(events)
    if sorted(e['seq'] for e in events) != list(range(1, len(events) + 1)):
        raise ValueError('Write witness sequence gap')
    if len({(e['pid'], e['run']) for e in events}) != 1 or any(e['frequency'] != frequency for e in events):
        raise ValueError('Mixed write clock or process')
    watermark = max((e['qpc'] for e in events if e['state'] == 'watermark'), default=0)
    if watermark <= last_present_qpc:
        raise ValueError('Write watermark does not cover the capture')
    groups = defaultdict(list)
    dependencies = {}
    for e in events:
        if e['state'] in {'dependency', 'watermark'}:
            if e['op'] != 0:
                raise ValueError('Invalid witness marker identity')
            if e['state'] == 'dependency':
                k = (e['draft'], e['key'], e['address'], e['format'], e['thread'])
                dependencies[k] = min(e['qpc'], dependencies.get(k, e['qpc']))
            continue
        if e['state'] not in OP_STATES or e['op'] <= 0:
            raise ValueError('Unknown operation mark')
        groups[e['op']].append(e)
    rows = []
    for op, marks in sorted(groups.items()):
        issues = [e for e in marks if e['state'] == 'issue']
        if len(issues) != 1:
            raise ValueError(f'Write op {op}: missing or ambiguous issue')
        issue = issues[0]
        if not first_present_qpc <= issue['qpc'] <= last_present_qpc:
            continue
        if issue['draft'] <= 0 or not issue['key'] or not issue['address']:
            raise ValueError(f'Write op {op}: missing request identity')
        origin = (issue['draft'], issue['key'], issue['address'], issue['format'], issue['thread'])
        if origin not in dependencies or dependencies[origin] > issue['qpc']:
            raise ValueError(f'Write op {op}: missing matching foreground dependency')
        rows.append(_operation(issue, [e for e in marks if e['qpc'] <= watermark], frequency))

    issued = len(rows)
    counts = Counter(r['outcome'] for r in rows)
    admitted = sum(r['admission'] == 'admitted' for r in rows)
    failed_attempts = [a['milliseconds'] for r in rows for a in r.get('commitAttempts', []) if a['state'] == 'commitFailed']
    return dict(firstPresentQpc=first_present_qpc, lastPresentQpc=last_present_qpc,
                followThroughWatermarkQpc=watermark, frequency=frequency, allIssued=issued,
                distinctFullKeys=len({r['fullKey'] for r in rows}), distinctAddresses=len({r['address'] for r in rows}),
                admitted=admitted, joined=counts['joined'], declined=counts['declined'],
                observedCommitReturns=sum(r['commitReturnQpc'] is not None for r in rows),
                savedWithObservedCommit=counts['savedWithObservedCommit'], cancelled=counts['cancelled'],
                noObservedDataCommit=counts['noObservedDataCommit'], unclosed=counts['unclosed'],
                failedCommitAttempts=len(failed_attempts), failedCommitAttemptMs=_quantiles(failed_attempts, issued),
                terminalCounts=dict(Counter(r['terminal'] for r in rows if r['terminal'])),
                milliseconds={k:_quantiles([r['milliseconds'][k] for r in rows if k in r['milliseconds']], issued)
                              for k in METRICS}, operations=rows)


def selftest():
    """Synthetic witness controls exercise the validator, including writes with no displayed result."""
    def witness():
        rows = []

        def add(state, tick, op, thread=1):
            rows.append(dict(state=state, qpc=tick, thread=thread, op=0 if state in {'dependency', 'watermark'} else op,
                             seq=len(rows)+1, frequency=1000, pid=9, run='a'*32, draft=op, key='A' if op < 4 else 'B',
                             address='s'+str(op % 3), epoch=3, format=5))
        for op, end in enumerate(('commit', 'joined', 'declined', 'prunedCancelled', 'Saved', 'unclosed', 'Unavailable',
                                  'commit-before-terminal', 'commit'), 1):
            issue = 50 if op == 9 else 103 + op
            add('dependency', issue-5, op)
            add('issue', issue, op)
            add(end if end in {'joined', 'declined'} else 'admitted', issue+1, op)
            if end in {'joined', 'declined', 'unclosed'}:
                continue
            if end == 'prunedCancelled':
                add(end, issue+2, op)
                continue
            add('worker', issue+2, op, 8)
            if end in {'commit', 'commit-before-terminal'}:
                add('commitEnter', issue+2, op, 8)
                add('commitFailed', issue+3, op, 8)
                add('worker', issue+3, op, 9)  # busy retry on another pool thread
                add('commitEnter', 185, op, 9)
                add('commitReturn', 188, op, 9)
                if end == 'commit':
                    add('Saved', 191, op, 9)
            else:
                add(end, issue+4, op, 8)
        add('watermark', 210, 0)
        return rows

    raw = witness()
    def analyze(events):
        return summarize_window(events, 100, 150, 1000)

    observed = analyze(raw)
    expected = dict(allIssued=8, distinctFullKeys=2, distinctAddresses=3, admitted=6, joined=1, declined=1,
                    observedCommitReturns=2, savedWithObservedCommit=1, cancelled=1, noObservedDataCommit=2, unclosed=2, failedCommitAttempts=2)
    if any(observed[k] != v for k, v in expected.items()) or observed['milliseconds']['sqliteCommitMs'] != {
            'n':2, 'allIssued':8, 'p50':3, 'p95':3, 'p99':3, 'max':3}:
        raise AssertionError('Partial write cohort or biased COMMIT denominator')
    rejected = {}
    cases = [('missing-return', 'commitReturn', None, None), ('missing-enter','commitEnter',None,None),
             ('missing-commit-failure','commitFailed',None,None), ('mismatched-failure','commitFailed','thread',5),
             ('missing-admission','admitted',None,None), ('missing-issue','issue',None,None),
             ('changed-key','commitReturn','key','wrong'), ('no-owner','dependency','thread',4),
             ('crossed-admission','admitted','thread',6), ('crossed-commit','commitReturn','thread',6),
             ('wrong-outcome','Saved','state','Cancelled'), ('early-return','commitReturn','qpc',103),
             ('short-watermark','watermark','qpc',149)]
    for name, state, k, value in cases:
        bad = [r.copy() for r in raw]
        target = next(r for r in bad if r['state'] == state and (r['draft'] == 1 or state == 'watermark'))
        if k:
            target[k] = value
        else:
            bad.remove(target)
            for i, row in enumerate(bad, 1):
                row['seq'] = i
        try:
            analyze(bad)
        except ValueError as exc:
            rejected[name] = str(exc)
        else:
            raise AssertionError('Failed negative control: ' + name)
    return dict(generatedOnly=True, completeDenominator=expected, rejected=rejected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selftest', action='store_true', required=True)
    parser.parse_args()
    print(json.dumps(selftest(), indent=2))
