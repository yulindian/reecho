"""Build a source-only customer ZIP from a reviewed explicit file allowlist."""
import argparse
import hashlib
import json
import os
from pathlib import Path,PurePosixPath
import re
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def build(root=ROOT,output=None):
    root=Path(root).resolve();output=Path(output or root/'.local/packages').resolve()
    names=json.loads((root/'release-files.json').read_text(encoding='utf-8'))
    if not isinstance(names,list) or not names or not all(isinstance(x,str) for x in names) or len(names)!=len(set(names)):
        raise ValueError('交付清单必须是无重复的文件名数组')
    blocked={'.git','.local','.tmp','runtime','models','jobs','queues','workflows','outputs','downloads','.venv','__pycache__'}
    contents={}
    for name in names:
        path=PurePosixPath(name)
        if ('\\' in name or ':' in name or path.is_absolute() or '..' in path.parts
            or set(path.parts)&blocked or path.name in ('config.json','.env')
            or 'cookie' in path.name.lower() or path.suffix not in ('.py','.md','.json','.txt','.yaml','.ps1') and name not in ('VERSION','.gitignore','.gitattributes')):
            raise ValueError('交付清单包含不允许的路径或私有文件：'+name)
        source=root/name
        if source.is_symlink() or not source.resolve().is_relative_to(root) or not source.is_file():raise ValueError('文件缺失或路径越界：'+name)
        contents[name]=source.read_bytes()
    version=contents.get('VERSION',b'').decode().strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+',version):raise ValueError('VERSION 无效')
    if f'version: "{version}"' not in contents.get('SKILL.md',b'').decode('utf-8'):raise ValueError('SKILL.md 与 VERSION 不一致')
    for name in ('README.md','config.example.json'):
        if name not in contents:raise ValueError('缺少必要交付文件：'+name)
    example=json.loads(contents['config.example.json'])
    if not isinstance(example,dict):raise ValueError('示例配置必须是对象')
    for key in ('runtime','output'):
        value=example.get(key)
        if not isinstance(value,str) or not value.strip() or Path(value).is_absolute() or re.match(r'^[A-Za-z]:',value) or '..' in value.replace('\\','/').split('/'):
            raise ValueError('示例配置必须使用 Skill 内相对路径，不能带开发者目录：'+key)
    if (example.get('onboarding') or {}).get('output_confirmed'):raise ValueError('示例配置不能预先确认购买者的保存位置')
    manifest={'version':version,'scope':'source_only','files':{name:hashlib.sha256(data).hexdigest() for name,data in sorted(contents.items())}}
    fingerprint=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    output.mkdir(parents=True,exist_ok=True);archive=output/f'media-transcriber-{version}-{fingerprint[:10]}.zip'
    fd,temp=tempfile.mkstemp(suffix='.zip.tmp',dir=output);os.close(fd)
    try:
        with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as bundle:
            for name,data in sorted(contents.items()):bundle.writestr('media-transcriber/'+name,data)
            bundle.writestr('media-transcriber/PACKAGE-MANIFEST.json',json.dumps(manifest,ensure_ascii=False,indent=2))
        with zipfile.ZipFile(temp) as bundle:
            for name,expected in manifest['files'].items():
                if hashlib.sha256(bundle.read('media-transcriber/'+name)).hexdigest()!=expected:raise ValueError('压缩包校验失败：'+name)
        if archive.exists():
            with zipfile.ZipFile(archive) as bundle:
                expected_names={'media-transcriber/'+name for name in contents}|{'media-transcriber/PACKAGE-MANIFEST.json'}
                if set(bundle.namelist())!=expected_names or any(hashlib.sha256(bundle.read('media-transcriber/'+name)).hexdigest()!=h for name,h in manifest['files'].items()):
                    raise ValueError('已有同名交付包内容发生变化，拒绝覆盖')
                if json.loads(bundle.read('media-transcriber/PACKAGE-MANIFEST.json'))!=manifest:raise ValueError('已有交付包清单发生变化')
        else:os.link(temp,archive)
    finally:Path(temp).unlink(missing_ok=True)
    return {'status':'packaged','archive':str(archive),'version':version,'file_count':len(contents),'verified':True,
            'verification_scope':'allowlisted_file_integrity','sha256':hashlib.sha256(archive.read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--output',type=Path);a=p.parse_args()
    try:result=build(a.root,a.output)
    except Exception as exc:result={'status':'error','failed_stage':'package','failed_script':'package_skill.py','failed_input':str(a.root/'release-files.json'),'message':str(exc)}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 1 if result['status']=='error' else 0


if __name__=='__main__':raise SystemExit(main())
