"""Read-only first-use guide. Standard library only; no installation or network."""
import argparse
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit
import preferences
from bootstrap import configure_utf8, find_uv

ROOT=Path(__file__).resolve().parents[1]
MODES=[{'mode':'download','label':'只下载视频','deliverables':['视频文件']},
       {'mode':'transcribe','label':'只转录','deliverables':['带总结全文','机器原稿','修改记录','字幕']},
       {'mode':'both','label':'下载并转录','deliverables':['视频文件','带总结全文','机器原稿','修改记录','字幕']}]


def inspect(root=ROOT,mode=None):
    root=Path(root).resolve()
    if mode is not None and mode not in ('download','transcribe','both'):raise ValueError('无效任务模式')
    cfg=preferences.load(root);choice=preferences.inspect(root)
    runtime=Path(cfg.get('runtime','runtime')).expanduser()
    if not runtime.is_absolute():runtime=root/runtime
    python=runtime/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    anonymous=cfg.get('anonymous_api') or {}
    if not isinstance(anonymous,dict):raise ValueError('anonymous_api 必须是对象')
    services=[urlsplit(item.get('endpoint','')).hostname for item in [anonymous]+list(anonymous.get('fallbacks') or []) if isinstance(item,dict)]
    return {'status':'mode_required' if mode is None else choice['status'],
            'version':(root/'VERSION').read_text(encoding='utf-8').strip(),
            'welcome':'可选择只下载、只转录、下载并转录；英文还可附中文全文、中英对照和中文字幕。',
            'modes':MODES,'selected_mode':mode,'save_location':choice,
            'needs_speech_models':mode!='download','runtime_python':str(python.resolve()),
            'runtime_python_exists':python.is_file(),
            'system_tools':{name:bool(find_uv() if name=='uv' else shutil.which(name)) for name in ('uv','ffmpeg','ffprobe','curl')},
            'examples':['只下载这个视频 <链接>','转录这个音频 <链接或本地路径>',
                        '下载并转录这个视频 <链接>','这个英文视频请英转中 <链接>','只保留英文原文 <链接>'],
            'data_flow':{'recognition':'本地模型','review_summary_translation':'当前 Agent',
                         'anonymous_parser_enabled':anonymous.get('enabled') is True,
                         'service_hosts':[host for host in services if host] if anonymous.get('enabled') is True else [],
                         'notice':'远程公开链接可能发送给已配置解析服务；不发送 Cookie。可选择原生入口或本地文件。'},
            'next':'已明确用法则沿用；只询问缺少的保存位置。确认后执行 setup.py --plan，再准备对应环境。',
            'verification_scope':'configuration_and_tool_presence_only'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT)
    p.add_argument('--mode',choices=['download','transcribe','both']);a=p.parse_args()
    try:result=inspect(a.root,a.mode)
    except Exception as exc:
        result={'status':'error','failed_script':'guide.py','failed_stage':'onboarding','failed_input':str(a.root/'config.json'),'message':str(exc)}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 1 if result['status']=='error' else 0


if __name__=='__main__':
    configure_utf8()
    raise SystemExit(main())
