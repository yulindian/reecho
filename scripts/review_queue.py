"""Read-only paginated review queue; does not approve or rewrite speech."""
import argparse
import json
from pathlib import Path
import documents as docs
import quality


def build(job, offset=0, limit=20):
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError('offset >= 0; limit must be 1..100')
    job=Path(job).resolve()
    report=quality.inspect(job)
    turns=docs.read_json(job/'turns.corrected.json')
    positions={t['id']:i for i,t in enumerate(turns)}
    items=[]
    for issue in report['issues'][offset:offset+limit]:
        i=positions[issue['turn_id']]
        items.append({**issue,'context':turns[max(0,i-1):i+2],
            'clip_args':['clip',str(job),'--turn-id',issue['turn_id'],'--context','3']})
    total=len(report['issues'])
    return {'status':'review_queue','job':str(job),'source_fingerprint':quality._fingerprint(job),
        'total_issues':total,'counts':report['counts'],'offset':offset,
        'next_offset':offset+len(items) if offset+len(items)<total else None,
        'items':items,'automatic_approval':False}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job');parser.add_argument('--offset',type=int,default=0)
    parser.add_argument('--limit',type=int,default=20)
    args=parser.parse_args()
    try:
        result=build(args.job,args.offset,args.limit)
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps({'status':'failed','failed_script':'review_queue.py',
            'failed_input':args.job,'message':str(exc)},ensure_ascii=False));raise SystemExit(1)
    print(json.dumps(result,ensure_ascii=False,indent=2))
