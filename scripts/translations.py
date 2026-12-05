"""Agent-written English-to-Chinese translations bound to reviewed source turns."""
from collections import Counter
from pathlib import Path
import re

import documents as docs
import summaries


def english_text(text):
    """Routing hint for this model's supported languages, not language proof."""
    latin=len(re.findall(r'[A-Za-z]',text))
    other=len(re.findall(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]',text))
    return len(re.findall(r'[A-Za-z]+',text))>=2 and latin>other*4


def required(job,mode='auto'):
    if mode not in ('auto','zh','off'):raise ValueError('translate_to 必须为 auto、zh 或 off')
    if mode!='auto':return mode=='zh'
    manifest=docs.read_json(Path(job)/'manifest.json')
    turns=docs.read_json(Path(job)/'turns.corrected.json')
    return manifest.get('asr_language')=='en' or english_text(' '.join(t['text'] for t in turns))


def _numbers(text):
    return Counter(re.findall(r'\d+(?:[.,]\d+)*',text))


def _validate(payload,turns):
    if not isinstance(payload,dict) or set(payload)!={'source_language','target_language','turns'}:
        raise ValueError('译文需要 source_language、target_language 和 turns')
    if payload['source_language']!='en' or payload['target_language']!='zh':
        raise ValueError('当前仅支持 en → zh 翻译')
    translated=payload['turns']
    if not isinstance(translated,list) or len(translated)!=len(turns):
        raise ValueError('译文必须逐段完整覆盖英文原文')
    clean=[]
    for source,item in zip(turns,translated):
        if not isinstance(item,dict) or set(item)!={'turn_id','source_text','text'}:
            raise ValueError('译文段落需要 turn_id、source_text、text')
        if item['turn_id']!=source['id'] or item['source_text']!=source['text']:
            raise ValueError('译文段落顺序或英文原文不匹配，禁止漏段、重排或使用过期原文')
        text=item['text']
        if not isinstance(text,str) or not text.strip() or len(text)>max(5000,len(source['text'])*10):
            raise ValueError('译文不能为空或过长')
        if _numbers(text)!=_numbers(source['text']):
            raise ValueError('译文须保留原文阿拉伯数字及其格式；请核查数字、日期与单位')
        clean.append({**item,'text':text.strip()})
    return {'source_language':'en','target_language':'zh','turns':clean}


def save(job,payload):
    import quality
    turns,fingerprint=summaries._context(job,validate=True)
    quality.require_accepted(job)
    content=_validate(payload,turns)
    docs.write_json(Path(job)/'translation.json',{'version':1,'source_fingerprint':fingerprint,'content':content})
    return {'status':'translation_saved','turn_count':len(turns),'target_language':'zh',
            'verification_scope':'alignment_and_source_binding','next':'finalize --require-translation'}


def load(job,required=False):
    path=Path(job)/'translation.json'
    if not path.exists():
        if required:raise ValueError('缺少中文译文，请由 Agent 翻译已校对英文全文后提交')
        return None
    turns,fingerprint=summaries._context(job)
    record=docs.read_json(path)
    if not isinstance(record,dict) or record.get('version')!=1 or record.get('source_fingerprint')!=fingerprint:
        raise ValueError('译文已过期，请依据当前校对原文重新翻译')
    return {**record,'content':_validate(record.get('content'),turns)}


def artifacts(record,info,turns,summary):
    translated=record['content']['turns']
    title=info['title'].replace('\n',' ')
    note='中文译文由 Agent 根据已校对英文稿生成；对齐和文件校验不代表翻译准确率或音频听审。\n\n'
    intro=summaries.render(summary,turns) if summary else ''
    zh=[];bilingual=[];cues=[]
    def stamp(t):
        ms=round(t*1000);return f'{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}'
    for index,(source,item) in enumerate(zip(turns,translated),1):
        speaker=source['speaker']
        zh.append(f'**{speaker}**：{item["text"]}')
        bilingual.append(f'**{speaker}**\n\n英文：{source["text"]}\n\n中文：{item["text"]}')
        line='\n'.join(part.strip() for part in item['text'].splitlines() if part.strip())
        cues.append(f'{index}\n{stamp(source["start"])} --> {stamp(source["end"])}\n{speaker}：{line}')
    return {'translation_path':docs.work_header(info,suffix='｜中文译文')+intro+'## 正文\n\n'+'\n\n'.join(zh)+'\n',
            'bilingual_path':docs.work_header(info,suffix='｜中英对照')+intro+'## 正文\n\n'+'\n\n'.join(bilingual)+'\n',
            'translation_subtitle':'\n\n'.join(cues)+'\n'}
