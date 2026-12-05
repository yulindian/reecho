"""Persist an agent-confirmed output choice; standard library only."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def load(root=ROOT):
    root=Path(root)
    path=root/'config.json'
    cfg=json.loads((path if path.exists() else root/'config.example.json').read_text(encoding='utf-8-sig'))
    if not isinstance(cfg,dict):raise ValueError('配置必须是 JSON 对象；原文件未改动')
    return cfg


def output_path(root,cfg,override=None):
    value=override if override is not None else cfg.get('output')
    if not isinstance(value,str) or not value.strip():raise ValueError('保存位置缺失或无效，请用户选择')
    path=Path(value).expanduser()
    return (path if path.is_absolute() else Path(root)/path).resolve()


def check_writable(path):
    path=Path(path);path.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryFile(dir=path) as stream:
        stream.write(b'output-check');stream.flush()
    return path


def inspect(root=ROOT):
    cfg=load(root)
    try:path=str(output_path(root,cfg))
    except ValueError:path=None
    confirmed=isinstance(cfg.get('onboarding'),dict) and cfg['onboarding'].get('output_confirmed') is True
    return {'status':'ready' if confirmed and path else 'output_choice_required',
            'output':path,'recommended_output':str((Path(root)/'outputs').resolve())}


@contextmanager
def config_lock(root):
    with (Path(root)/'.config.lock').open('a+b') as stream:
        if stream.tell()==0:stream.write(b'0');stream.flush()
        stream.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:yield
        finally:
            stream.seek(0)
            if os.name=='nt':msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(stream.fileno(),fcntl.LOCK_UN)


def _save(root,cfg):
    fd,name=tempfile.mkstemp(prefix='config-',suffix='.tmp',dir=root)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as stream:
            json.dump(cfg,stream,ensure_ascii=False,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
        Path(name).replace(Path(root)/'config.json')
    finally:Path(name).unlink(missing_ok=True)


def set_parser(root,enabled):
    root=Path(root)
    if not isinstance(enabled,bool):raise ValueError('解析服务开关必须是布尔值')
    with config_lock(root):
        cfg=load(root)
        if not isinstance(cfg.get('anonymous_api',{}),dict):raise ValueError('anonymous_api 配置无效，原文件未改动')
        cfg.setdefault('anonymous_api',{})['enabled']=enabled
        _save(root,cfg)
    return {'status':'ready','anonymous_parser_enabled':enabled,'remembered':True}


def confirm(root,value):
    root=Path(root)
    with config_lock(root):
        cfg=load(root);path=check_writable(output_path(root,cfg,value))
        cfg['output']=str(path)
        if not isinstance(cfg.get('onboarding',{}),dict):raise ValueError('onboarding 配置无效，原文件未改动')
        cfg.setdefault('onboarding',{})['output_confirmed']=True
        _save(root,cfg)
    return {'status':'ready','output':str(path),'remembered':True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('status')
    set_output=sub.add_parser('set-output');set_output.add_argument('path')
    set_output.add_argument('--confirmed',action='store_true',required=True,help='Agent asserts user explicitly chose this default')
    parser_choice=sub.add_parser('set-parser');parser_choice.add_argument('choice',choices=['enabled','disabled'])
    parser_choice.add_argument('--confirmed',action='store_true',required=True,help='Agent asserts user chose this preference')
    args=parser.parse_args()
    try:
        result=(inspect(args.root) if args.command=='status' else set_parser(args.root,args.choice=='enabled')
                if args.command=='set-parser' else confirm(args.root,args.path))
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 2 if result['status']=='output_choice_required' else 0
    except Exception as exc:
        print(json.dumps({'status':'error','failed_script':'preferences.py','failed_input':getattr(args,'path',str(args.root/'config.json')),'message':str(exc)},ensure_ascii=False,indent=2))
        return 1


if __name__=='__main__':
    from bootstrap import configure_utf8
    configure_utf8()
    raise SystemExit(main())
